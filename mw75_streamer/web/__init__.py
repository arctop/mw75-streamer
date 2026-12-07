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


def is_websocket_upgrade(request: Request) -> bool:
    """Whether an HTTP request asks to open a WebSocket"""
    return "websocket" in request.headers.get("Upgrade", "").lower()


def _cannot_be_rebound(hostname: str) -> bool:
    """
    Whether a website's DNS cannot point this host name at another computer

    IP addresses, single-label names and ``.local`` names are resolved locally,
    which rules out DNS rebinding (a website re-pointing its own domain).
    """
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return "." not in hostname or hostname.endswith(".local")


def origin_allowed(
    origin: str | None, host: str | None = None, allowed: Collection[str] = ()
) -> bool:
    """
    Whether a WebSocket handshake with this ``Origin`` header may proceed

    Accepted:

    - no Origin (not a browser)
    - origins in ``allowed``, or any origin when ``allowed`` contains ``*``
    - pages served by this computer (``localhost``, ``127.0.0.1``, ``[::1]``)
    - pages served by this server itself, reached by IP address or local name
      (for example the dashboard opened as ``http://192.168.1.5:8080/``)

    Args:
        origin: The request's Origin header; None when the client is not a browser
        host: The request's Host header
        allowed: Extra origins, such as ``https://app.example.com``

    Returns:
        True to accept the connection
    """
    if origin is None or ANY_ORIGIN in allowed or origin in allowed:
        return True
    if LOCAL_ORIGIN.fullmatch(origin):
        return True
    parts = urlsplit(origin)
    return (
        host is not None
        and parts.scheme in ("http", "https")
        and parts.netloc.lower() == host.lower()
        and _cannot_be_rebound(parts.hostname or "")
    )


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
            if origin_allowed(origin, host, allowed):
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
