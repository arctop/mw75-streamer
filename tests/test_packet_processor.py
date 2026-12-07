"""Packet framing, validation and parsing, using packets from the mock device."""

import struct

import pytest

from mw75_streamer.config import (
    EEG_EVENT_ID,
    EEG_SCALING_FACTOR,
    PACKET_SIZE,
    SENTINEL_UV,
    SENTINEL_VALUE,
    SYNC_BYTE,
)
from mw75_streamer.data.packet_processor import EEGPacket, PacketProcessor, is_lead_off
from mw75_streamer.device.mock_rfcomm_manager import build_eeg_packet


def _with_checksum(packet: bytearray) -> bytes:
    checksum = sum(packet[:61]) & 0xFFFF
    packet[61] = checksum & 0xFF
    packet[62] = (checksum >> 8) & 0xFF
    return bytes(packet)


def _eeg_packet(counter: int, channels: list[float], ref: float = 1.5, drl: float = -2.5) -> bytes:
    packet = bytearray(PACKET_SIZE)
    packet[0] = SYNC_BYTE
    packet[1] = EEG_EVENT_ID
    packet[2] = 0x3C
    packet[3] = counter & 0xFF
    struct.pack_into("<f", packet, 4, ref)
    struct.pack_into("<f", packet, 8, drl)
    for index, raw in enumerate(channels):
        struct.pack_into("<f", packet, 12 + 4 * index, raw)
    packet[60] = 0x05
    return _with_checksum(packet)


def _other_event(event_id: int, counter: int) -> bytes:
    packet = bytearray(PACKET_SIZE)
    packet[0] = SYNC_BYTE
    packet[1] = event_id
    packet[2] = 0x3C
    packet[3] = counter
    return _with_checksum(packet)


class Collector:
    def __init__(self) -> None:
        self.eeg: list[EEGPacket] = []
        self.other: list[bytes] = []

    def feed(self, processor: PacketProcessor, data: bytes) -> None:
        processor.process_data_buffer(data, self.eeg.append, self.other.append)


def test_parses_mock_packets_in_one_chunk() -> None:
    processor, sink = PacketProcessor(), Collector()
    sink.feed(processor, b"".join(build_eeg_packet(counter) for counter in range(10)))

    assert [packet.counter for packet in sink.eeg] == list(range(10))
    assert all(len(packet.channels) == 12 for packet in sink.eeg)
    assert processor.get_final_stats().valid_packets == 10
    assert processor.buffer == bytearray()


@pytest.mark.parametrize("chunk_size", [1, 7, 62, 63, 64, 100, 1000])
def test_reassembles_packets_split_across_arbitrary_chunks(chunk_size: int) -> None:
    stream = b"".join(build_eeg_packet(counter) for counter in range(20))
    processor, sink = PacketProcessor(), Collector()

    for start in range(0, len(stream), chunk_size):
        sink.feed(processor, stream[start : start + chunk_size])

    assert [packet.counter for packet in sink.eeg] == list(range(20))
    assert processor.get_final_stats().invalid_packets == 0


def test_resynchronizes_after_leading_garbage() -> None:
    processor, sink = PacketProcessor(), Collector()
    sink.feed(processor, b"\x01\x02\xaa\x03" + build_eeg_packet(7) + build_eeg_packet(8))

    assert [packet.counter for packet in sink.eeg] == [7, 8]


def test_corrupted_packet_is_counted_and_skipped() -> None:
    corrupted = bytearray(build_eeg_packet(1))
    corrupted[20] ^= 0xFF  # payload damage breaks the checksum
    processor, sink = PacketProcessor(), Collector()

    sink.feed(processor, build_eeg_packet(0) + bytes(corrupted) + build_eeg_packet(2))

    assert [packet.counter for packet in sink.eeg] == [0, 2]
    stats = processor.get_final_stats()
    assert stats.invalid_packets >= 1
    assert stats.error_rate > 0


def test_scales_channels_to_microvolts_and_keeps_ref_drl() -> None:
    raw = [float(1000 * (index + 1)) for index in range(12)]
    processor, sink = PacketProcessor(), Collector()

    sink.feed(processor, _eeg_packet(42, raw, ref=12.5, drl=-3.25))

    (packet,) = sink.eeg
    assert packet.counter == 42
    assert packet.ref == pytest.approx(12.5)
    assert packet.drl == pytest.approx(-3.25)
    assert packet.feature_status == 0x05
    assert packet.channels == pytest.approx([value * EEG_SCALING_FACTOR for value in raw])


def test_routes_non_eeg_events_to_the_other_callback() -> None:
    processor, sink = PacketProcessor(), Collector()

    sink.feed(processor, _other_event(0x10, 3) + build_eeg_packet(4))

    assert len(sink.other) == 1 and sink.other[0][1] == 0x10
    assert [packet.counter for packet in sink.eeg] == [4]


def test_buffer_is_bounded_without_sync_bytes() -> None:
    processor, sink = PacketProcessor(), Collector()

    sink.feed(processor, bytes(PACKET_SIZE * 20))  # no sync byte anywhere

    assert len(processor.buffer) <= PACKET_SIZE * 10
    assert sink.eeg == []


def test_lead_off_sentinel_is_reported_after_scaling() -> None:
    raw = [100.0] * 12
    raw[2] = float(SENTINEL_VALUE)
    raw[11] = float(SENTINEL_VALUE)
    processor, sink = PacketProcessor(), Collector()

    sink.feed(processor, _eeg_packet(0, raw))

    (packet,) = sink.eeg
    assert packet.channels[2] == pytest.approx(SENTINEL_UV)
    assert packet.disconnected_channels == [2, 11]


@pytest.mark.parametrize(
    ("value", "expected"),
    [(SENTINEL_UV, True), (200001.0, True), (200001.168094, True), (199990.0, False), (0.0, False)],
)
def test_is_lead_off(value: float, expected: bool) -> None:
    assert is_lead_off(value) is expected


def test_to_dict_matches_the_websocket_json_contract() -> None:
    processor, sink = PacketProcessor(), Collector()
    sink.feed(processor, build_eeg_packet(9))

    payload = sink.eeg[0].to_dict()

    assert list(payload) == [
        "timestamp",
        "event_id",
        "counter",
        "ref",
        "drl",
        "channels",
        "feature_status",
    ]
    assert list(payload["channels"]) == [f"ch{index}" for index in range(1, 13)]
    assert payload["counter"] == 9 and payload["event_id"] == EEG_EVENT_ID
