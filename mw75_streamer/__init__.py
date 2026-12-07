"""
MW75 EEG Streamer

Stream 12-channel, 500 Hz EEG from MW75 Neuro headphones using BLE activation
and RFCOMM data streaming.

Developed by Arctop (https://arctop.com)
"""

import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _distribution_version

try:
    # pyproject.toml is the single source of truth for the version
    __version__ = _distribution_version("mw75-streamer")
except PackageNotFoundError:  # pragma: no cover - running from an uninstalled source tree
    __version__ = "0.0.0+unknown"

__author__ = "Eitan Kay"
__email__ = "opensource@arctop.com"
__maintainer__ = "Arctop"
__company__ = "Arctop"

from .data.packet_processor import ChecksumStats, EEGPacket, PacketProcessor
from .data.streamers import CSVWriter, LSLStreamer, StdoutStreamer, WebSocketStreamer

# Device classes exist only where real hardware is supported (macOS and Windows)
if sys.platform == "darwin":
    from .device.ble_manager import BLEManager
    from .device.mw75_device import MW75Device
    from .device.rfcomm_manager import RFCOMMManager
elif sys.platform == "win32":
    from .device.ble_manager import BLEManager
    from .device.mw75_device import MW75Device
    from .device.windows_rfcomm_manager import RFCOMMManager
else:
    MW75Device = None
    BLEManager = None
    RFCOMMManager = None

from .main import MW75Streamer
from .testing import open_browser_test, show_quick_start, validate_test_setup

__all__ = [
    "BLEManager",
    "CSVWriter",
    "ChecksumStats",
    "EEGPacket",
    "LSLStreamer",
    "MW75Device",
    "MW75Streamer",
    "PacketProcessor",
    "RFCOMMManager",
    "StdoutStreamer",
    "WebSocketStreamer",
    "__version__",
    "open_browser_test",
    "show_quick_start",
    "validate_test_setup",
]
