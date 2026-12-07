"""The no-data watchdog shared by the RFCOMM managers."""

from mw75_streamer.device.stream_watchdog import StreamWatchdog


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_quiet_channel_within_the_timeout_is_healthy() -> None:
    clock = FakeClock()
    watchdog = StreamWatchdog(timeout=8.0, clock=clock)
    watchdog.start()

    clock.now += 8.0
    assert watchdog.check() is None


def test_no_data_after_connecting_suggests_wearing_the_headset() -> None:
    clock = FakeClock()
    watchdog = StreamWatchdog(timeout=8.0, clock=clock)
    watchdog.start()

    clock.now += 8.5
    message = watchdog.check()

    assert message is not None
    assert message.startswith("No data received for 8.5s after connecting")
    assert "worn" in message


def test_data_that_stops_reports_a_lost_headset() -> None:
    clock = FakeClock()
    watchdog = StreamWatchdog(timeout=8.0, clock=clock)
    watchdog.start()

    clock.now += 5.0
    watchdog.data_received()
    clock.now += 7.0
    assert watchdog.check() is None

    clock.now += 2.0
    message = watchdog.check()
    assert message is not None
    assert "powered off or moved out of range" in message


def test_start_resets_a_previous_session() -> None:
    clock = FakeClock()
    watchdog = StreamWatchdog(timeout=8.0, clock=clock)
    watchdog.data_received()
    clock.now += 60.0

    watchdog.start()

    assert not watchdog.received_data
    assert watchdog.check() is None
