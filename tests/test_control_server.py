"""Control server protocol (docs-src/server.rst), exercised with the mock device."""

import asyncio
import json
import urllib.request
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus

from mw75_streamer.server.ws_server import MW75WebSocketServer
from mw75_streamer.web import dashboard_html

Session = Callable[[MW75WebSocketServer, int], Awaitable[None]]


@asynccontextmanager
async def running_server(
    allowed_origins: tuple[str, ...] = (),
) -> AsyncIterator[tuple[MW75WebSocketServer, int]]:
    server = MW75WebSocketServer(
        host="127.0.0.1", port=0, use_mock=True, allowed_origins=allowed_origins
    )
    task = asyncio.create_task(server.start())
    for _ in range(500):
        if server._server is not None:
            break
        await asyncio.sleep(0.01)
    assert server._server is not None, "server did not start"
    port = next(iter(server._server.sockets)).getsockname()[1]
    try:
        yield server, port
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def send(ws: ClientConnection, msg_type: str, data: Any = None, msg_id: str = "") -> None:
    message: dict[str, Any] = {"id": msg_id or f"test-{msg_type}", "type": msg_type}
    if data is not None:
        message["data"] = data
    await ws.send(json.dumps(message))


async def expect(ws: ClientConnection, msg_type: str, **fields: Any) -> dict[str, Any]:
    """Receive until a message of ``msg_type`` whose data contains ``fields`` arrives"""
    while True:
        message = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        assert set(message) == {"id", "type", "data"}
        data = message["data"]
        if message["type"] == msg_type and all(data.get(k) == v for k, v in fields.items()):
            return message


def run(session: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(session(), timeout=30))


def test_welcome_status_and_basic_commands() -> None:
    async def session() -> None:
        async with running_server() as (_, port), connect(f"ws://127.0.0.1:{port}") as ws:
            welcome = await expect(ws, "status")
            assert welcome["data"]["state"] == "idle"
            assert "battery_level" in welcome["data"] and "device_address" in welcome["data"]

            await send(ws, "status", {}, msg_id="req-1")
            status = await expect(ws, "status")
            assert status["id"] == "req-1"
            assert status["data"]["has_control"] is False
            assert status["data"]["total_clients"] == 1

            await send(ws, "ping", msg_id="req-2")
            assert (await expect(ws, "pong"))["id"] == "req-2"

            await ws.send("not json")
            await expect(ws, "error", code="INVALID_JSON")
            await ws.send("[1, 2]")
            await expect(ws, "error", code="INVALID_MESSAGE")
            await ws.send(json.dumps({"id": "x", "data": {}}))
            await expect(ws, "error", code="MISSING_TYPE")
            await send(ws, "explode", {})
            await expect(ws, "error", code="UNKNOWN_COMMAND")
            await send(ws, "connect", {"log_level": "LOUD"})
            await expect(ws, "error", code="INVALID_LOG_LEVEL")

    run(session)


def test_connect_stream_control_broadcast_and_disconnect() -> None:
    async def session() -> None:
        async with (
            running_server() as (_, port),
            connect(f"ws://127.0.0.1:{port}") as controller,
            connect(f"ws://127.0.0.1:{port}") as observer,
        ):
            await expect(controller, "status", state="idle")
            await expect(observer, "status", state="idle")

            await send(controller, "connect", {"auto_reconnect": False, "log_level": "ERROR"})
            ack = await expect(controller, "command_ack", command="connect")
            assert ack["data"]["auto_reconnect"] is False
            connected = await expect(controller, "status", state="connected")
            assert connected["data"]["battery_level"] == 84

            packet = (await expect(observer, "eeg_data"))["data"]
            assert set(packet) == {
                "timestamp",
                "event_id",
                "counter",
                "ref",
                "drl",
                "channels",
                "feature_status",
            }
            assert list(packet["channels"]) == [f"ch{index}" for index in range(1, 13)]

            await send(observer, "connect", {})
            await expect(observer, "error", code="DEVICE_CONTROL_TAKEN")
            await send(observer, "disconnect", {})
            await expect(observer, "error", code="DEVICE_CONTROL_TAKEN")

            await send(observer, "broadcast", {"note": "hello"})
            assert (await expect(observer, "command_ack", command="broadcast"))["data"][
                "recipients"
            ] == 1
            relayed = await expect(controller, "broadcast")
            assert relayed["data"]["data"] == {"note": "hello"}

            await send(controller, "disconnect", {})
            await expect(controller, "command_ack", command="disconnect")
            idle = await expect(controller, "status", state="idle")
            assert idle["data"]["battery_level"] is None

            # Streaming has stopped: no EEG arrives after the idle status
            with pytest.raises(TimeoutError):
                while True:
                    message = json.loads(await asyncio.wait_for(controller.recv(), timeout=0.5))
                    assert message["type"] != "eeg_data"

    run(session)


def test_dashboard_is_served_on_the_same_port() -> None:
    async def session() -> None:
        async with running_server() as (_, port):
            url = f"http://127.0.0.1:{port}/"

            def fetch() -> tuple[int, bytes]:
                with urllib.request.urlopen(url, timeout=5) as response:
                    return response.status, response.read()

            status, body = await asyncio.to_thread(fetch)
            assert status == 200
            assert body == dashboard_html()

    run(session)


def test_browser_origins_need_to_be_allowed() -> None:
    async def status_for(port: int, origin: str) -> int:
        try:
            async with connect(f"ws://127.0.0.1:{port}", origin=origin) as ws:  # type: ignore[arg-type]
                await expect(ws, "status")
                return 101
        except InvalidStatus as error:
            return error.response.status_code

    async def session() -> None:
        async with running_server() as (_, port):
            assert await status_for(port, "https://app.example.com") == 403
            assert await status_for(port, "http://localhost:5173") == 101
        async with running_server(allowed_origins=("https://app.example.com",)) as (_, port):
            assert await status_for(port, "https://app.example.com") == 101
            assert await status_for(port, "https://other.example.com") == 403

    run(session)


def test_a_stalled_stream_is_reported_once_and_stops_the_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import mw75_streamer.config as config

    monkeypatch.setattr(config, "DATA_PACKET_TIMEOUT", 0.4)
    monkeypatch.setattr(config, "DATA_TIMEOUT_CHECK_INTERVAL", 0.05)
    stalled = False
    original = MW75WebSocketServer._handle_device_data

    def handle_device_data(self: MW75WebSocketServer, data: bytes) -> None:
        if not stalled:
            original(self, data)

    monkeypatch.setattr(MW75WebSocketServer, "_handle_device_data", handle_device_data)

    async def session() -> None:
        nonlocal stalled
        async with running_server() as (server, port), connect(f"ws://127.0.0.1:{port}") as ws:
            await expect(ws, "status", state="idle")
            await send(ws, "connect", {"auto_reconnect": False})
            await expect(ws, "status", state="connected")
            await expect(ws, "eeg_data")

            stalled = True
            errors: list[str] = []
            while True:
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                if message["type"] == "error":
                    errors.append(message["data"]["code"])
                if message["type"] == "status" and message["data"].get("state") == "disconnected":
                    break
            assert errors == ["DATA_STREAM_TIMEOUT"]
            assert server.mock_rfcomm_manager is None

            # The headset can be connected again
            stalled = False
            await send(ws, "connect", {"auto_reconnect": False})
            await expect(ws, "status", state="connected")
            await expect(ws, "eeg_data")

    run(session)
