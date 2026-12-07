"""
MW75 EEG Streamer - Main Entry Point

Clean main function and CLI interface for the MW75 EEG streamer.
"""

import argparse
import asyncio
import logging
import sys
import time
import webbrowser
from collections.abc import Callable
from logging import Logger
from typing import TYPE_CHECKING, Any

from . import __version__
from .data.packet_processor import PacketProcessor
from .utils.logging import get_logger, setup_logging

# Type checking imports
if TYPE_CHECKING:
    # Import the actual type for MyPy, even if it might not work at runtime
    try:
        from .device.mw75_device import MW75Device
    except ImportError:
        # On platforms where PyObjC dependencies aren't available
        MW75Device = Any  # type: ignore

# Runtime platform detection
if sys.platform == "darwin" or sys.platform == "win32":
    from .device.mw75_device import MW75Device as _MW75Device
else:
    _MW75Device = None

# Mock device support (cross-platform)
from .data.packet_processor import EEGPacket
from .data.streamers import CSVWriter, LSLStreamer, StdoutStreamer, WebSocketStreamer
from .device.mock_rfcomm_manager import MockRFCOMMManager
from .panel.panel_server import PanelServer, WebSocketLogHandler


class MW75Streamer:
    """Main MW75 EEG streamer application"""

    device: "MW75Device"

    def __init__(
        self,
        csv_file: str | None = None,
        extra_file: str | None = None,
        websocket_url: str | None = None,
        lsl_stream_name: str | None = None,
        panel_server: PanelServer | None = None,
        verbose: bool | None = False,
        eeg_callback: Callable[[EEGPacket], None] | None = None,
        raw_data_callback: Callable[[bytes], None] | None = None,
        other_event_callback: Callable[[bytes], None] | None = None,
        use_mock: bool = False,
    ):
        """
        Initialize MW75 streamer

        Args:
            csv_file: Path for EEG CSV output file
            extra_file: Path for other events CSV output file
            websocket_url: WebSocket URL for real-time streaming
            lsl_stream_name: LSL stream name for LSL streaming
            panel_server: Panel server for browser dashboard
            verbose: Enable verbose logging
            eeg_callback: Custom callback function for EEG packets (receives EEGPacket objects)
            raw_data_callback: Custom callback function for raw device data (receives bytes)
            other_event_callback: Custom callback function for non-EEG events (receives bytes)
            use_mock: Use mock device for development (cross-platform)
        """
        # Store custom callbacks
        self.eeg_callback = eeg_callback
        self.raw_data_callback = raw_data_callback
        self.other_event_callback = other_event_callback
        # LSL output is optional; a missing pylsl/liblsl raises ImportError to the caller.
        # It is created first, so that error leaves no open files or connections behind.
        self.lsl_streamer = LSLStreamer(lsl_stream_name) if lsl_stream_name else None
        self.csv_writer = CSVWriter(csv_file, extra_file)
        self.websocket_streamer = WebSocketStreamer(websocket_url)
        self.verbose = verbose

        # Suppress stdout printing when browser panel is used or custom callback is provided
        if panel_server is not None:
            self.stdout_streamer = None
        else:
            self.stdout_streamer = StdoutStreamer(
                print_header=(
                    not csv_file and not websocket_url and not lsl_stream_name and not eeg_callback
                )
            )
        self.packet_processor = PacketProcessor(self.verbose or False)

        self.logger = get_logger(__name__)

        # Panel server relay and runtime stats
        self.panel_server = panel_server
        self._announced_streaming = False
        self.last_counter: int | None = None
        self.dropped_packets: int = 0
        self._rate_times: list[float] = []
        self._last_stats_emit: float = 0.0

        # Store mock flag
        self.use_mock = use_mock
        self.mock_rfcomm_manager: MockRFCOMMManager | None = None

        # Initialize device with data callback
        if use_mock:
            # Mock mode - no device needed, we'll create mock manager directly
            self.device = None  # type: ignore
            self.logger.info("Using mock MW75 device (no hardware required)")
        else:
            if _MW75Device is None:
                raise RuntimeError("MW75Device not available on this platform")
            self.device = _MW75Device(self._handle_device_data)

    def set_verbose(self, verbose: bool) -> None:
        """
        Enable or disable verbose logging including checksum error messages

        Args:
            verbose: True to enable verbose logging, False to suppress it
        """
        self.verbose = verbose
        self.packet_processor.verbose = verbose
        self.logger.debug(f"Verbose logging {'enabled' if verbose else 'disabled'}")

    def _handle_device_data(self, data: bytes) -> None:
        """Handle raw data received from MW75 device"""
        # Call raw data callback if provided
        if self.raw_data_callback:
            try:
                self.raw_data_callback(data)
            except Exception as e:
                self.logger.error(f"Error in raw data callback: {e}")

        # Process the data into packets
        self.packet_processor.process_data_buffer(
            data, self._handle_eeg_packet, self._handle_other_event
        )

    def _handle_eeg_packet(self, packet: EEGPacket) -> None:
        """Handle processed EEG packet"""
        # Call user's custom EEG callback if provided
        if self.eeg_callback:
            try:
                self.eeg_callback(packet)
            except Exception as e:
                self.logger.error(f"Error in EEG callback: {e}")

        # Sequence tracking for dropped packets
        try:
            if self.last_counter is not None:
                expected = (self.last_counter + 1) % 256
                if packet.counter != expected:
                    dropped = (packet.counter - expected) % 256
                    self.dropped_packets += dropped
            self.last_counter = packet.counter
        except Exception:
            pass

        # Write to CSV file if specified
        if self.csv_writer.eeg_file:
            self.csv_writer.write_eeg_packet(packet)
        elif (
            self.stdout_streamer
            and not self.websocket_streamer.connected
            and not self.lsl_streamer
            and not self.eeg_callback
        ):
            # Write to stdout if no other outputs
            self.stdout_streamer.write_eeg_packet(packet)

        # Send to WebSocket if connected
        self.websocket_streamer.send_eeg_data(packet)

        # Send to LSL if configured
        if self.lsl_streamer:
            self.lsl_streamer.send_eeg_data(packet)

        # Debug logging
        self.logger.debug(
            f"EEG Packet: counter={packet.counter}, channels={len(packet.channels)}, checksum=OK"
        )

        # Relay to panel if clients are connected
        if self.panel_server:
            if not self._announced_streaming:
                self._announced_streaming = True
                self._publish_device_state("streaming")
            # Lightweight rate tracking (packets per 5s window)
            now = time.time()
            self._rate_times.append(now)
            five_sec_ago = now - 5.0
            self._rate_times = [t for t in self._rate_times if t > five_sec_ago]

            # Publish EEG
            self.panel_server.publish_eeg(packet.to_dict())

            # Throttle stats emission to 5 Hz
            if now - self._last_stats_emit > 0.2:
                stats = self.packet_processor.get_final_stats()
                current_rate = len(self._rate_times) / 5.0
                self.panel_server.publish_stats(
                    {
                        "total_packets": stats.total_packets,
                        "invalid_packets": stats.invalid_packets,
                        "valid_packets": stats.valid_packets,
                        "error_rate": stats.error_rate,
                        "dropped_packets": self.dropped_packets,
                        "rate": current_rate,
                    }
                )
                self._last_stats_emit = now

    def _handle_other_event(self, packet: bytes) -> None:
        """Handle non-EEG events"""
        # Call user's custom other event callback if provided
        if self.other_event_callback:
            try:
                self.other_event_callback(packet)
            except Exception as e:
                self.logger.error(f"Error in other event callback: {e}")

        self.csv_writer.write_other_event(packet)

        event_id = packet[1] if len(packet) > 1 else 0
        counter = packet[3] if len(packet) > 3 else 0
        self.logger.debug(f"Other Event: event_id={event_id}, counter={counter}")

    async def start_streaming(self) -> bool:
        """
        Start the MW75 streaming process

        Returns:
            True if streaming completed successfully, False otherwise
        """
        success = False
        canceled = False
        try:
            self.logger.info("MW75 EEG Streamer - Starting...")
            self._publish_device_state("connecting")

            if self.use_mock:
                # Mock mode - create and run mock RFCOMM manager
                success = await self._start_mock_streaming()
            else:
                # Real device mode
                success = await self.device.connect_and_stream()

            success = bool(success)
            return success

        except asyncio.CancelledError:
            canceled = True  # Ctrl+C in mock mode: a normal stop
            raise
        except Exception as e:
            self.logger.error(f"Error during streaming: {e}")
            return False
        finally:
            await self._cleanup()
            self._publish_device_state("stopped" if success or canceled else "error")

    def _publish_device_state(self, state: str) -> None:
        """Tell the dashboard about the headset (no-op without ``--browser``)"""
        if not self.panel_server:
            return
        info: dict[str, Any] = {"state": state, "mock": self.use_mock, "version": __version__}
        if self.use_mock:
            if self.mock_rfcomm_manager:
                info["name"] = self.mock_rfcomm_manager.device_name
                info["address"] = self.mock_rfcomm_manager.device_address
        elif self.device is not None:
            ble = self.device.ble_manager
            info["name"] = ble.device_name
            info["address"] = self.device.device_address
            info["battery_level"] = ble.battery_level
        # Cleanup forgets the headset's details; keep the last known ones
        self.panel_server.publish_device(**{k: v for k, v in info.items() if v is not None})

    async def _start_mock_streaming(self) -> bool:
        """Start mock device streaming"""
        try:
            self.logger.info("Connecting to mock MW75 device...")

            # Create mock RFCOMM manager
            self.mock_rfcomm_manager = MockRFCOMMManager("MW75-MOCK", self._handle_device_data)

            if not self.mock_rfcomm_manager.connect():
                self.logger.error("Mock RFCOMM connection failed")
                return False

            self.logger.info("Mock device connected - streaming synthetic data at ~500Hz")

            # Run mock streaming loop (blocking call, runs in executor)
            await asyncio.get_running_loop().run_in_executor(
                None, self.mock_rfcomm_manager.run_until_stopped
            )

            return True

        except Exception as e:
            self.logger.error(f"Mock streaming error: {e}")
            return False

    async def _cleanup(self) -> None:
        """Clean up all resources"""
        self.logger.info("Cleaning up streamer resources...")

        # Print final statistics
        stats = self.packet_processor.get_final_stats()
        if stats.total_packets > 0:
            self.logger.info(
                f"Final Stats: {stats.total_packets} packets, "
                f"{stats.valid_packets} valid ({100 - stats.error_rate:.1f}%), "
                f"{stats.invalid_packets} invalid ({stats.error_rate:.1f}%)"
            )

        # Clean up mock manager if used
        if self.mock_rfcomm_manager:
            try:
                self.mock_rfcomm_manager.close()
                self.mock_rfcomm_manager = None
            except Exception as e:
                self.logger.error(f"Error closing mock RFCOMM: {e}")

        # Close output streams
        self.csv_writer.close()
        self.websocket_streamer.close()
        if self.lsl_streamer:
            self.lsl_streamer.close()

        self.logger.info("Cleanup complete - stream stopped safely")


