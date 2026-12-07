"""
RFCOMM Manager for MW75 EEG Streamer

Handles Bluetooth RFCOMM connection and data streaming using macOS IOBluetooth framework.

IOBluetooth delivers channel events to the delegate only while the main thread's
NSRunLoop runs, so ``run_until_stopped`` (or a caller that pumps the run loop
itself, like the WebSocket server) must run on the main thread.
"""

import ctypes
import os
import sys
from collections.abc import Callable
from typing import Any, Optional

import objc
from Foundation import NSDate, NSObject, NSRunLoop
from IOBluetooth import IOBluetoothDevice

from ..config import RFCOMM_CHANNEL, RFCOMM_CONNECTION_TIMEOUT
from ..utils.logging import get_logger
from .stream_watchdog import StreamWatchdog

RUNLOOP_SLICE_SECONDS = 0.001
QOS_CLASS_USER_INTERACTIVE = 0x21


class RFCOMMDelegate(NSObject):
    """RFCOMM delegate for handling Bluetooth data reception"""

    def initWithCallback_(self, callback: Callable[[bytes], None]) -> Optional["RFCOMMDelegate"]:
        """Initialize with data callback function"""
        self = objc.super(RFCOMMDelegate, self).init()
        if self is None:
            return None
        self.data_callback = callback
        self.connected = False
        self.closed = False
        self.open_status: int | None = None
        self.channel = None
        self.logger = get_logger(__name__)

        return self

    def rfcommChannelOpenComplete_status_(self, rfcommChannel: Any, status: int) -> None:
        """Handle RFCOMM channel open completion"""
        self.logger.debug(f"RFCOMM delegate callback fired! status=0x{status:08x}")
        self.open_status = status

        if status == 0:
            self.logger.info("RFCOMM connected successfully")
            self.connected = True
            self.channel = rfcommChannel
        else:
            self.logger.error(f"RFCOMM failed: 0x{status & 0xFFFFFFFF:08x}")

    def rfcommChannelData_data_length_(
        self, rfcommChannel: Any, dataPointer: Any, dataLength: int
    ) -> None:
        """Handle incoming RFCOMM data"""
        self.logger.debug("RFCOMM data received: %d bytes", dataLength)

        try:
            data = ctypes.string_at(dataPointer, dataLength)

            # Forward data to packet processor for buffering and framing
            if self.data_callback is not None:
                self.data_callback(data)
        except Exception as e:
            self.logger.error(f"Error processing RFCOMM data: {e}")

    def rfcommChannelClosed_(self, rfcommChannel: Any) -> None:
        """Handle RFCOMM channel closed"""
        self.logger.info("RFCOMM channel closed")
        self.connected = False
        self.closed = True
        self.channel = None


