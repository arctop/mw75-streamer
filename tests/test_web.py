"""The dashboard page and the HTTP hook that serves it."""

import re
from typing import Any

import pytest
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from mw75_streamer.web import (
    CONTENT_SECURITY_POLICY,
    browser_url,
    dashboard_html,
    dashboard_request_handler,
    is_loopback,
    origin_allowed,
)


class FakeConnection:
    remote_address: Any = None

    def respond(self, status: Any, text: str) -> Response:
        body = text.encode()
        headers = Headers([("Content-Type", "text/plain; charset=utf-8")])
        return Response(int(status), "Error", headers, body)


def _request(path: str, upgrade: bool = False) -> Request:
    headers = Headers([("Host", "localhost")])
    if upgrade:
        headers["Upgrade"] = "websocket"
        headers["Connection"] = "Upgrade"
    return Request(path, headers)


def test_page_is_self_contained() -> None:
    page = dashboard_html().decode()

    assert page.startswith("<!DOCTYPE html>")
    assert '<meta name="mw75-ws-path" content="/ws">' in page
    for remote_resource in (
        r"<script[^>]*\bsrc=",
        r"<link[^>]*rel=[\"']?stylesheet",
        r"url\(\s*[\"']?(https?:)?//",
        r"@import",
    ):
        assert not re.search(remote_resource, page, re.IGNORECASE), remote_resource


def test_websocket_path_is_rewritten_and_escaped() -> None:
    assert '<meta name="mw75-ws-path" content="/browser">' in dashboard_html("/browser").decode()
    assert 'content="/a&quot;b"' in dashboard_html('/a"b').decode()


@pytest.mark.parametrize("path", ["/", "/?ws=ws://localhost:9000/ws", "/index.html"])
def test_plain_get_serves_the_dashboard(path: str) -> None:
    hook = dashboard_request_handler()

    response = hook(FakeConnection(), _request(path))  # type: ignore[arg-type]

    assert response is not None and response.status_code == 200
    assert response.headers["Content-Type"] == "text/html; charset=utf-8"
    assert response.headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    assert response.body == dashboard_html()


def test_unknown_paths_are_not_found() -> None:
    response = dashboard_request_handler()(FakeConnection(), _request("/favicon.ico"))  # type: ignore[arg-type]

    assert response is not None and response.status_code == 404


@pytest.mark.parametrize("path", ["/", "/ws", "/browser"])
def test_websocket_upgrades_pass_through(path: str) -> None:
    hook = dashboard_request_handler()

    assert hook(FakeConnection(), _request(path, upgrade=True)) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("origin", "host", "allowed", "expected"),
    [
        (None, "localhost:8080", (), True),  # not a browser
        ("http://localhost:3000", "localhost:8080", (), True),
        ("http://127.0.0.1:8090", "127.0.0.1:8090", (), True),
        ("http://[::1]:8090", "[::1]:8090", (), True),
        ("https://evil.example", "localhost:8080", (), False),
        ("null", "localhost:8080", (), False),  # sandboxed frames and file:// pages
        ("http://localhost.evil.example", "localhost:8080", (), False),
        ("http://203.0.113.5:8080", "localhost:8080", (), False),
        # the dashboard opened through the server's own LAN address or local name
        ("http://192.168.1.5:8080", "192.168.1.5:8080", (), True),
        ("http://studio-mac.local:8080", "studio-mac.local:8080", (), True),
        # DNS rebinding: a website's own domain pointed at this computer
        ("http://rebind.evil.example:8080", "rebind.evil.example:8080", (), False),
        ("https://app.example.com", "localhost:8080", ("https://app.example.com",), True),
        ("https://other.example.com", "localhost:8080", ("https://app.example.com",), False),
        ("https://anything.example", "localhost:8080", ("*",), True),
    ],
)
def test_origin_policy(
    origin: str | None, host: str, allowed: tuple[str, ...], expected: bool
) -> None:
    assert origin_allowed(origin, host, allowed) is expected


def test_refused_origin_gets_403() -> None:
    request = _request("/ws", upgrade=True)
    request.headers["Origin"] = "https://evil.example"

    response = dashboard_request_handler()(FakeConnection(), request)  # type: ignore[arg-type]

    assert response is not None and response.status_code == 403


def test_each_refused_origin_is_warned_about_once(caplog: pytest.LogCaptureFixture) -> None:
    hook = dashboard_request_handler(origin_hint="Use --allow-origin.")
    caplog.set_level("DEBUG", logger="mw75_streamer.web")

    for origin in ("null", "null", "null", "https://evil.example"):
        request = _request("/ws", upgrade=True)
        request.headers["Origin"] = origin
        response = hook(FakeConnection(), request)  # type: ignore[arg-type]
        assert response is not None and response.status_code == 403

    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert warnings == [
        "Refused a WebSocket connection from null. Use --allow-origin.",
        "Refused a WebSocket connection from https://evil.example. Use --allow-origin.",
    ]


@pytest.mark.parametrize(
    ("host", "url"),
    [
        ("localhost", "http://localhost:8080/"),
        ("0.0.0.0", "http://localhost:8080/"),
        ("::", "http://localhost:8080/"),
        ("", "http://localhost:8080/"),
        ("::1", "http://[::1]:8080/"),
        ("192.168.1.5", "http://192.168.1.5:8080/"),
    ],
)
def test_browser_url(host: str, url: str) -> None:
    assert browser_url(host, 8080) == url


@pytest.mark.parametrize(
    ("origin", "host", "via_loopback", "expected"),
    [
        # A local name re-pointed at this computer arrives over loopback
        ("http://mypc.local:8080", "mypc.local:8080", True, False),
        ("http://mypc:8080", "mypc:8080", True, False),
        # The same names from another computer on the network
        ("http://mypc.local:8080", "mypc.local:8080", False, True),
        # IP addresses cannot be re-pointed
        ("http://127.0.0.2:8080", "127.0.0.2:8080", True, True),
        ("http://192.168.1.5:8080", "192.168.1.5:8080", False, True),
        # Pages served by localhost are fine either way
        ("http://localhost:5173", "localhost:8080", True, True),
    ],
)
def test_local_names_are_not_trusted_over_loopback(
    origin: str, host: str, via_loopback: bool, expected: bool
) -> None:
    assert origin_allowed(origin, host, via_loopback=via_loopback) is expected


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        (("127.0.0.1", 5000), True),
        (("::1", 5000, 0, 0), True),
        (("::ffff:127.0.0.1", 5000, 0, 0), True),
        (("192.168.1.5", 5000), False),
        (None, False),
    ],
)
def test_is_loopback(address: object, expected: bool) -> None:
    assert is_loopback(address) is expected


def test_handshake_from_loopback_with_a_local_name_is_refused() -> None:
    connection = FakeConnection()
    connection.remote_address = ("127.0.0.1", 5000)
    request = _request("/ws", upgrade=True)
    del request.headers["Host"]
    request.headers["Host"] = "mypc.local:8080"
    request.headers["Origin"] = "http://mypc.local:8080"

    response = dashboard_request_handler()(connection, request)  # type: ignore[arg-type]

    assert response is not None and response.status_code == 403
