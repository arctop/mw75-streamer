"""Mock RFCOMM manager: valid packets, stopping from any thread, reuse."""

import threading
import time

from mw75_streamer.config import PACKET_SIZE, SYNC_BYTE
from mw75_streamer.data.packet_processor import PacketProcessor
from mw75_streamer.device.mock_rfcomm_manager import MockRFCOMMManager, build_eeg_packet


def _start(manager: MockRFCOMMManager) -> threading.Thread:
    assert manager.connect()
    runner = threading.Thread(target=manager.run_until_stopped)
    runner.start()
    return runner


def test_packets_are_valid() -> None:
    processor = PacketProcessor()
    for counter in (0, 1, 255, 256):
        packet = build_eeg_packet(counter)
        assert len(packet) == PACKET_SIZE and packet[0] == SYNC_BYTE
        assert packet[3] == counter % 256
        assert processor.validate_checksum(packet)[0]


def test_close_from_another_thread_stops_the_stream() -> None:
    received: list[bytes] = []
    manager = MockRFCOMMManager("MW75-MOCK", received.append)
    runner = _start(manager)
    time.sleep(0.2)

    manager.close()
    runner.join(timeout=2)
    count = len(received)
    time.sleep(0.1)

    assert not runner.is_alive()
    assert count > 0
    assert len(received) == count  # nothing arrives after close()


def test_streams_again_after_reconnecting() -> None:
    received: list[bytes] = []
    manager = MockRFCOMMManager("MW75-MOCK", received.append)
    runner = _start(manager)
    time.sleep(0.05)
    manager.stop()
    runner.join(timeout=2)
    manager.close()
    first_session = len(received)

    runner = _start(manager)
    time.sleep(0.05)
    manager.close()
    runner.join(timeout=2)

    assert not runner.is_alive()
    assert len(received) > first_session
