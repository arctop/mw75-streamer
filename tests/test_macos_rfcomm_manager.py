"""macOS RFCOMM manager logic that runs without hardware (IOBluetooth calls are faked)."""

import sys
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="IOBluetooth is macOS-only")

if sys.platform == "darwin":
    from mw75_streamer.device.rfcomm_manager import RFCOMMDelegate, RFCOMMManager
    from mw75_streamer.device.stream_watchdog import StreamWatchdog


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeChannel:
    def __init__(self) -> None:
        self.close_calls = 0

    def closeChannel(self) -> int:
        self.close_calls += 1
        return 0


class FakeDevice:
    """IOBluetoothDevice double; ``open_complete`` simulates the delegate callback."""

    def __init__(self, status: int, open_complete: int | None) -> None:
        self.status = status
        self.open_complete = open_complete
        self.channel = FakeChannel()

    def openRFCOMMChannelAsync_withChannelID_delegate_(
        self, _out: None, channel_id: int, delegate: Any
    ) -> tuple[int, FakeChannel]:
        assert channel_id == 25
        if self.open_complete is not None:
            delegate.rfcommChannelOpenComplete_status_(self.channel, self.open_complete)
        return self.status, self.channel


def _manager(received: list[bytes] | None = None) -> tuple["RFCOMMManager", FakeClock]:
    clock = FakeClock()
    sink = received if received is not None else []
    manager = RFCOMMManager("MW75 Neuro", sink.append)
    manager._watchdog = StreamWatchdog(timeout=8.0, clock=clock)
    return manager, clock


def test_open_success_starts_the_watchdog() -> None:
    manager, _ = _manager()
    device = FakeDevice(status=0, open_complete=0)

    assert manager._establish_connection(device)
    assert manager.connected
    assert manager.check_stream()


def test_open_request_failure_fails_fast() -> None:
    manager, _ = _manager()

    assert not manager._establish_connection(FakeDevice(status=0xE00002BC, open_complete=None))


def test_open_completion_failure_fails_fast() -> None:
    manager, _ = _manager()

    assert not manager._establish_connection(FakeDevice(status=0, open_complete=0xE00002C0))
    assert not manager.connected


def test_data_feeds_the_callback_and_the_watchdog() -> None:
    received: list[bytes] = []
    manager, clock = _manager(received)
    manager._watchdog.start()

    clock.now = 7.0
    manager._on_data(b"\xaa\x01")
    clock.now = 14.0

    assert received == [b"\xaa\x01"]
    assert manager.check_stream()


def test_channel_closed_by_the_device_ends_the_stream() -> None:
    manager, _ = _manager()
    manager.delegate = RFCOMMDelegate.alloc().initWithCallback_(manager._on_data)
    manager.delegate.rfcommChannelClosed_(None)

    assert not manager.check_stream()
    assert manager.stream_error == "RFCOMM channel closed by device"
    assert not manager.stream_stalled


def test_stall_ends_the_stream_with_a_hint() -> None:
    manager, clock = _manager()
    manager._watchdog.start()

    clock.now = 9.0

    assert not manager.check_stream()
    assert manager.stream_stalled
    assert manager.stream_error is not None and "worn" in manager.stream_error


def test_requested_stop_is_not_an_error() -> None:
    manager, clock = _manager()
    manager._watchdog.start()
    manager.stop()

    clock.now = 9.0

    assert not manager.check_stream()
    assert manager.stream_error is None


def test_close_closes_the_channel_once_and_skips_a_device_closed_channel() -> None:
    manager, _ = _manager()
    device = FakeDevice(status=0, open_complete=0)
    assert manager._establish_connection(device)

    manager.close()
    manager.close()
    assert device.channel.close_calls == 1

    manager, _ = _manager()
    assert manager._establish_connection(device)
    assert manager.delegate is not None
    manager.delegate.rfcommChannelClosed_(device.channel)
    manager.close()
    assert device.channel.close_calls == 1


def test_priority_boost_is_best_effort() -> None:
    manager, _ = _manager()
    manager._set_high_priority()
