"""
Panel server for ``mw75-streamer --browser``

Serves the browser dashboard over HTTP (``GET /``) and relays EEG packets,
runtime statistics, device state and log records to connected browsers over a
WebSocket on the same port (``/ws``). The server runs on its own event loop
thread; the streaming path only hands messages over, from any thread.
"""

import asyncio
import json
import logging
import threading
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, broadcast, serve
from websockets.exceptions import ConnectionClosed

from ..utils.logging import get_logger
from ..web import DEFAULT_WS_PATH, dashboard_request_handler

QUEUE_SIZE = 4096  # about 8 s of EEG at 500 Hz; newer messages are dropped beyond this
START_TIMEOUT = 5.0  # seconds to wait for the background server to start


class PanelServer:
    """Serves the dashboard and relays streamer data to connected browsers"""

    def __init__(self, host: str = "localhost", port: int = 8090):
        """
        Initialize the panel server

        Args:
            host: Host to bind to
            port: Port for both the dashboard page and its WebSocket (0 picks a free one)
        """
        self.host = host
        self.port = port
        self.logger = get_logger(__name__)
        self.server: Server | None = None
        self.clients: set[ServerConnection] = set()
        self.dropped_messages = 0
        self._device: dict[str, Any] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[dict[str, Any]] | None = None
        self._dispatch_task: asyncio.Task[None] | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        """Address of the dashboard page"""
        host = "localhost" if self.host in ("", "0.0.0.0", "::") else self.host
        if ":" in host:
            host = f"[{host}]"
        return f"http://{host}:{self.port}/"

    async def start(self) -> None:
        """Start the server in the current event loop"""
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=QUEUE_SIZE)
        self.server = await serve(
            self._handle_client,
            self.host,
            self.port,
            process_request=dashboard_request_handler(
                DEFAULT_WS_PATH,
                origin_hint="Only pages served by this computer may connect to the dashboard.",
            ),
        )
        if self.port == 0:  # an ephemeral port was requested; report the real one
            self.port = self.server.sockets[0].getsockname()[1]
        self._dispatch_task = asyncio.create_task(self._dispatcher())
        self.logger.info(f"Dashboard available at {self.url}")

    async def stop(self) -> None:
        """Stop the server and disconnect clients"""
        if self._dispatch_task:
            self._dispatch_task.cancel()
            try:
                await self._dispatch_task
            except asyncio.CancelledError:
                pass
            self._dispatch_task = None

        if self.server:
            self.logger.info("Stopping panel server...")
            self.server.close()
            await self.server.wait_closed()
            self.server = None
            self.logger.info("Panel server stopped")
        self.clients.clear()

    def start_background(self) -> None:
        """
        Start the server on a dedicated event loop thread

        Raises:
            OSError: if the server cannot listen (for example, the port is in use)
            RuntimeError: if the server does not start within ``START_TIMEOUT``
        """
        if self._thread and self._thread.is_alive():
            return

        started = threading.Event()
        errors: list[BaseException] = []

        def run() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                try:
                    loop.run_until_complete(self.start())
                except BaseException as e:  # reported to the caller below
                    errors.append(e)
                    self._loop = None
                    return
                finally:
                    started.set()
                loop.run_forever()
                loop.run_until_complete(self.stop())
            finally:
                loop.close()

        self._thread = threading.Thread(target=run, daemon=True, name="PanelServer")
        self._thread.start()
        if not started.wait(START_TIMEOUT):
            raise RuntimeError("The dashboard server did not start in time")
        if errors:
            self._thread.join()
            self._thread = None
            raise errors[0]

    def stop_background(self) -> None:
        """Stop the background server thread"""
        loop, thread = self._loop, self._thread
        if loop is None or thread is None:
            return
        try:
            loop.call_soon_threadsafe(loop.stop)
        except RuntimeError:
            pass  # loop already closed
        thread.join(timeout=5.0)
        self._thread = None
        self._loop = None

    async def _handle_client(self, websocket: ServerConnection) -> None:
        self.clients.add(websocket)
        self.logger.info(f"Panel client connected ({len(self.clients)} active client(s))")
        try:
            if self._device:
                await websocket.send(json.dumps({"type": "device", **self._device}))
            async for _message in websocket:
                pass  # the dashboard does not send commands to the panel
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(websocket)
            self.logger.info(f"Panel client disconnected ({len(self.clients)} active client(s))")

    async def _dispatcher(self) -> None:
        """Drain the queue and broadcast each message to the connected clients"""
        assert self._queue is not None
        while True:
            payload = await self._queue.get()
            if self.clients:
                broadcast(self.clients, json.dumps(payload))

    def _put(self, payload: dict[str, Any]) -> None:
        """Queue a message; runs on the server loop"""
        if self._queue is None or not self.clients:
            return
        try:
            self._queue.put_nowait(payload)
        except asyncio.QueueFull:
            self.dropped_messages += 1

    def _call_on_loop(self, callback: Any, *args: Any) -> None:
        """Run ``callback`` on the server loop; safe from any thread"""
        loop = self._loop
        if loop is None:
            return
        try:
            loop.call_soon_threadsafe(callback, *args)
        except RuntimeError:
            pass  # loop closed during shutdown

    def _update_device(self, info: dict[str, Any]) -> None:
        self._device.update(info)
        self._put({"type": "device", **self._device})

    def publish_eeg(self, packet: dict[str, Any]) -> None:
        """Send an EEG packet (``EEGPacket.to_dict()``) to the dashboards"""
        if self.clients:
            self._call_on_loop(self._put, {"type": "eeg_data", **packet})

    def publish_stats(self, stats: dict[str, Any]) -> None:
        """Send runtime statistics to the dashboards"""
        if self.clients:
            self._call_on_loop(self._put, {"type": "stats", **stats})

    def publish_log(self, record: dict[str, Any]) -> None:
        """Send a log record to the dashboards"""
        if self.clients:
            self._call_on_loop(self._put, {"type": "log", **record})

    def publish_device(self, **info: Any) -> None:
        """
        Update the headset state shown by the dashboards

        Fields are merged into the current state, which new clients receive on
        connect: ``state``, ``name``, ``address``, ``battery_level``, ``mock``
        and ``version``.
        """
        if self._loop is None:
            self._device.update(info)
        else:
            self._call_on_loop(self._update_device, info)


class WebSocketLogHandler(logging.Handler):
    """Logging handler that forwards log records to the PanelServer."""

    def __init__(self, panel: PanelServer):
        super().__init__()
        self.panel = panel

    def emit(self, record: logging.LogRecord) -> None:  # pragma: no cover
        try:
            payload = {
                "level": record.levelname,
                "logger": record.name,
                "message": self.format(record),
                "time": getattr(record, "asctime", None),
            }
            self.panel.publish_log(payload)
        except Exception:
            # Never raise from logging handler
            pass
