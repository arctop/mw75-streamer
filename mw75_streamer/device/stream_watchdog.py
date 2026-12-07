"""
Stream health watchdog shared by the RFCOMM managers

Platform-neutral, so its behavior is tested on every OS.
"""

import time
from collections.abc import Callable

from ..config import DATA_PACKET_TIMEOUT


class StreamWatchdog:
    """
    Detect an RFCOMM stream that never started or stopped delivering data

    Once activated, the headset streams continuously, so a quiet channel means
    something went wrong. If no data ever arrived, the headset never started
    streaming (for example, it was not worn during activation). If data stopped,
    the headset was most likely powered off or moved out of range.
    """

    def __init__(
        self, timeout: float = DATA_PACKET_TIMEOUT, clock: Callable[[], float] | None = None
    ) -> None:
        """
        Initialize the watchdog

        Args:
            timeout: Seconds without data before the stream counts as stalled
            clock: Monotonic clock in seconds (default: ``time.monotonic``)
        """
        self.timeout = timeout
        self.received_data = False
        self._clock = clock
        self._last_data_time = self._now()

    def _now(self) -> float:
        return self._clock() if self._clock else time.monotonic()

    def start(self) -> None:
        """Start timing a new streaming session"""
        self.received_data = False
        self._last_data_time = self._now()

    def data_received(self) -> None:
        """Record that data arrived"""
        self.received_data = True
        self._last_data_time = self._now()

    def check(self) -> str | None:
        """
        Check whether the stream has stalled

        Returns:
            None while data keeps arriving, otherwise a message for the user
        """
        idle = self._now() - self._last_data_time
        if idle <= self.timeout:
            return None
        if self.received_data:
            return (
                f"No data received for {idle:.1f}s (threshold {self.timeout:g}s); "
                "the headset may have been powered off or moved out of range"
            )
        return (
            f"No data received for {idle:.1f}s after connecting (threshold {self.timeout:g}s). "
            "Make sure the headset is powered on and worn, then try again"
        )
