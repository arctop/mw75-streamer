"""Command-line parsing, exit codes and a hardware-free end-to-end run."""

import asyncio
import itertools
from pathlib import Path

import pytest

from mw75_streamer import __version__, main
from mw75_streamer.config import EEG_CSV_HEADER
from mw75_streamer.main import MW75Streamer, parse_arguments


@pytest.mark.parametrize("flag", ["--ws", "-ws", "--websocket"])
def test_websocket_flag_aliases(flag: str) -> None:
    assert parse_arguments([flag, "ws://localhost:8080"]).websocket == "ws://localhost:8080"


@pytest.mark.parametrize(
    ("flags", "dest"),
    [
        (["--csv", "-csv", "--csv-file"], "csv_file"),
        (["--extra", "-extra", "--extra-file"], "extra_file"),
        (["--lsl", "-lsl", "--lsl-stream"], "lsl_stream"),
    ],
)
def test_output_flag_aliases(flags: list[str], dest: str) -> None:
    for flag in flags:
        assert getattr(parse_arguments([flag, "value"]), dest) == "value"


def test_defaults() -> None:
    args = parse_arguments([])
    assert (args.panel_host, args.panel_port, args.mock, args.browser) == (
        "localhost",
        8090,
        False,
        False,
    )


def test_invalid_arguments_exit_with_status_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        parse_arguments(["--definitely-not-a-flag"])
    assert excinfo.value.code == 2


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        parse_arguments(["--version"])
    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"mw75-streamer {__version__}"


def test_unsupported_platform_without_mock_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "_MW75Device", None)

    assert asyncio.run(main.main(parse_arguments([]))) == 1


def test_unwritable_csv_path_fails_fast(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("")
    args = parse_arguments(["--mock", "--csv", str(blocker / "eeg.csv")])

    assert asyncio.run(main.main(args)) == 1


def test_mock_device_streams_to_csv(tmp_path: Path) -> None:
    csv_path = tmp_path / "eeg.csv"

    async def run() -> bool:
        streamer = MW75Streamer(csv_file=str(csv_path), use_mock=True)
        task = asyncio.create_task(streamer.start_streaming())
        await asyncio.sleep(1.0)
        assert streamer.mock_rfcomm_manager is not None
        streamer.mock_rfcomm_manager.stop()
        return await asyncio.wait_for(task, timeout=5)

    assert asyncio.run(run()) is True

    lines = csv_path.read_text().splitlines()
    assert lines[0] == EEG_CSV_HEADER
    # ~500 rows per second on a quiet machine; leave room for slow CI timers
    assert len(lines) > 50
    counters = [int(line.split(",")[2]) for line in lines[1:]]
    assert all((after - before) % 256 == 1 for before, after in itertools.pairwise(counters))