def build_parser() -> argparse.ArgumentParser:
    """Build the ``mw75-streamer`` command-line parser"""
    parser = argparse.ArgumentParser(
        prog="mw75-streamer",
        description=(
            "Stream 12-channel EEG from MW75 Neuro headphones to CSV files, a WebSocket\n"
            "server, Lab Streaming Layer, a browser dashboard, or stdout."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  mw75-streamer                                  EEG data to stdout (CSV format)
  mw75-streamer --browser                        open the live dashboard in your browser
  mw75-streamer --csv eeg.csv                    EEG to a CSV file
  mw75-streamer --csv eeg.csv --extra events.csv EEG and other device events to CSV files
  mw75-streamer --ws ws://localhost:8080         stream JSON packets to a WebSocket server
  mw75-streamer --lsl MW75_EEG                   publish a Lab Streaming Layer outlet
  mw75-streamer --mock --browser                 try everything without hardware

The single-dash forms (-csv, -extra, -ws, -lsl) are still accepted.
""",
    )

    outputs = parser.add_argument_group("outputs (combine as many as you like)")
    outputs.add_argument(
        "--csv",
        "--csv-file",
        "-csv",
        dest="csv_file",
        metavar="PATH",
        help="write EEG packets (event ID 239) to a CSV file; without any output, EEG goes to stdout",
    )
    outputs.add_argument(
        "--extra",
        "--extra-file",
        "-extra",
        dest="extra_file",
        metavar="PATH",
        help="write non-EEG device events to a second CSV file (discarded otherwise)",
    )
    outputs.add_argument(
        "--ws",
        "--websocket",
        "-ws",
        dest="websocket",
        metavar="URL",
        help="stream EEG packets as JSON to a WebSocket server (ws:// or wss://)",
    )
    outputs.add_argument(
        "--lsl",
        "--lsl-stream",
        "-lsl",
        dest="lsl_stream",
        metavar="NAME",
        help='publish a Lab Streaming Layer outlet with this name (e.g. "MW75_EEG"); needs pylsl',
    )
    outputs.add_argument(
        "-b",
        "--browser",
        action="store_true",
        help="serve the live dashboard and open it in your browser",
    )

    panel = parser.add_argument_group("dashboard")
    panel.add_argument(
        "--panel-host",
        default="localhost",
        help="interface for the dashboard server (default: %(default)s)",
    )
    panel.add_argument(
        "--panel-port",
        type=int,
        default=8090,
        help="port for the dashboard server (default: %(default)s)",
    )

    parser.add_argument(
        "--mock",
        action="store_true",
        help="use a simulated headset (no hardware needed, works on every platform)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="enable debug logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """
    Parse command line arguments

    Exits with status 2 on invalid arguments and 0 after ``--help``/``--version``.
    """
    args = build_parser().parse_args(argv)

    if not args.csv_file and not args.websocket and not args.lsl_stream and not args.browser:
        print("No output specified - streaming EEG data to stdout", file=sys.stderr)

    return args


def show_output_configuration(args: argparse.Namespace, logger: Logger) -> None:
    """Display output configuration to user"""
    logger.info("Streaming data to:")

    if args.csv_file:
        logger.info(f"EEG CSV (Event ID 239): {args.csv_file}")
        if args.extra_file:
            logger.info(f"Other Events CSV: {args.extra_file}")
        else:
            logger.info("Other Events: discarded (use --extra to save)")
    if args.websocket:
        logger.info(f"WebSocket EEG Stream: {args.websocket}")
    if args.lsl_stream:
        logger.info(f"LSL Stream: {args.lsl_stream} (Lab Streaming Layer)")
    if args.browser:
        logger.info(f"Browser dashboard: http://{args.panel_host}:{args.panel_port}/")
    if not (args.csv_file or args.websocket or args.lsl_stream or args.browser):
        logger.info("EEG Data: stdout (console)")

    logger.info("Press Ctrl+C to stop streaming")


def open_dashboard(url: str, logger: Logger) -> None:
    """Open the dashboard in the default browser, or tell the user where it is"""
    try:
        opened = webbrowser.open(url)
    except webbrowser.Error:
        opened = False
    if opened:
        logger.info(f"Dashboard opened in your browser: {url}")
    else:
        logger.info(f"Open the dashboard in a browser: {url}")


async def main(args: argparse.Namespace | None = None) -> int:
    """
    Run the streamer CLI

    Args:
        args: Parsed arguments; parsed from ``sys.argv`` when omitted

    Returns:
        Process exit code (0 on a clean stop, 1 on failure)
    """
    if args is None:
        args = parse_arguments()

    setup_logging(args.verbose, "mw75_streamer")
    logger = get_logger(__name__)

    # Check if running on supported platform (skip check if using mock)
    if not args.mock and _MW75Device is None:
        logger.error("MW75 device support is only available on macOS and Windows")
        logger.error("Current platform: %s", sys.platform)
        logger.info("Tip: Use --mock flag for cross-platform development with synthetic data")
        logger.info(
            "For cross-platform support contributions, see: https://github.com/arctop/mw75-streamer/blob/main/CONTRIBUTING.md"
        )
        return 1

    # Optional browser dashboard, served over HTTP by the panel server
    panel_server: PanelServer | None = None
    ws_log_handler: WebSocketLogHandler | None = None
    if args.browser:
        panel_server = PanelServer(host=args.panel_host, port=args.panel_port)
        try:
            panel_server.start_background()
        except (OSError, RuntimeError) as e:
            logger.error(f"Could not start the dashboard on port {args.panel_port}: {e}")
            logger.info("Choose another port with --panel-port")
            return 1

    show_output_configuration(args, logger)

    try:
        try:
            streamer = MW75Streamer(
                csv_file=args.csv_file,
                extra_file=args.extra_file,
                websocket_url=args.websocket,
                lsl_stream_name=args.lsl_stream,
                panel_server=panel_server,
                verbose=args.verbose,
                use_mock=args.mock,
            )
        except (ImportError, OSError, RuntimeError) as e:
            logger.error(f"Could not start the streamer: {e}")
            return 1

        if panel_server:
            # Forward the package's log records to the dashboard
            ws_log_handler = WebSocketLogHandler(panel_server)
            ws_log_handler.setLevel(logging.DEBUG if args.verbose else logging.INFO)
            ws_log_handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s - %(name)s - %(levelname)s - %(message)s", datefmt="%H:%M:%S"
                )
            )
            logging.getLogger("mw75_streamer").addHandler(ws_log_handler)
            open_dashboard(panel_server.url, logger)

        success = await streamer.start_streaming()
    finally:
        if panel_server:
            if ws_log_handler:
                logging.getLogger("mw75_streamer").removeHandler(ws_log_handler)
            panel_server.stop_background()

    if not success:
        logger.error("Streaming failed")
        return 1
    return 0


def cli_main(argv: list[str] | None = None) -> None:
    """Synchronous entry point for the ``mw75-streamer`` console script"""
    args = parse_arguments(argv)
    try:
        exit_code = asyncio.run(main(args))
    except KeyboardInterrupt:
        # Ctrl+C is the normal way to stop streaming
        print("\nInterrupted by user", file=sys.stderr)
        exit_code = 0
    except Exception as e:
        print(f"\nUnexpected error: {e}", file=sys.stderr)
        exit_code = 1
    sys.exit(exit_code)


if __name__ == "__main__":
    cli_main()
