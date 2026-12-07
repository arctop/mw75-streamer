# MW75 Neuro Streamer

[![CI](https://github.com/arctop/mw75-streamer/actions/workflows/ci.yml/badge.svg)](https://github.com/arctop/mw75-streamer/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/mw75-streamer.svg)](https://pypi.org/project/mw75-streamer/)
[![Python 3.11+](https://img.shields.io/pypi/pyversions/mw75-streamer.svg)](https://pypi.org/project/mw75-streamer/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/arctop/mw75-streamer/blob/main/LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

Stream 12-channel, 500 Hz EEG from Master & Dynamic MW75 Neuro headphones to CSV files, WebSocket clients, Lab Streaming Layer, a live browser dashboard, or your own Python code.

📖 **[Documentation and API reference](https://arctop.github.io/mw75-streamer/api/)**

## Features

- **12 EEG channels at 500 Hz** in microvolts, with checksum validation, dropped-packet counting and lead-off detection
- **Outputs**: CSV, WebSocket JSON, Lab Streaming Layer (LSL), stdout and Python callbacks, alone or combined
- **Browser dashboard**: live traces, per-channel status, packet rate, battery and logs; self-contained and works offline
- **Remote-control server**: a WebSocket API that lets other apps connect, stream and disconnect the headset
- **Mock device**: synthetic data on any OS, for development and CI without hardware
- **Platforms**: macOS and Windows 11 with the headset; Linux in mock mode

## Quick start

Try it without a headset ([uv](https://docs.astral.sh/uv/getting-started/installation/) runs it without installing anything):

```bash
uvx mw75-streamer --mock --browser
```

With MW75 Neuro headphones paired in your Bluetooth settings, put them on and run:

```bash
uvx mw75-streamer --browser
```

## Installation

```bash
pip install mw75-streamer                 # library and command-line tools
uv tool install mw75-streamer             # or: just the command-line tools
pip install "mw75-streamer[lsl]"          # add Lab Streaming Layer output
```

Requires Python 3.11 or newer. Streaming from the headset works on macOS and Windows 11; `--mock` works everywhere. The LSL extra installs `pylsl`, which bundles the LSL library, so no separate install is needed.

## Usage

```bash
mw75-streamer --browser                    # live dashboard at http://localhost:8090/
mw75-streamer --csv eeg.csv                # write a CSV file
mw75-streamer --ws ws://localhost:8080     # send JSON packets to a WebSocket server
mw75-streamer --lsl MW75_EEG               # publish a Lab Streaming Layer stream
mw75-streamer --csv eeg.csv --ws ws://localhost:8080 --browser   # combine outputs
mw75-streamer                              # print CSV rows to stdout
```

Add `--mock` to any command to use synthetic data. Run `mw75-streamer --help` for every option; `python -m mw75_streamer` works the same way. The command exits with status 0 after Ctrl+C, 1 when streaming fails and 2 for invalid arguments.

### Browser dashboard

`--browser` serves the dashboard at `http://localhost:8090/` (change it with `--panel-host` and `--panel-port`) and opens it in your default browser. The page connects back over a WebSocket on the same port, needs no internet access, and shows:

- live, smoothly scrolling EEG traces for the 12 channels, filtered for viewing (0.5-45 Hz band-pass and a 50/60 Hz mains filter by default; CSV, LSL and WebSocket outputs are never filtered)
- the latest value and RMS of every channel plus REF and DRL, including electrodes without skin contact (lead-off)
- packet rate, dropped packets, checksum errors and packet loss; short gaps in the traces are bridged and drawn faded, longer ones shaded
- headset state, battery level and the streamer's log

The remote-control server and the advanced test server (below) serve the same dashboard.

![The browser dashboard: packet statistics, the 12 channels with REF and DRL, and the spectrum view with relative band power](https://raw.githubusercontent.com/arctop/mw75-streamer/main/docs/assets/dashboard.png)

## Use it from Python

```python
import asyncio

from mw75_streamer import EEGPacket, MW75Streamer


def on_eeg(packet: EEGPacket) -> None:
    # 12 channels in µV; this runs 500 times per second, so keep it fast
    print(f"#{packet.counter:3d}  Ch1 {packet.channels[0]:8.1f} µV")


async def main() -> None:
    streamer = MW75Streamer(eeg_callback=on_eeg, use_mock=True)  # use_mock=False for the headset
    await streamer.start_streaming()  # runs until Ctrl+C or the stream ends


try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
```

Callbacks run on the thread that receives device data. Hand heavy work (filtering, inference, I/O) to another thread; the [examples](https://github.com/arctop/mw75-streamer/tree/main/examples) show how.

## Remote-control WebSocket server

For applications that need to start and stop streaming themselves:

```bash
mw75-server               # ws://localhost:8080 (dashboard at http://localhost:8080/)
mw75-server --mock        # same, with the mock device
```

- Several clients can connect at once; the client that sends `connect` controls the headset
- Every client receives EEG packets, status changes and 30-second heartbeats with the battery level
- Optional auto-reconnect with exponential backoff, and an error when the data stream stalls
- JSON commands: `connect`, `disconnect`, `status`, `ping` and `broadcast`
- Browser pages from other websites are refused, so they cannot read your EEG or control the headset; allow a web app hosted elsewhere with `--allow-origin https://app.example.com`

See the [server protocol](https://arctop.github.io/mw75-streamer/api/server.html) and [`examples/websocket_server_client.py`](https://github.com/arctop/mw75-streamer/blob/main/examples/websocket_server_client.py).

## Testing a WebSocket consumer

`mw75-test-server` is a WebSocket sink that checks what the streamer sends:

```bash
mw75-test-server --advanced                       # terminal 1: stats, dashboard at http://localhost:8080/
mw75-streamer --mock --ws ws://localhost:8080     # terminal 2
```

## Data formats

**CSV** (one row per packet):

```text
Timestamp,EventId,Counter,Ref,DRL,Ch1RawEEG,Ch2RawEEG,...,Ch12RawEEG,FeatureStatus
```

`Timestamp` is the host receive time in Unix seconds. All channel values are in microvolts; the `RawEEG` column names are kept for compatibility. `--extra FILE` saves non-EEG device events to a separate CSV file.

**WebSocket JSON** (`--ws`, one message per packet):

```json
{"timestamp": 1765000000.123, "event_id": 239, "counter": 42, "ref": 1.5, "drl": -2.5,
 "channels": {"ch1": 12.3, "ch2": -4.5, "...": "...", "ch12": 7.8}, "feature_status": 0, "type": "eeg_data"}
```

**LSL**: a stream of type `EEG` with 14 float32 channels (REF, DRL, Ch1 to Ch12, in µV) at a nominal 500 Hz. Sample timestamps use the LSL clock, so they line up with other LSL streams.

**Lead-off**: a channel whose electrode has no skin contact reads about 200001.17 µV (`200001` in CSV). `mw75_streamer.data.is_lead_off(value)` and `EEGPacket.disconnected_channels` detect it.

## How it works

1. **Activation over Bluetooth LE.** The streamer finds the headset (any device whose name contains "MW75"), sends enable-EEG, enable-raw-mode and battery commands (100 ms, 500 ms and 500 ms apart), then disconnects BLE, which macOS 26 (Tahoe) requires before the data channel can open.
2. **Data over Bluetooth Classic.** It opens RFCOMM channel 25 on the paired headset and receives 63-byte packets: a sync byte, a counter, REF and DRL, 12 channel samples and a checksum.
3. **Processing.** Packets are framed, checked, converted to microvolts and sent to every output you enabled.
4. **Shutdown.** On exit it reconnects over BLE and sends the matching disable commands.

The headset does not always acknowledge the activation commands, so the streamer treats arriving data as the confirmation. If no data arrives within 8 seconds of connecting, or the data stops for 8 seconds, it stops with an error that suggests what to check. The [protocol guide](https://arctop.github.io/mw75-streamer/api/protocol.html) has the details.

## Platform notes

**macOS.** Pair the headphones in System Settings > Bluetooth, and allow Bluetooth access for your terminal app when macOS asks. BLE uses CoreBluetooth (through [bleak](https://github.com/hbldh/bleak)) and the data channel uses IOBluetooth (through PyObjC). The streaming thread runs at the user-interactive quality-of-service class, so `sudo` is not needed. Running with `sudo` only lowers the process niceness to -10.

**Windows 11.** Pair the headphones in Settings > Bluetooth & devices. Wear the headset before you start: on the firmware tested, the headset only starts streaming when it is on your head. The streamer raises its own process and thread priority.

**Linux.** Mock mode only for now. RFCOMM support is a welcome contribution; see [CONTRIBUTING.md](https://github.com/arctop/mw75-streamer/blob/main/CONTRIBUTING.md).

## Troubleshooting

- **"MW75 not found"**: make sure the headset is on and nearby, and that no other app (such as a phone app) is connected to it over BLE.
- **"No data received ... after connecting"**: put the headset on and make sure it is powered on, then try again.
- **A channel reads about 200001 µV**: that electrode has no skin contact; adjust the fit.
- **Dropped packets**: move closer to the computer and away from Wi-Fi routers and other 2.4 GHz devices.
- **Port already in use**: pick another port with `--panel-port` (dashboard) or `--port` (servers).

More in the [troubleshooting guide](https://arctop.github.io/mw75-streamer/api/troubleshooting.html).

## Development

```bash
git clone https://github.com/arctop/mw75-streamer.git
cd mw75-streamer
uv sync          # creates .venv with the package and the dev tools
make check       # lint, type checks and tests
```

See [CONTRIBUTING.md](https://github.com/arctop/mw75-streamer/blob/main/CONTRIBUTING.md) for the full workflow and [CHANGELOG.md](https://github.com/arctop/mw75-streamer/blob/main/CHANGELOG.md) for release notes.

## License

MIT License. See [LICENSE](https://github.com/arctop/mw75-streamer/blob/main/LICENSE).

## About

**MW75 EEG Streamer** was developed by [Arctop](https://arctop.com), a neurotechnology company focused on making brain-computer interfaces accessible and practical.

## Acknowledgments

### AI Assistance
- **[Claude Code (by Anthropic)](https://claude.ai/code)** - AI coding assistant used for development support and code optimization.

### Open Source Dependencies
This project builds upon excellent open source libraries:

- **[bleak](https://github.com/hbldh/bleak)** - Cross-platform Bluetooth Low Energy library for Python
- **[PyObjC](https://github.com/ronaldoussoren/pyobjc)** - Python bridge to Objective-C for macOS integration
- **[websocket-client](https://github.com/websocket-client/websocket-client)** - WebSocket client library for real-time streaming
- **[websockets](https://github.com/python-websockets/websockets)** - WebSocket server library for the dashboard, control server and test tools
- **[pylsl](https://github.com/labstreaminglayer/pylsl)** - Python bindings for Lab Streaming Layer
- **[Ruff](https://github.com/astral-sh/ruff)** - Python linter and formatter
- **[mypy](https://github.com/python/mypy)** - Static type checker for Python
- **[uv](https://github.com/astral-sh/uv)** - Python package and project manager

### Hardware & Community
- **Master & Dynamic** for creating the MW75 Neuro headphones and making EEG accessible
- The **Python community** for excellent Bluetooth libraries and frameworks
