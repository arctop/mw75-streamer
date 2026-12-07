"""mw75-test-server --advanced: relaying streamer data to dashboards, and browser origins."""

import asyncio
import json
import socket
import urllib.request
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from mw75_streamer.data.packet_processor import EEGPacket
from mw75_streamer.testing.websocket_server import BROWSER_PATH, WebSocketTestServer

PACKET = EEGPacket(
    timestamp=1765000000.0,
    event_id=239,
    counter=7,
    ref=1.5,
    drl=-2.5,
    channels=[float(index) for index in range(12)],
    feature_status=0,
    checksum_valid=True,
)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@asynccontextmanager
async def running_test_server(
    monkeypatch: pytest.MonkeyPatch, allowed_origins: tuple[str, ...] = ()
) -> AsyncIterator[int]:
    port = _free_port()
    server = WebSocketTestServer(host="127.0.0.1", port=port, allowed_origins=allowed_origins)

    async def no_keyboard() -> None:
        await asyncio.Future()

    monkeypatch.setattr(server, "_handle_keyboard_input", no_keyboard)
    task = asyncio.create_task(server.start())
    for _ in range(500):
        try:
            async with connect(f"ws://127.0.0.1:{port}{BROWSER_PATH}"):
                break
        except OSError:
            await asyncio.sleep(0.01)
    try:
        yield port
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def test_relays_streamer_packets_to_dashboards(monkeypatch: pytest.MonkeyPatch) -> None:
    async def session() -> None:
        async with (
            running_test_server(monkeypatch) as port,
            connect(f"ws://127.0.0.1:{port}{BROWSER_PATH}") as dashboard,
            connect(f"ws://127.0.0.1:{port}") as streamer,
        ):
            message = json.dumps({**PACKET.to_dict(), "type": "eeg_data"})
            await streamer.send(message)
            assert await asyncio.wait_for(dashboard.recv(), timeout=5) == message

    asyncio.run(asyncio.wait_for(session(), timeout=30))


def test_serves_the_dashboard(monkeypatch: pytest.MonkeyPatch) -> None:
    async def session() -> None:
        async with running_test_server(monkeypatch) as port:
            with await asyncio.to_thread(urllib.request.urlopen, f"http://127.0.0.1:{port}/") as r:
                page = r.read().decode()
            assert f'<meta name="mw75-ws-path" content="{BROWSER_PATH}">' in page

    asyncio.run(asyncio.wait_for(session(), timeout=30))


def test_other_origins_need_to_be_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    origin = "http://streamer.example.com:8080"

    async def status(port: int) -> int:
        try:
            async with connect(f"ws://127.0.0.1:{port}", origin=origin):  # type: ignore[arg-type]
                return 101
        except InvalidStatus as error:
            return error.response.status_code

    async def session() -> None:
        async with running_test_server(monkeypatch) as port:
            assert await status(port) == 403
        async with running_test_server(monkeypatch, allowed_origins=(origin,)) as port:
            assert await status(port) == 101

    asyncio.run(asyncio.wait_for(session(), timeout=30))
