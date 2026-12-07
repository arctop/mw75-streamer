"""
MW75 Data Processing

Modules for processing MW75 EEG packets and streaming data to various outputs.
"""

from .packet_processor import ChecksumStats, EEGPacket, PacketProcessor
from .streamers import CSVWriter, StdoutStreamer, WebSocketStreamer

# Import LSLStreamer conditionally
try:
    from .streamers import LSLStreamer  # noqa: F401

    _LSL_AVAILABLE = True
except ImportError:
    _LSL_AVAILABLE = False

__all__ = [
    "CSVWriter",
    "ChecksumStats",
    "EEGPacket",
    "PacketProcessor",
    "StdoutStreamer",
    "WebSocketStreamer",
]

# Add LSLStreamer to __all__ only if available
if _LSL_AVAILABLE:
    __all__.append("LSLStreamer")
