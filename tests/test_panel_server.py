"""Panel server: the dashboard over HTTP, the WebSocket relay and the streamer wiring."""

import asyncio
import contextlib
import json
import socket
import threading
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus

from mw75_streamer.main import MW75Streamer
from mw75_streamer.panel.panel_server import PanelServer
from mw75_streamer.web import dashboard_html


@pytest.fixture
def panel() -> Iterator[PanelServer]:
    server = PanelServer(host="127.0.0.1", port=0)
    server.start_background()
    yield server
    server.stop_background()


async def _receive(ws: ClientConnection) -> dict[str, Any]:
    message = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
    assert isinstance(message, dict)
    return message


async def _wait_for_client(panel: PanelServer) -> None:
    for _ in range(500):
        if panel.clients:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the panel never registered the client")


def test_serves_the_dashboard_over_http(panel: PanelServer) -> None:
    assert panel.port != 0
    with urllib.request.urlopen(panel.url, timeout=5) as response:
        assert response.status == 200
        assert response.headers["Content-Type"] == "text/html; charset=utf-8"
        assert response.read() == dashboard_html()


def test_relays_messages_published_from_other_threads(panel: PanelServer) -> None:
    panel.publish_device(state="connecting", mock=True)

    async def session() -> list[dict[str, Any]]:
        async with connect(f"ws://127.0.0.1:{panel.port}/ws") as ws:
            snapshot = await _receive(ws)

            def publish() -> None:
                panel.publish_eeg({"counter": 1, "channels": {}})
                panel.publish_stats({"rate": 500.0})
                panel.publish_device(state="streaming")

            worker = threading.Thread(target=publish)
            worker.start()
            worker.join()
            return [snapshot] + [await _receive(ws) for _ in range(3)]

    snapshot, eeg, stats, device = asyncio.run(session())

    assert snapshot == {"type": "device", "state": "connecting", "mock": True}
    assert eeg == {"type": "eeg_data", "counter": 1, "channels": {}}
    assert stats == {"type": "stats", "rate": 500.0}
    assert device == {"type": "device", "state": "streaming", "mock": True}


def test_port_in_use_is_reported() -> None:
    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        server = PanelServer(host="127.0.0.1", port=blocker.getsockname()[1])

        with pytest.raises(OSError):
            server.start_background()

    server.stop_background()  # nothing to stop; must not raise


def test_mock_streamer_feeds_the_dashboard(panel: PanelServer) -> None:
    async def session() -> tuple[set[str], list[str]]:
        streamer = MW75Streamer(use_mock=True, panel_server=panel)
        types: set[str] = set()
        states: list[str] = []
        async with connect(f"ws://127.0.0.1:{panel.port}/ws") as ws:
            await _wait_for_client(panel)
            task = asyncio.create_task(streamer.start_streaming())
            while not ({"eeg_data", "stats"} <= types and "streaming" in states):
                message = await _receive(ws)
                types.add(message["type"])
                if message["type"] == "device":
                    states.append(message["state"])
                    assert message["mock"] is True and message["version"]

            assert streamer.mock_rfcomm_manager is not None
            streamer.mock_rfcomm_manager.stop()
            assert await asyncio.wait_for(task, timeout=5)
            while states[-1] != "stopped":
                message = await _receive(ws)
                if message["type"] == "device":
                    states.append(message["state"])
        return types, states

    types, states = asyncio.run(session())

    assert {"eeg_data", "stats", "device"} <= types
    assert states[:2] == ["connecting", "streaming"]
    assert states[-1] == "stopped"


def test_ctrl_c_shows_a_stopped_headset_with_its_details(panel: PanelServer) -> None:
    async def session() -> dict[str, Any]:
        streamer = MW75Streamer(use_mock=True, panel_server=panel)
        async with connect(f"ws://127.0.0.1:{panel.port}/ws") as ws:
            await _wait_for_client(panel)
            task = asyncio.create_task(streamer.start_streaming())
            message: dict[str, Any] = {}
            while message.get("state") != "streaming":
                message = await _receive(ws)

            task.cancel()  # what asyncio.run() does on Ctrl+C
            with contextlib.suppress(asyncio.CancelledError):
                await task
            while message.get("type") != "device" or message.get("state") == "streaming":
                message = await _receive(ws)
            return message

    final = asyncio.run(session())

    assert final["state"] == "stopped"
    assert final["name"] == "MW75-MOCK"


def test_refuses_pages_from_other_websites(panel: PanelServer) -> None:
    async def session() -> int:
        try:
            async with connect(f"ws://127.0.0.1:{panel.port}/ws", origin="https://evil.example"):  # type: ignore[arg-type]
                return 101
        except InvalidStatus as error:
            return error.response.status_code

    assert asyncio.run(session()) == 403


def test_accepts_local_pages_and_non_browser_clients(panel: PanelServer) -> None:
    async def session() -> None:
        async with connect(f"ws://127.0.0.1:{panel.port}/ws", origin="http://localhost:3000"):  # type: ignore[arg-type]
            pass
        async with connect(f"ws://127.0.0.1:{panel.port}/ws"):
            pass

    asyncio.run(session())
