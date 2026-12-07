"""
BLE Manager for MW75 EEG Streamer

Finds the headset over Bluetooth Low Energy and sends the GAIA commands that
start (and, at shutdown, stop) EEG streaming. The EEG data itself arrives on
the RFCOMM channel, not over BLE.
"""

import asyncio
from dataclasses import dataclass
from typing import Any

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData

from ..config import (
    BATTERY_CMD,
    BLE_ACTIVATION_DELAY,
    BLE_BATTERY_COMMAND,
    BLE_BATTERY_NOTIFICATION,
    BLE_COMMAND_DELAY,
    BLE_DISCOVERY_TIMEOUT,
    BLE_EEG_COMMAND,
    BLE_FAILURE_CODE,
    BLE_RAW_MODE_COMMAND,
    BLE_SUCCESS_CODE,
    DISABLE_EEG_CMD,
    DISABLE_RAW_MODE_CMD,
    ENABLE_EEG_CMD,
    ENABLE_RAW_MODE_CMD,
    GAIA_VENDOR_ID,
    MW75_COMMAND_CHAR,
    MW75_DEVICE_NAME_PATTERN,
    MW75_STATUS_CHAR,
)
from ..utils.logging import get_logger


@dataclass(frozen=True)
class GaiaResponse:
    """A GAIA frame received on the MW75 status characteristic"""

    command_id: int
    """16-bit command id as received (acknowledgments may set extra high bits)"""
    payload: bytes

    @property
    def command(self) -> int:
        """Command byte (low byte of ``command_id``), for example 0x60 for enable EEG"""
        return self.command_id & 0xFF


def parse_gaia_response(data: bytes | bytearray) -> GaiaResponse | None:
    """
    Parse a frame from the MW75 status characteristic

    Frames are ``[vendor id (2 bytes), command id (2 bytes), payload...]`` with
    vendor id 0x099A.

    Args:
        data: Notification bytes

    Returns:
        The parsed frame, or None if ``data`` is not an MW75 GAIA frame
    """
    if len(data) < 4 or (data[0] << 8 | data[1]) != GAIA_VENDOR_ID:
        return None
    return GaiaResponse(command_id=data[2] << 8 | data[3], payload=bytes(data[4:]))


@dataclass
class ActivationState:
    """
    What the headset reported while the activation commands were sent

    Acknowledgments are informational. The headset may answer the enable-EEG
    command with any status, and the raw-mode acknowledgment may arrive late
    or not at all; the headset streams regardless. Only an explicit failure
    status (``BLE_FAILURE_CODE``) on the raw-mode acknowledgment means that
    streaming could not start.
    """

    eeg_acknowledged: bool = False
    raw_mode_acknowledged: bool = False
    raw_mode_failed: bool = False
    battery_level: int | None = None

    def update(self, response: GaiaResponse) -> str:
        """
        Record one response from the headset

        Args:
            response: Parsed GAIA frame

        Returns:
            A short description of the response, for logging
        """
        payload = response.payload
        command = response.command
        if command == BLE_EEG_COMMAND:
            self.eeg_acknowledged = True
            return "EEG mode acknowledged"
        if command == BLE_RAW_MODE_COMMAND:
            if payload[:1] == bytes([BLE_FAILURE_CODE]):
                self.raw_mode_failed = True
                return "Raw mode failed to start"
            self.raw_mode_acknowledged = True
            return "Raw mode acknowledged"
        if command == BLE_BATTERY_COMMAND and len(payload) >= 2 and payload[0] == BLE_SUCCESS_CODE:
            return self._set_battery_level(payload[1])
        if command == BLE_BATTERY_NOTIFICATION and payload:
            return self._set_battery_level(payload[0])
        return f"Unhandled response 0x{response.command_id:04x} payload={payload.hex(' ')}"

    def _set_battery_level(self, level: int) -> str:
        if level > 100:
            return f"Ignored out-of-range battery level {level}"
        self.battery_level = level
        return f"Battery level: {level}%"


def is_mw75_advertisement(device: BLEDevice, advertisement: AdvertisementData) -> bool:
    """Scanner filter matching MW75 headsets by advertised name"""
    name = device.name or advertisement.local_name or ""
    return MW75_DEVICE_NAME_PATTERN in name.upper()


