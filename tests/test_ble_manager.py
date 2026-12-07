"""BLE activation: GAIA response parsing and the activation/cleanup sequences, with fakes."""

import asyncio
from collections.abc import Callable
from typing import Any, ClassVar

import pytest
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData

from mw75_streamer.config import (
    BATTERY_CMD,
    BLE_ACTIVATION_DELAY,
    BLE_COMMAND_DELAY,
    DISABLE_EEG_CMD,
    DISABLE_RAW_MODE_CMD,
    ENABLE_EEG_CMD,
    ENABLE_RAW_MODE_CMD,
    MW75_COMMAND_CHAR,
    MW75_STATUS_CHAR,
)
from mw75_streamer.device import ble_manager
from mw75_streamer.device.ble_manager import (
    ActivationState,
    BLEManager,
    GaiaResponse,
    is_mw75_advertisement,
    parse_gaia_response,
)

HEADSET = BLEDevice("AA:BB:CC:DD:EE:FF", "MW75 Neuro", details=None)


def _advertisement(local_name: str | None) -> AdvertisementData:
    return AdvertisementData(
        local_name=local_name,
        manufacturer_data={},
        service_data={},
        service_uuids=[],
        tx_power=None,
        rssi=-50,
        platform_data=(),
    )


def _response(frame: str) -> GaiaResponse:
    parsed = parse_gaia_response(bytes.fromhex(frame))
    assert parsed is not None
    return parsed


# --- parsing ---------------------------------------------------------------------------------


def test_parses_vendor_frame() -> None:
    response = _response("09 9a 03 14 f1 55")
    assert response.command_id == 0x0314
    assert response.command == 0x14
    assert response.payload == bytes([0xF1, 0x55])


def test_acknowledgment_flag_in_the_high_byte_keeps_the_command() -> None:
    assert _response("09 9a 07 60 f1 01").command == 0x60


@pytest.mark.parametrize("frame", ["", "09 9a 03", "01 02 03 60 f1"])
def test_rejects_short_or_foreign_frames(frame: str) -> None:
    assert parse_gaia_response(bytes.fromhex(frame)) is None


# --- activation acceptance -------------------------------------------------------------------


@pytest.mark.parametrize("frame", ["09 9a 03 60 f1 01", "09 9a 07 60 00", "09 9a 03 60"])
def test_any_enable_eeg_acknowledgment_counts(frame: str) -> None:
    state = ActivationState()
    state.update(_response(frame))
    assert state.eeg_acknowledged


@pytest.mark.parametrize("frame", ["09 9a 03 41 f1", "09 9a 03 41 01", "09 9a 07 41"])
def test_raw_mode_acknowledgment_with_any_status_counts(frame: str) -> None:
    state = ActivationState()
    state.update(_response(frame))
    assert state.raw_mode_acknowledged and not state.raw_mode_failed


def test_raw_mode_failure_status_is_reported() -> None:
    state = ActivationState()
    state.update(_response("09 9a 03 41 f0"))
    assert state.raw_mode_failed and not state.raw_mode_acknowledged


@pytest.mark.parametrize(
    ("frame", "level"),
    [
        ("09 9a 03 14 f1 55", 85),  # response to the battery command
        ("09 9a 03 f1 4d", 77),  # battery level notification
        ("09 9a 03 14 f1 c8", None),  # out of range
        ("09 9a 03 14 01", None),  # no level
    ],
)
def test_battery_level(frame: str, level: int | None) -> None:
    state = ActivationState()
    state.update(_response(frame))
    assert state.battery_level == level


def test_unknown_responses_change_nothing() -> None:
    state = ActivationState()
    description = state.update(_response("09 9a 03 e2 01"))
    assert state == ActivationState()
    assert "0x03e2" in description


@pytest.mark.parametrize(
    ("name", "local_name", "expected"),
    [
        ("MW75 Neuro", None, True),
        ("mw75 neuro", None, True),
        (None, "MW75 Neuro", True),
        ("Headphones", None, False),
        (None, None, False),
    ],
)
def test_scanner_filter(name: str | None, local_name: str | None, expected: bool) -> None:
    device = BLEDevice("AA:BB:CC:DD:EE:FF", name, details=None)
    assert is_mw75_advertisement(device, _advertisement(local_name)) is expected


# --- activation and cleanup sequences --------------------------------------------------------


class FakeClient:
    """BleakClient double that answers commands with scripted notifications."""

    instances: ClassVar[list["FakeClient"]] = []
    script: ClassVar[dict[bytes, list[str]]] = {}
    fail_connect = False

    def __init__(self, device: BLEDevice) -> None:
        self.device = device
        self.is_connected = False
        self.writes: list[bytes] = []
        self.disconnects = 0
        self._notify: Callable[[Any, bytearray], None] | None = None
        FakeClient.instances.append(self)

    async def connect(self) -> None:
        if FakeClient.fail_connect:
            raise OSError("connection failed")
        self.is_connected = True

    async def disconnect(self) -> None:
        self.disconnects += 1
        self.is_connected = False

    async def start_notify(self, char: str, callback: Callable[[Any, bytearray], None]) -> None:
        assert char == MW75_STATUS_CHAR
        self._notify = callback

    async def write_gatt_char(self, char: str, data: bytearray) -> None:
        assert char == MW75_COMMAND_CHAR
        self.writes.append(bytes(data))
        for frame in FakeClient.script.get(bytes(data), []):
            assert self._notify is not None
            self._notify(None, bytearray.fromhex(frame))


