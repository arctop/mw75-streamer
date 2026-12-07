"""
MW75 Device Management

Modules for handling MW75 device connections, BLE activation, and RFCOMM streaming.
"""

import sys

if sys.platform == "darwin":
    from .ble_manager import BLEManager
    from .mw75_device import MW75Device
    from .rfcomm_manager import RFCOMMDelegate, RFCOMMManager

    __all__: list[str] = [
        "BLEManager",
        "MW75Device",
        "RFCOMMDelegate",
        "RFCOMMManager",
    ]
elif sys.platform == "win32":
    from .ble_manager import BLEManager
    from .mw75_device import MW75Device
    from .windows_rfcomm_manager import RFCOMMManager

    RFCOMMDelegate = None
    __all__ = ["BLEManager", "MW75Device", "RFCOMMManager"]
else:
    # On unsupported platforms, these will be None
    BLEManager = None
    RFCOMMManager = None
    RFCOMMDelegate = None
    MW75Device = None

    __all__: list[str] = []
