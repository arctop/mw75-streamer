"""Output formats: the CSV contract, stdout, WebSocket JSON and LSL timestamps."""

import json
import time
from pathlib import Path
from typing import Any

import pytest

from mw75_streamer.config import EEG_CSV_HEADER, EXTRA_CSV_HEADER
from mw75_streamer.data import streamers
from mw75_streamer.data.packet_processor import EEGPacket
from mw75_streamer.data.streamers import (
    CSVWriter,
    LSLStreamer,
    StdoutStreamer,
    WebSocketStreamer,
    format_eeg_csv_row,
)


def _packet(counter: int = 3) -> EEGPacket:
    return EEGPacket(
        timestamp=1765000000.1234,
        event_id=239,
        counter=counter,
        ref=1.5,
        drl=0.0,
        channels=[float(index) for index in range(1, 13)],
        feature_status=0,
        checksum_valid=True,
    )


def test_csv_headers_are_a_stable_public_contract() -> None:
    channels = ",".join(f"Ch{index}RawEEG" for index in range(1, 13))
    expected_eeg = f"Timestamp,EventId,Counter,Ref,DRL,{channels},FeatureStatus"
    expected_extra = "Timestamp,EventId,Counter,DataLength,RawPayloadHex,FeatureStatus"

    assert expected_eeg == EEG_CSV_HEADER
    assert expected_extra == EXTRA_CSV_HEADER


def test_csv_row_format() -> None:
    assert (
        format_eeg_csv_row(_packet()) == "1765000000.123,239,3,1.5,0,1,2,3,4,5,6,7,8,9,10,11,12,0"
    )
    assert len(format_eeg_csv_row(_packet()).split(",")) == len(EEG_CSV_HEADER.split(","))


def test_csv_writer_writes_header_rows_and_extra_events(tmp_path: Path) -> None:
    eeg_path, extra_path = tmp_path / "out" / "eeg.csv", tmp_path / "events.csv"
    writer = CSVWriter(str(eeg_path), str(extra_path))
    writer.write_eeg_packet(_packet(1))
    writer.write_eeg_packet(_packet(2))
    writer.write_other_event(bytes([0xAA, 0x10, 0x3C, 7]) + bytes(59))
    writer.close()

    eeg_lines = eeg_path.read_text().splitlines()
    assert eeg_lines[0] == EEG_CSV_HEADER
    assert [line.split(",")[2] for line in eeg_lines[1:]] == ["1", "2"]

    extra_lines = extra_path.read_text().splitlines()
    assert extra_lines[0] == EXTRA_CSV_HEADER
    assert extra_lines[1].split(",")[1:4] == ["16", "7", "60"]


def test_csv_writer_raises_when_the_file_cannot_be_created(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("")

    with pytest.raises(OSError):
        CSVWriter(str(blocker / "eeg.csv"))


def test_stdout_streamer_prints_header_and_rows(capsys: pytest.CaptureFixture[str]) -> None:
    StdoutStreamer(print_header=True).write_eeg_packet(_packet())

    lines = capsys.readouterr().out.splitlines()
    assert lines == [EEG_CSV_HEADER, format_eeg_csv_row(_packet())]


def test_websocket_streamer_sends_the_documented_json() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.sent: list[str] = []

        def send(self, message: str) -> None:
            self.sent.append(message)

    streamer = WebSocketStreamer(url=None)
    fake = FakeClient()
    streamer.client, streamer.connected = fake, True

    assert streamer.send_eeg_data(_packet(5))
    payload = json.loads(fake.sent[0])
    assert payload["type"] == "eeg_data"
    assert payload["counter"] == 5
    assert payload["channels"]["ch12"] == 12.0


def test_websocket_streamer_gives_up_quickly_when_refused() -> None:
    started = time.monotonic()
    streamer = WebSocketStreamer("ws://127.0.0.1:9")  # discard port: refused immediately
    elapsed = time.monotonic() - started
    streamer.close()

    assert not streamer.connected
    assert elapsed < streamers.WEBSOCKET_CONNECT_TIMEOUT + 1.0


class _FakeOutlet:
    def __init__(self, info: Any) -> None:
        self.samples: list[tuple[list[float], float]] = []

    def push_sample(self, sample: list[float], timestamp: float) -> None:
        self.samples.append((sample, timestamp))


class _FakeDesc:
    def append_child(self, name: str) -> "_FakeDesc":
        return self

    def append_child_value(self, name: str, value: str) -> "_FakeDesc":
        return self


class _FakeStreamInfo:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs

    def desc(self) -> _FakeDesc:
        return _FakeDesc()


class _FakePylsl:
    cf_float32 = "float32"
    StreamInfo = _FakeStreamInfo
    StreamOutlet = _FakeOutlet

    def __init__(self, clock_offset: float) -> None:
        self.clock_offset = clock_offset

    def local_clock(self) -> float:
        return time.time() + self.clock_offset


def test_lsl_timestamps_use_the_lsl_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakePylsl(clock_offset=-1_700_000_000.0)  # LSL clocks count from boot, not 1970
    monkeypatch.setattr(streamers, "pylsl", fake)
    monkeypatch.setattr(streamers, "LSL_AVAILABLE", True)

    streamer = LSLStreamer("TEST")
    received = time.time() - 0.25  # a packet received 250 ms ago
    packet = _packet()
    packet.timestamp = received
    assert streamer.send_eeg_data(packet)

    sample, lsl_timestamp = streamer.outlet.samples[0]  # type: ignore[union-attr]
    assert sample[:2] == [1.5, 0.0] and len(sample) == 14
    assert lsl_timestamp == pytest.approx(received + fake.clock_offset, abs=0.05)
    assert abs(fake.local_clock() - lsl_timestamp - 0.25) < 0.05


def test_lsl_streamer_explains_how_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(streamers, "LSL_AVAILABLE", False)

    with pytest.raises(ImportError, match=r"mw75-streamer\[lsl\]"):
        LSLStreamer("TEST")


def test_missing_lsl_leaves_no_outputs_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from mw75_streamer import MW75Streamer

    monkeypatch.setattr(streamers, "LSL_AVAILABLE", False)
    csv_path = tmp_path / "eeg.csv"

    with pytest.raises(ImportError):
        MW75Streamer(csv_file=str(csv_path), lsl_stream_name="TEST", use_mock=True)

    assert not csv_path.exists()