class RFCOMMManager:
    """Manages RFCOMM connection and data streaming"""

    def __init__(self, device_name: str, data_callback: Callable[[bytes], None]):
        """
        Initialize RFCOMM manager

        Args:
            device_name: Name of the MW75 device to connect to
            data_callback: Function to call when data is received
        """
        self.device_name = device_name
        self.data_callback = data_callback
        self.delegate: RFCOMMDelegate | None = None
        self.connected = False
        self.should_stop = False
        self.device_address: str | None = None
        self.stream_error: str | None = None
        """Why streaming ended abnormally (channel closed or stalled); None otherwise"""
        self.stream_stalled = False
        """True when ``stream_error`` reports a data stall rather than a closed channel"""
        self.logger = get_logger(__name__)
        self._watchdog = StreamWatchdog()
        self._channel: Any = None

    def connect(self) -> bool:
        """
        Connect to RFCOMM channel and start data streaming

        Returns:
            True if connection successful, False otherwise
        """
        self.stream_error = None
        self.stream_stalled = False
        self.logger.info(f"Looking for paired Bluetooth device: {self.device_name}")

        # Find paired device
        target_device = self._find_paired_device()
        if not target_device:
            return False

        # Create delegate and connect
        return self._establish_connection(target_device)

    def _find_paired_device(self) -> IOBluetoothDevice | None:
        """
        Find the paired Bluetooth device matching the device name

        Returns:
            IOBluetoothDevice if found, None otherwise
        """
        paired_devices = IOBluetoothDevice.pairedDevices()
        target_device = None

        if paired_devices:
            self.logger.info(f"Found {len(paired_devices)} paired Bluetooth devices")
            for device in paired_devices:
                device_name = device.name()
                device_address = device.addressString()
                self.logger.debug(f"   - {device_name or 'Unknown'} ({device_address})")
                if device_name and self.device_name.upper() in device_name.upper():
                    target_device = device
                    self.device_address = device_address
                    self.logger.info(
                        f"Found matching paired device: {device_name} ({device_address})"
                    )
                    break

        if not target_device:
            self.logger.error(f"No paired device found matching '{self.device_name}'")
            self.logger.info("Please ensure MW75 is paired via System Settings > Bluetooth")

        return target_device

    def _on_data(self, data: bytes) -> None:
        """Delegate data hook: feed the watchdog, then the caller's callback"""
        self._watchdog.data_received()
        self.data_callback(data)

    def _establish_connection(self, device: IOBluetoothDevice) -> bool:
        """
        Establish RFCOMM connection to the device

        Args:
            device: IOBluetoothDevice to connect to

        Returns:
            True if connection successful, False otherwise
        """
        self.delegate = RFCOMMDelegate.alloc().initWithCallback_(self._on_data)
        self.logger.info(f"Connecting RFCOMM to {self.device_name}...")

        # Open RFCOMM channel; PyObjC returns (IOReturn, channel) for the out-parameter
        result = device.openRFCOMMChannelAsync_withChannelID_delegate_(
            None, RFCOMM_CHANNEL, self.delegate
        )
        status, channel = result if isinstance(result, tuple) else (result, None)
        self._channel = channel
        self.logger.debug(f"RFCOMM channel {RFCOMM_CHANNEL} open request: status={status}")
        if status:
            self.logger.error(
                f"Could not open RFCOMM channel {RFCOMM_CHANNEL} "
                f"(IOReturn 0x{status & 0xFFFFFFFF:08x}). Is the headset connected to this Mac?"
            )
            return False

        # Wait for connection with timeout
        return self._wait_for_connection()

    def _wait_for_connection(self) -> bool:
        """
        Wait for RFCOMM connection to establish

        Returns:
            True if connection established within timeout, False otherwise
        """
        self.logger.debug("Waiting for delegate callback...")
        runloop = NSRunLoop.currentRunLoop()
        end_time = NSDate.dateWithTimeIntervalSinceNow_(RFCOMM_CONNECTION_TIMEOUT)

        while NSDate.date().compare_(end_time) == -1:
            runloop.runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.1))
            if not self.delegate:
                break
            if self.delegate.connected:
                self.connected = True
                self._watchdog.start()
                self.logger.info("RFCOMM connected - data is flowing!")
                return True
            if self.delegate.open_status:
                # The delegate already logged the failure status
                return False

        self.logger.error(f"RFCOMM connection timeout after {RFCOMM_CONNECTION_TIMEOUT}s")
        return False

    def _set_high_priority(self) -> None:
        """
        Raise the scheduling priority of the streaming thread (best effort)

        The thread's quality-of-service class is set to user-interactive, which
        needs no privileges. When running as root, the process niceness is also
        lowered to -10.
        """
        if sys.platform != "darwin":  # pragma: no cover - this module is macOS-only
            return

        try:
            libsystem = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            set_qos = libsystem.pthread_set_qos_class_self_np
            set_qos.argtypes = (ctypes.c_uint, ctypes.c_int)
            set_qos.restype = ctypes.c_int
            result = set_qos(QOS_CLASS_USER_INTERACTIVE, 0)
            if result == 0:
                self.logger.debug("Streaming thread QoS set to user-interactive")
            else:
                self.logger.debug(f"Could not set streaming thread QoS (error {result})")
        except (OSError, AttributeError) as e:
            self.logger.debug(f"Could not set streaming thread QoS: {e}")

        if os.geteuid() != 0:
            self.logger.debug("Process priority unchanged (lowering niceness requires sudo)")
            return
        try:
            before = os.nice(0)
            after = os.nice(-10)
            self.logger.info(f"Process niceness lowered from {before} to {after}")
        except OSError as e:
            self.logger.warning(f"Could not raise process priority: {e}")

    def _record_stream_failure(self, message: str, stalled: bool = False) -> None:
        """Record an abnormal stream end unless a stop was requested"""
        if self.should_stop:
            return
        self.stream_error = message
        self.stream_stalled = stalled
        self.logger.error(message)

    def check_stream(self) -> bool:
        """
        Check the channel between run-loop slices

        Records ``stream_error`` when the device closed the channel or data
        stopped arriving (see ``StreamWatchdog``).

        Returns:
            True while the stream is healthy, False once it has ended
        """
        if self.stream_error:
            return False
        if self.delegate is not None and self.delegate.closed:
            self._record_stream_failure("RFCOMM channel closed by device")
            return False
        stall = self._watchdog.check()
        if stall:
            self._record_stream_failure(stall, stalled=True)
            return False
        return True

    def run_until_stopped(self) -> None:
        """
        Run the RFCOMM event loop until stop is requested or the stream ends

        An abnormal end (channel closed by the device, data stall) is recorded
        in ``stream_error`` so callers can report the session as failed.
        """
        if not self.connected:
            self.logger.error("Cannot run - RFCOMM not connected")
            return

        self.logger.info("Data streaming... Press Ctrl+C to stop")

        # Set high priority for better real-time performance
        self._set_high_priority()

        runloop = NSRunLoop.currentRunLoop()
        while not self.should_stop:
            # Use short intervals for responsive event handling
            runloop.runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(RUNLOOP_SLICE_SECONDS))
            if not self.check_stream():
                break

        self.connected = False

    def stop(self) -> None:
        """Signal to stop the RFCOMM event loop"""
        self.logger.info("Stop requested for RFCOMM event loop")
        self.should_stop = True

    def close(self) -> None:
        """Close RFCOMM connection"""
        channel = (self.delegate.channel if self.delegate else None) or self._channel
        if channel is not None and not (self.delegate and self.delegate.closed):
            try:
                self.logger.info("Closing RFCOMM channel...")
                channel.closeChannel()
                self.logger.info("RFCOMM channel closed")
            except Exception as e:
                self.logger.error(f"Error closing RFCOMM: {e}")
        else:
            self.logger.debug("No RFCOMM channel to close")

        # Reset state for potential reuse
        self.connected = False
        self.should_stop = False
        self.delegate = None
        self._channel = None