class BLEManager:
    """Manages BLE connection and MW75 activation sequence"""

    def __init__(self) -> None:
        self.client: BleakClient | None = None
        self.device_name: str | None = None
        self.device_address: str | None = None
        self.battery_level: int | None = None
        self.logger = get_logger(__name__)

    async def discover_and_activate(self) -> str | None:
        """
        Discover MW75 device and execute activation sequence

        Returns:
            Device name if successful, None if failed
        """
        self.logger.info("Scanning for MW75...")

        advertised_names: dict[str, str] = {}

        def match(device: BLEDevice, advertisement: AdvertisementData) -> bool:
            if not is_mw75_advertisement(device, advertisement):
                return False
            if advertisement.local_name:
                advertised_names[device.address] = advertisement.local_name
            return True

        device = await BleakScanner.find_device_by_filter(match, timeout=BLE_DISCOVERY_TIMEOUT)
        if device is None:
            self.logger.error(
                f"MW75 not found within {BLE_DISCOVERY_TIMEOUT:g}s. Make sure the headset "
                "is powered on, nearby, and not connected to another app over BLE"
            )
            return None

        # The full name finds the paired data channel and this headset again at shutdown
        self.device_name = (
            device.name or advertised_names.get(device.address) or MW75_DEVICE_NAME_PATTERN
        )
        self.device_address = device.address
        self.logger.info(f"Found MW75: {self.device_name} ({device.address})")

        if await self._activate_device(device):
            return self.device_name
        return None

    async def _activate_device(self, device: BLEDevice) -> bool:
        """
        Execute the MW75 activation sequence

        Args:
            device: BLE device to activate

        Returns:
            True if the commands were sent and the headset did not report a failure
        """
        state = ActivationState()

        def notification_handler(sender: Any, data: bytearray) -> None:
            """Record a BLE response during activation"""
            self.logger.debug(f"BLE response: {data.hex(' ')}")
            response = parse_gaia_response(data)
            if response is None:
                return
            self.logger.debug(state.update(response))
            if state.battery_level is not None and state.battery_level != self.battery_level:
                self.battery_level = state.battery_level
                self.logger.info(f"Battery level: {self.battery_level}%")

        try:
            self.client = BleakClient(device)
            await self.client.connect()
            self.logger.info("BLE connected")

            await self.client.start_notify(MW75_STATUS_CHAR, notification_handler)
            self.logger.debug("BLE notifications enabled")

            await self._send_activation_sequence()

            self.logger.info(
                "Activation acknowledgments: "
                f"EEG={'yes' if state.eeg_acknowledged else 'no'}, "
                f"raw mode={'yes' if state.raw_mode_acknowledged else 'no'}"
            )

            if state.raw_mode_failed:
                self.logger.error(
                    "The headset reported that EEG streaming could not start. "
                    "Make sure it is powered on and worn, then try again"
                )
                await self._disconnect_client()
                return False

            if not (state.eeg_acknowledged and state.raw_mode_acknowledged):
                # Common and harmless: the headset often streams without acknowledging
                self.logger.info(
                    "Not every command was acknowledged; data on the RFCOMM channel will "
                    "confirm activation"
                )
            return True

        except Exception as e:
            self.logger.error(f"BLE activation error: {e}")
            await self._disconnect_client()
            return False

    async def _disconnect_client(self) -> None:
        """Disconnect the BLE client, ignoring errors"""
        client, self.client = self.client, None
        if client is None:
            return
        try:
            await client.disconnect()
        except Exception as e:
            self.logger.debug(f"Error disconnecting BLE: {e}")

    async def _send_activation_sequence(self) -> None:
        """
        Send the MW75 activation command sequence with proper timing.

        Sequence:
        1. ENABLE_EEG → 100ms delay
        2. ENABLE_RAW_MODE → 500ms delay
        3. BATTERY_CMD → 500ms delay
        """
        self.logger.info("Sending ENABLE_EEG...")
        if self.client:
            await self.client.write_gatt_char(MW75_COMMAND_CHAR, ENABLE_EEG_CMD)
        await asyncio.sleep(BLE_ACTIVATION_DELAY)  # 100ms

        self.logger.info("Sending ENABLE_RAW_MODE...")
        if self.client:
            await self.client.write_gatt_char(MW75_COMMAND_CHAR, ENABLE_RAW_MODE_CMD)
        await asyncio.sleep(BLE_COMMAND_DELAY)  # 500ms

        # Battery check
        self.logger.info("Getting battery level...")
        if self.client:
            await self.client.write_gatt_char(MW75_COMMAND_CHAR, BATTERY_CMD)
        await asyncio.sleep(BLE_COMMAND_DELAY)  # 500ms

    async def disconnect_after_activation(self) -> None:
        """
        Disconnect BLE connection after activation is complete.

        This is required on macOS Tahoe (26+) where keeping the BLE connection open
        blocks RFCOMM delegate callbacks from being delivered.
        """
        if not self.client:
            self.logger.debug("No BLE client to disconnect")
            return

        try:
            if self.client.is_connected:
                await self.client.disconnect()
                self.logger.info("BLE disconnected (activation complete)")
            self.client = None
        except Exception as e:
            self.logger.warning(f"Error disconnecting BLE after activation: {e}")
            self.client = None

    async def cleanup(self) -> None:
        """Send disable commands and disconnect from BLE"""
        # BLE is disconnected after activation, so the client is usually None here
        if not self.client and not self.device_name:
            self.logger.debug("No BLE connection to cleanup")
            return

        # If device_name is set but client is None, we disconnected after activation
        # We need to reconnect to send disable commands to properly reset device state
        if not self.client and self.device_name:
            self.logger.info(
                "BLE was disconnected after activation - reconnecting to send disable commands..."
            )
            await self._reconnect_and_disable()
            return

        try:
            await self._send_disable_sequence()
        except Exception as e:
            self.logger.error(f"Error during BLE cleanup: {e}")
            await self._disconnect_client()
        finally:
            self._forget_device()

    def _forget_device(self) -> None:
        self.client = None
        self.device_name = None
        self.device_address = None
        self.battery_level = None

    async def _send_disable_sequence(self) -> None:
        """Send the disable command sequence to the device"""
        if not self.client:
            return

        self.logger.info("Stopping EEG streaming...")

        # Send stop commands in reverse order
        self.logger.info("Sending DISABLE_RAW_MODE...")
        await self.client.write_gatt_char(MW75_COMMAND_CHAR, DISABLE_RAW_MODE_CMD)
        await asyncio.sleep(BLE_ACTIVATION_DELAY)

        self.logger.info("Sending DISABLE_EEG...")
        await self.client.write_gatt_char(MW75_COMMAND_CHAR, DISABLE_EEG_CMD)
        await asyncio.sleep(BLE_COMMAND_DELAY)

        await self.client.disconnect()
        self.logger.info("EEG streaming disabled and BLE disconnected")

    async def _find_activated_device(self, device_name: str) -> BLEDevice | None:
        """
        Find the headset that was activated: by address, then by name

        The name scan covers a headset whose BLE address (or macOS identifier)
        changed during the session; it may also match another MW75 nearby.
        """
        address = self.device_address
        name = device_name.upper()

        def same_address(device: BLEDevice, advertisement: AdvertisementData) -> bool:
            return device.address == address

        def same_name(device: BLEDevice, advertisement: AdvertisementData) -> bool:
            return name in (device.name or advertisement.local_name or "").upper()

        timeout = BLE_DISCOVERY_TIMEOUT
        if address:
            device = await BleakScanner.find_device_by_filter(same_address, timeout=timeout)
            if device:
                return device
            self.logger.debug(f"{device_name} not found at {address}; looking for it by name")
            timeout /= 2
        return await BleakScanner.find_device_by_filter(same_name, timeout=timeout)

    async def _reconnect_and_disable(self) -> None:
        """Reconnect to BLE and send disable commands to reset device state"""
        if not self.device_name:
            self.logger.warning("Cannot reconnect for cleanup - device name not available")
            return

        try:
            self.logger.debug(f"Scanning for {self.device_name} to send disable commands...")
            target_device = await self._find_activated_device(self.device_name)

            if not target_device:
                self.logger.warning(
                    f"Could not find {self.device_name} for cleanup - device may be out of range"
                )
                return

            # Reconnect and send disable commands
            self.logger.debug("Reconnecting to BLE for cleanup...")
            self.client = BleakClient(target_device)
            await self.client.connect()
            self.logger.debug("BLE reconnected for cleanup")

            await self._send_disable_sequence()

        except Exception as e:
            self.logger.warning(f"Error during BLE reconnection for cleanup: {e}")
            await self._disconnect_client()
        finally:
            self._forget_device()
