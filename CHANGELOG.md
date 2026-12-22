# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [1.2.1] - 2026-12-22

The streamer, servers and dashboard are unchanged from 1.2.0.

### Security

- Documentation toolchain: docutils is updated to 0.23.2, which fixes CVE-2026-144963 (TeX injection in the LaTeX writer) and CVE-2026-144966 (cross-site scripting through image alt text). docutils is used only to build the documentation and was never installed with `mw75-streamer`, so users of the package were not affected.

### Changed

- Building the documentation needs Python 3.13 or newer. The package still supports Python 3.11 and newer.

## [1.2.0] - 2026-12-07

### Changed

- Dashboard signal view: the traces scroll smoothly at the sample rate, a little behind the newest data, instead of jumping each time a burst of packets arrives. Each channel is drawn in its own color, alternate lanes are shaded, and values beyond the lane are held at its edge, faded and marked; a lane that is entirely off scale says so and gives its mean.
- Dashboard display filters replace the Remove DC checkbox: a 0.5-45 Hz band-pass by default (also 1-30 Hz, a 0.5 Hz high-pass, DC removed, or raw), and a mains filter for 50 and 60 Hz hum and its harmonics that follows the hum's frequency as the headset's sample clock sees it and stays in phase across dropped packets. Changing a filter refilters the 20 s the page holds. The filters change only what the page shows; CSV, LSL and WebSocket outputs are not filtered.
- Dashboard packet loss: gaps up to 50 ms are bridged and drawn faded, longer gaps are shaded, and the signal view shows the share of packets lost over its window.

## [1.1.0] - 2026-12-07

### Added

- Windows 11 support for streaming from the headset, using Python's built-in Bluetooth sockets.
- Mock device (`--mock`) for `mw75-streamer` and `mw75-server`: synthetic 500 Hz data on any OS, no hardware needed.
- New browser dashboard, served over HTTP by `mw75-streamer --browser` (http://localhost:8090/), `mw75-server` (http://localhost:8080/, with Connect and Disconnect buttons) and `mw75-test-server --advanced`. It is a single self-contained page that works offline.
- `mw75-server` console script for the remote-control server, and `--version` on `mw75-streamer`, `mw75-server` and `mw75-test-server`.
- `--csv`, `--extra`, `--ws` and `--lsl` options (the documented spellings); the single-dash forms still work.
- Control server: the headset's MAC address in status and heartbeat messages; a data-stream monitor that reports `DATA_STREAM_TIMEOUT` and triggers auto-reconnect when data stops.
- Lead-off helpers: `config.SENTINEL_UV`, `data.is_lead_off()` and `EEGPacket.disconnected_channels`, plus `EEGPacket.to_dict()`.
- Type information for the package (`py.typed`).

### Changed

- Python 3.11 or newer is required (3.10 reached end of life in October 2026). Tested on 3.11 to 3.15.
- `websockets` and `websocket-client` are now regular dependencies, so `--browser`, `--ws` and the servers work after a plain `pip install mw75-streamer`. The `websocket`, `testing` and `server` extras still work but add nothing; `lsl` and `all` add `pylsl`.
- BLE activation no longer requires acknowledgments. The headset may not acknowledge the activation commands and streams anyway; only an explicit failure status from the headset aborts activation, and arriving data confirms it.
- The streamer stops with an error, and exits with status 1, when the data channel closes or no data arrives for 8 seconds. The message suggests wearing the headset if no data ever arrived. macOS now detects both cases (Windows already did), and `mw75-server` reports them to clients as `DATA_STREAM_TIMEOUT` or `DEVICE_ERROR`.
- BLE discovery returns as soon as the headset is found instead of always scanning for 4 seconds; shutdown reconnects to the same headset by address, falling back to its name if the address changed.
- macOS: the streaming thread uses the user-interactive QoS class. Process niceness is only changed when running as root.
- The servers use the current `websockets` asyncio API (no deprecation warnings).
- `--lsl` without `pylsl` installed now exits with an error instead of streaming without LSL.
- The mock device keeps an exact 500 Hz average rate.
- Packaging uses hatchling with a single version source in `pyproject.toml`; development uses uv dependency groups, Ruff and mypy.

### Security

- The dashboard, control and test servers now check the `Origin` header of WebSocket connections. Browsers let any website open a WebSocket to `localhost`, so before this change any page you visited could read the EEG stream or, with `mw75-server`, connect and disconnect the headset. Clients that send no `Origin` (most non-browser clients), pages served by this computer and the server's own dashboard are accepted. Web apps hosted elsewhere need `mw75-server --allow-origin https://app.example.com` (repeatable); `--allow-origin '*'` restores the old behavior. Clients that send an `Origin` built from a DNS name, such as `websocket-client` (used by `mw75-streamer --ws`), also need `--allow-origin` for that name; `mw75-test-server --advanced` has the same option.

### Fixed

- `--ws URL`, as shown in the documentation, was rejected as an unrecognized argument.
- Invalid arguments and an unsupported platform exited with status 0.
- `from mw75_streamer import MW75Streamer` raised `ImportError`.
- LSL samples were stamped with Unix time instead of the LSL clock, so they did not line up with other LSL streams; the LSL metadata reported version 1.0.2.
- Lead-off detection in the test server and browser views compared against the raw sentinel, which never appears in scaled data.
- `mw75-test-server --advanced` kept running after Ctrl+C until Enter was pressed.
- The browser panel dropped every message published from a worker thread (so it showed nothing in mock mode), needed internet access for its charting library, and broke with a non-default `--panel-port`.
- The `disconnect` command did not stop the mock device in `mw75-server`.
- `mw75-server --verbose` did not show debug logs.
- The macOS priority boost reported success for a call that could never succeed.
- The WebSocket output now waits for the connection instead of a fixed delay.
- An unwritable `--csv` path now stops the streamer at startup instead of streaming without saving.
- The control server was missing from the package configuration and only shipped by accident.

### Removed

- The old browser pages `panel/panel.html` and `testing/eeg_test_client.html`, replaced by the dashboard, and the headset image they used (`assets/mw75.webp`).
- `requirements.txt`, `.flake8` and `pyrightconfig.json`; configuration lives in `pyproject.toml`.

## [1.0.8] - 2025-11-15

Last release before this changelog. See the
[GitHub releases](https://github.com/arctop/mw75-streamer/releases) for earlier versions.

[1.2.1]: https://github.com/arctop/mw75-streamer/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/arctop/mw75-streamer/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/arctop/mw75-streamer/compare/v1.0.8...v1.1.0
[1.0.8]: https://github.com/arctop/mw75-streamer/releases/tag/v1.0.8
