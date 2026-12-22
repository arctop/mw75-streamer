# Contributing to MW75 EEG Streamer

Thank you for your interest in contributing to MW75 EEG Streamer! We welcome contributions that help make EEG data streaming more accessible across platforms.

## Priority Contributions

### Linux Support
**Status**: High Priority
**Difficulty**: Moderate

Linux runs in mock mode today. BLE activation already works on Linux through bleak; what is missing is the Bluetooth Classic (RFCOMM) data channel.

**What's needed**:
- A Linux RFCOMM manager with the same interface as `mw75_streamer/device/windows_rfcomm_manager.py` (`connect`, `run_until_stopped`, `stop`, `close`, `check_stream`, `stream_error`)
- CPython on Linux supports `socket.AF_BLUETOOTH` with `BTPROTO_RFCOMM`, so the Windows manager's socket loop is a good starting point; finding the paired headset's address needs BlueZ (for example over D-Bus)
- Wiring it into the platform-conditional imports in `mw75_streamer/__init__.py`, `mw75_streamer/device/__init__.py` and `mw75_streamer/device/mw75_device.py`
- Testing with common distributions and BlueZ versions, and updating the documentation

**Getting started**:
- Read the [protocol documentation](https://arctop.github.io/mw75-streamer/api/protocol.html)
- Run the test suite with `--mock` to see the data path end to end
- Compare the macOS (`rfcomm_manager.py`) and Windows (`windows_rfcomm_manager.py`) managers

### Bluetooth Transport Reliability
**Status**: High Priority
**Difficulty**: High

Help the data path keep up with the full 500 Hz stream under real-world conditions.

**What's needed**:
- Measure packet loss and timing on real hardware (the dashboard shows rate and dropped packets)
- Investigate Bluetooth stack settings and interference effects
- Profile and optimize the path from the RFCOMM callback to the outputs

### Other Contribution Opportunities

- **Windows hardening**: validate the Windows RFCOMM transport across Bluetooth adapters and drivers
- **Hardware validation**: test with different MW75 firmware versions and report what you find
- **Examples**: integrations with analysis tools and frameworks

## Development Setup

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11 or newer.

```bash
git clone https://github.com/arctop/mw75-streamer.git
cd mw75-streamer
uv sync                 # .venv with the package (editable) and the dev tools
make install-hooks      # optional: run lint and type checks before each commit
```

Common tasks:

```bash
make check              # everything CI checks: format, lint, type checks (macOS and Windows targets), tests
make format             # apply Ruff formatting and safe lint fixes
make test               # run the tests
make coverage           # tests with a coverage report
make docs               # build the Sphinx docs into docs/api/ (needs Python 3.13+; uv recreates an older .venv)
make build              # build the sdist and wheel into dist/
uv run mw75-streamer --mock --browser   # try your changes without hardware
```

The tests need no hardware and run on Linux, macOS and Windows. Platform-specific tests skip themselves where they do not apply.

## Contribution Process

1. **Fork** the repository
2. **Create** a feature branch (`git checkout -b feature/linux-support`)
3. **Test** your changes (`make check`), and with a headset if you touched the device code
4. **Update** `CHANGELOG.md` under "Unreleased" for user-visible changes
5. **Submit** a pull request with a clear description

## Code Standards

- Ruff formatting and linting (line length 100) and mypy type checks; every function needs type annotations
- Docstrings for public classes and functions
- Python 3.11+ syntax
- Keep platform-conditional imports behind the existing `sys.platform` guards; Linux must keep importing the package
- On macOS, IOBluetooth delivers RFCOMM events only while the main thread's run loop runs; do not move that loop to another thread
- Protocol constants belong in `mw75_streamer/config.py`
- The CSV headers, the `--ws` JSON and the `mw75-server` JSON messages are public formats; keep them backward compatible and update `docs-src/server.rst` with any server change

## Hardware Requirements

- **MW75 Neuro headphones** for device testing
- **A Bluetooth-enabled computer** running macOS or Windows 11 (Linux for transport work)

## Releasing (maintainers)

1. `uv version --bump minor` (or `patch` / `major`); `pyproject.toml` is the only place the version lives
2. Move the "Unreleased" notes in `CHANGELOG.md` under the new version and date
3. Merge to `main` through a pull request
4. Tag the merge commit (`git tag v1.2.0 && git push origin v1.2.0`); CI builds, tests and publishes to PyPI through trusted publishing

## Questions?

Open an issue for questions about:
- MW75 protocol details
- Architecture decisions
- Development environment setup
- Hardware-specific troubleshooting

We're here to help make your contribution successful!
