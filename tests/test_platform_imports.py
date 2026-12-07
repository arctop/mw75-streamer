"""Platform-conditional imports are load-bearing: assert them on every CI runner."""

import importlib
import sys

import pytest

import mw75_streamer

HARDWARE_PLATFORMS = ("darwin", "win32")


def test_device_classes_follow_the_platform() -> None:
    exported = (mw75_streamer.MW75Device, mw75_streamer.BLEManager, mw75_streamer.RFCOMMManager)
    if sys.platform in HARDWARE_PLATFORMS:
        assert all(cls is not None for cls in exported)
    else:
        assert all(cls is None for cls in exported)


@pytest.mark.parametrize(
    "module",
    [
        "mw75_streamer.main",
        "mw75_streamer.data",
        "mw75_streamer.device",
        "mw75_streamer.device.ble_manager",
        "mw75_streamer.device.mock_rfcomm_manager",
        "mw75_streamer.device.stream_watchdog",
        "mw75_streamer.device.windows_rfcomm_manager",
        "mw75_streamer.panel",
        "mw75_streamer.server",
        "mw75_streamer.testing",
        "mw75_streamer.utils",
    ],
)
def test_cross_platform_modules_import(module: str) -> None:
    importlib.import_module(module)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS-only modules")
def test_macos_device_modules_import() -> None:
    for module in ("ble_manager", "rfcomm_manager", "mw75_device"):
        importlib.import_module(f"mw75_streamer.device.{module}")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only modules")
def test_windows_device_modules_import() -> None:
    from mw75_streamer.device import mw75_device, windows_rfcomm_manager

    assert mw75_device.RFCOMMManager is windows_rfcomm_manager.RFCOMMManager


def test_package_exposes_version_and_streamer() -> None:
    assert mw75_streamer.__version__
    assert mw75_streamer.MW75Streamer.__name__ == "MW75Streamer"
