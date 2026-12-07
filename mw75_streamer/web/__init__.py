"""
Browser dashboard and connection policy shared by the streamer panel, the test
sink and the control server

``dashboard.html`` is a self-contained page: inline CSS and JavaScript, with no
fonts, scripts or images loaded from the network. Each server serves it over
plain HTTP (``GET /``) on the same port as its WebSocket endpoint; the page
reads the WebSocket path from its ``mw75-ws-path`` meta tag.

Browsers let any website open a WebSocket to ``localhost``, so the servers
check the ``Origin`` header (see ``origin_allowed``) before accepting a
WebSocket. Clients that are not browsers, such as Python scripts and native
apps, usually send no ``Origin`` header and are always accepted.
"""

import html
import ipaddress
import re
from collections.abc import Callable, Collection
from functools import cache
from http import HTTPStatus
from importlib import resources
from urllib.parse import urlsplit

from websockets.asyncio.server import ServerConnection
from websockets.datastructures import Headers, MultipleValuesError
from websockets.http11 import Request, Response

from ..utils.logging import get_logger

DEFAULT_WS_PATH = "/ws"
DASHBOARD_PATHS = frozenset({"/", "/index.html", "/dashboard", "/dashboard.html"})
ANY_ORIGIN = "*"
MAX_WARNED_ORIGINS = 100

# Pages served by this computer, on any port
LOCAL_ORIGIN = re.compile(r"https?://(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?")

# The page is self-contained, so everything except its own inline code, data:
# images and WebSocket connections is blocked
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; connect-src ws: wss:; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)

_WS_PATH_META = re.compile(r'(<meta name="mw75-ws-path" content=")[^"]*(")')

ProcessRequest = Callable[[ServerConnection, Request], Response | None]

logger = get_logger(__name__)


@cache
def dashboard_html(ws_path: str = DEFAULT_WS_PATH) -> bytes:
    """
    Return the dashboard page, set up to connect to the WebSocket path ``ws_path``

    Args:
        ws_path: Path of the WebSocket endpoint on the serving host and port

    Returns:
        The UTF-8 encoded page
    """
    page = resources.files(__name__).joinpath("dashboard.html").read_text(encoding="utf-8")
    escaped = html.escape(ws_path, quote=True)
    page = _WS_PATH_META.sub(lambda match: f"{match[1]}{escaped}{match[2]}", page, count=1)
    return page.encode("utf-8")


def browser_url(host: str, port: int) -> str:
    """
    Address a browser on this computer uses to open the dashboard of a server

    Args:
        host: Host the server listens on; all-interfaces addresses become localhost
        port: Port the server listens on

    Returns:
        The http URL of the dashboard page
    """
    if host in ("", "0.0.0.0", "::"):
        host = "localhost"
    elif ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}/"


def is_websocket_upgrade(request: Request) -> bool:
    """Whether an HTTP request asks to open a WebSocket"""
    return "websocket" in request.headers.get("Upgrade", "").lower()


def _is_ip_address(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return True


def _is_local_name(hostname: str) -> bool:
    """
    Whether no website's DNS can answer for this host name

    Single-label and ``.local`` names are resolved on the local network, which
    rules out DNS rebinding by a website (re-pointing its own domain at this
    computer). Someone on the same network still can, so these names are only
    trusted for connections that do not come over loopback.
    """
    return "." not in hostname or hostname.endswith(".local")


def is_loopback(address: object) -> bool:
    """Whether a peer address (``(host, port, ...)``) is on this computer's loopback"""
    try:
        ip = ipaddress.ip_address(address[0])  # type: ignore[index]
    except (TypeError, ValueError, IndexError, KeyError):
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped.is_loopback
    return ip.is_loopback


def origin_allowed(
    origin: str | None,
    host: str | None = None,
    allowed: Collection[str] = (),
    via_loopback: bool = False,
) -> bool:
    """
    Whether a WebSocket handshake with this ``Origin`` header may proceed

    Accepted:

    - no Origin (not a browser)
    - origins in ``allowed``, or any origin when ``allowed`` contains ``*``
    - pages served by this computer (``localhost``, ``127.0.0.1``, ``[::1]``)
    - pages served by this server itself, reached by IP address (for example
      the dashboard opened as ``http://192.168.1.5:8080/``), or by a local name
      from another computer

    Args:
        origin: The request's Origin header; None when the client is not a browser
        host: The request's Host header
        allowed: Extra origins, such as ``https://app.example.com``
        via_loopback: Whether the connection comes over this computer's loopback,
            as it does for a page whose local name was re-pointed at this computer

    Returns:
        True to accept the connection
    """
    if origin is None or ANY_ORIGIN in allowed or origin in allowed:
        return True
    if LOCAL_ORIGIN.fullmatch(origin):
        return True
    parts = urlsplit(origin)
    if host is None or parts.scheme not in ("http", "https"):
        return False
    if parts.netloc.lower() != host.lower():
        return False
    hostname = parts.hostname or ""
    return _is_ip_address(hostname) or (not via_loopback and _is_local_name(hostname))


def dashboard_request_handler(
    ws_path: str = DEFAULT_WS_PATH,
    allowed_origins: Collection[str] = (),
    origin_hint: str = "",
) -> ProcessRequest:
    """
    Build a ``process_request`` hook for ``websockets.asyncio.server.serve``

    WebSocket upgrades on any path proceed when ``origin_allowed`` accepts them
    and get 403 otherwise. A plain HTTP ``GET /`` returns the dashboard; other
    plain HTTP requests get 404.

    Args:
        ws_path: WebSocket path the served page connects to
        allowed_origins: Extra origins to accept (see ``origin_allowed``)
        origin_hint: Added to the warning logged when a connection is refused,
            for example how to allow the origin

    Returns:
        The hook
    """
    body = dashboard_html(ws_path)
    headers = [
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("Content-Security-Policy", CONTENT_SECURITY_POLICY),
        ("Referrer-Policy", "no-referrer"),
        ("X-Content-Type-Options", "nosniff"),
    ]
    allowed = frozenset(allowed_origins)
    # Pages retry, so each refused origin is logged as a warning once
    warned: set[str] = set()

    def process_request(connection: ServerConnection, request: Request) -> Response | None:
        if is_websocket_upgrade(request):
            try:
                origin = request.headers.get("Origin")
                host = request.headers.get("Host")
            except MultipleValuesError:
                return connection.respond(HTTPStatus.BAD_REQUEST, "Duplicate header\n")
            via_loopback = is_loopback(getattr(connection, "remote_address", None))
            if origin_allowed(origin, host, allowed, via_loopback):
                return None
            message = f"Refused a WebSocket connection from {origin}"
            if origin not in warned and len(warned) < MAX_WARNED_ORIGINS:
                warned.add(str(origin))
                logger.warning(f"{message}. {origin_hint}".strip())
            else:
                logger.debug(message)
            return connection.respond(HTTPStatus.FORBIDDEN, "Origin not allowed\n")
        if request.path.split("?", 1)[0] in DASHBOARD_PATHS:
            return Response(HTTPStatus.OK.value, "OK", Headers(headers), body)
        return connection.respond(HTTPStatus.NOT_FOUND, "Not found\n")

    return process_request