class FakeScanner:
    devices: ClassVar[list[BLEDevice]] = [HEADSET]
    local_names: ClassVar[dict[str, str]] = {}  # advertised names, by address

    @staticmethod
    async def find_device_by_filter(
        filterfunc: Callable[[BLEDevice, AdvertisementData], bool], timeout: float
    ) -> BLEDevice | None:
        for device in FakeScanner.devices:
            local_name = FakeScanner.local_names.get(device.address, device.name)
            if filterfunc(device, _advertisement(local_name)):
                return device
        return None


@pytest.fixture
def delays(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Use the fakes and record asyncio.sleep delays instead of waiting."""
    recorded: list[float] = []

    async def fake_sleep(delay: float) -> None:
        recorded.append(delay)

    FakeClient.instances = []
    FakeClient.script = {}
    FakeClient.fail_connect = False
    FakeScanner.devices = [HEADSET]
    FakeScanner.local_names = {}
    monkeypatch.setattr(ble_manager, "BleakClient", FakeClient)
    monkeypatch.setattr(ble_manager, "BleakScanner", FakeScanner)
    monkeypatch.setattr(ble_manager.asyncio, "sleep", fake_sleep)
    return recorded


def test_silent_headset_still_activates(delays: list[float]) -> None:
    manager = BLEManager()

    assert asyncio.run(manager.discover_and_activate()) == "MW75 Neuro"

    (client,) = FakeClient.instances
    assert client.writes == [ENABLE_EEG_CMD, ENABLE_RAW_MODE_CMD, BATTERY_CMD]
    assert delays == [BLE_ACTIVATION_DELAY, BLE_COMMAND_DELAY, BLE_COMMAND_DELAY]
    assert client.is_connected and manager.client is client
    assert manager.device_address == HEADSET.address
    assert manager.battery_level is None


def test_acknowledged_activation_records_battery(delays: list[float]) -> None:
    FakeClient.script = {
        bytes(ENABLE_EEG_CMD): ["09 9a 07 60 f1 01"],
        bytes(ENABLE_RAW_MODE_CMD): ["09 9a 07 41 01"],
        bytes(BATTERY_CMD): ["09 9a 03 14 f1 55"],
    }
    manager = BLEManager()

    assert asyncio.run(manager.discover_and_activate()) == "MW75 Neuro"
    assert manager.battery_level == 85


def test_raw_mode_failure_aborts_activation(delays: list[float]) -> None:
    FakeClient.script = {bytes(ENABLE_RAW_MODE_CMD): ["09 9a 03 41 f0"]}
    manager = BLEManager()

    assert asyncio.run(manager.discover_and_activate()) is None

    (client,) = FakeClient.instances
    assert client.disconnects == 1 and manager.client is None


def test_name_from_the_advertisement_is_kept(delays: list[float]) -> None:
    unnamed = BLEDevice("AA:BB:CC:DD:EE:01", None, details=None)
    FakeScanner.devices = [unnamed]
    FakeScanner.local_names = {unnamed.address: "MW75 Neuro"}

    assert asyncio.run(BLEManager().discover_and_activate()) == "MW75 Neuro"


def test_headset_not_found(delays: list[float]) -> None:
    FakeScanner.devices = [BLEDevice("11:22:33:44:55:66", "Speaker", details=None)]

    assert asyncio.run(BLEManager().discover_and_activate()) is None
    assert FakeClient.instances == []


def test_connection_error_fails_activation(delays: list[float]) -> None:
    FakeClient.fail_connect = True
    manager = BLEManager()

    assert asyncio.run(manager.discover_and_activate()) is None
    assert manager.client is None


def test_cleanup_reconnects_to_the_same_headset_and_disables(delays: list[float]) -> None:
    other = BLEDevice("11:22:33:44:55:66", "MW75 Neuro", details=None)
    manager = BLEManager()

    async def session() -> None:
        assert await manager.discover_and_activate() == "MW75 Neuro"
        await manager.disconnect_after_activation()
        FakeScanner.devices = [other, HEADSET]  # another MW75 is now advertising first
        delays.clear()
        await manager.cleanup()

    asyncio.run(session())

    activation, cleanup = FakeClient.instances
    assert not activation.is_connected
    assert cleanup.device is HEADSET
    assert cleanup.writes == [DISABLE_RAW_MODE_CMD, DISABLE_EEG_CMD]
    assert delays == [BLE_ACTIVATION_DELAY, BLE_COMMAND_DELAY]
    assert not cleanup.is_connected
    assert (manager.client, manager.device_name, manager.device_address) == (None, None, None)


def test_cleanup_finds_the_headset_by_name_if_its_address_changed(delays: list[float]) -> None:
    rotated = BLEDevice("77:88:99:AA:BB:CC", "MW75 Neuro", details=None)
    manager = BLEManager()

    async def session() -> None:
        await manager.discover_and_activate()
        await manager.disconnect_after_activation()
        FakeScanner.devices = [rotated]
        await manager.cleanup()

    asyncio.run(session())

    cleanup = FakeClient.instances[-1]
    assert cleanup.device is rotated
    assert cleanup.writes == [DISABLE_RAW_MODE_CMD, DISABLE_EEG_CMD]


def test_cleanup_tolerates_a_missing_headset(delays: list[float]) -> None:
    manager = BLEManager()

    async def session() -> None:
        await manager.discover_and_activate()
        await manager.disconnect_after_activation()
        FakeScanner.devices = []
        await manager.cleanup()

    asyncio.run(session())

    assert len(FakeClient.instances) == 1
    assert manager.device_name is None
