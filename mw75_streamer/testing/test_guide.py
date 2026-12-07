"""
MW75 Testing Guide and Utilities

Provides testing guidance and utility functions for MW75 EEG streaming validation.
"""

import webbrowser
from importlib import resources

from ..utils.logging import get_logger


def _dashboard_available() -> bool:
    return resources.files("mw75_streamer.web").joinpath("dashboard.html").is_file()


class TestGuide:
    """Interactive testing guide for MW75 EEG streaming"""

    def __init__(self) -> None:
        self.logger = get_logger(__name__)

    def show_quick_start(self) -> None:
        """Display quick start testing instructions"""
        print("\n" + "=" * 70)
        print("MW75 EEG Streamer - Quick Test Guide")
        print("=" * 70)

        print("\nSTEP 1: Start Test Server")
        print("   Terminal 1:")
        print("   $ mw75-test-server")
        print("   or")
        print("   $ mw75-test-server --advanced")

        print("\nSTEP 2: Start EEG Streaming")
        print("   Terminal 2:")
        print("   $ mw75-streamer --ws ws://localhost:8080")
        print("   (add --mock to use synthetic data without a headset)")

        print("\nSTEP 3: Optional Browser Visualization (advanced server)")
        print("   Open http://localhost:8080/ in your browser")
        print("   (or press 'b' + Enter in the test server terminal)")

        print("\nEXPECTED RESULTS:")
        print("   • Test server receives JSON EEG packets")
        print("   • Packet counter increments correctly")
        print("   • Channel data shows realistic µV values")
        print("   • No dropped packets (or minimal drops)")
        print("   • Browser client displays real-time data")

        print("\n🔧 TROUBLESHOOTING:")
        print("   • Port 8080 in use? Try: --port 9000")
        print("   • MW75 not paired? Check your Bluetooth settings")
        print("   • No data? Make sure the MW75 is powered on and worn")

        print("=" * 70 + "\n")

    def open_browser_client(self, port: int = 8080) -> bool:
        """
        Open the dashboard served by a running advanced test server

        Args:
            port: Port of the advanced test server (``mw75-test-server --advanced``)

        Returns:
            True if browser was opened successfully, False otherwise
        """
        url = f"http://localhost:{port}/"
        try:
            opened = webbrowser.open(url)
        except webbrowser.Error as e:
            self.logger.error(f"Error opening the dashboard: {e}")
            return False
        if opened:
            self.logger.info(f"Dashboard opened: {url}")
        else:
            self.logger.info(f"Open the dashboard in a browser: {url}")
        return opened

    def validate_setup(self) -> dict:
        """
        Validate the testing setup

        Returns:
            Dictionary with validation results
        """
        results = {
            "websockets_available": False,
            "html_client_available": False,
            "port_8080_available": True,  # We'll assume it's available
        }

        # Check websockets library
        try:
            import websockets  # noqa: F401

            results["websockets_available"] = True
            self.logger.info("websockets library is available")
        except ImportError:
            self.logger.error("websockets library not found. Install with: pip install websockets")

        # Check the dashboard page
        if _dashboard_available():
            results["html_client_available"] = True
            self.logger.info("Browser dashboard is available")
        else:
            self.logger.error("Browser dashboard not found")

        # Check port availability (basic check)
        try:
            import socket

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            result = sock.connect_ex(("localhost", 8080))
            sock.close()

            if result == 0:
                results["port_8080_available"] = False
                self.logger.warning("Port 8080 appears to be in use")
            else:
                self.logger.info("Port 8080 appears to be available")

        except Exception as e:
            self.logger.warning(f"Could not check port 8080 availability: {e}")

        return results

    def show_test_checklist(self) -> None:
        """Display testing checklist for validation"""
        print("\n" + "=" * 70)
        print("MW75 EEG Streaming Test Checklist")
        print("=" * 70)

        checklist = [
            "[ ] Test server starts and listens on port 8080",
            "[ ] EEG streamer connects to WebSocket successfully",
            "[ ] JSON data is received and parsed correctly",
            "[ ] Packet counters increment sequentially",
            "[ ] Channel data shows realistic µV values (-200 to +200 range)",
            "[ ] REF and DRL values are present and reasonable",
            "[ ] No dropped packets (or minimal < 1%)",
            "[ ] Disconnected electrodes read about 200001 µV (the scaled lead-off sentinel)",
            "[ ] Clean disconnection when streamer stops",
            "[ ] Browser dashboard connects and displays data",
            "[ ] Real-time statistics update correctly",
            "[ ] All 12 EEG channels are present and updating",
        ]

        for item in checklist:
            print(f"   {item}")

        print("\nTips:")
        print("   • Good electrode contact is crucial for clean data")
        print("   • Streaming rate should be ~500 Hz (500 packets/second)")
        print("   • Checksum errors indicate communication issues")
        print("   • Counter jumps indicate dropped packets")

        print("=" * 70 + "\n")


def show_quick_start() -> None:
    """Convenience function to show quick start guide"""
    guide = TestGuide()
    guide.show_quick_start()


def open_browser_test() -> bool:
    """Convenience function to open browser test client"""
    guide = TestGuide()
    return guide.open_browser_client()


def validate_test_setup() -> dict:
    """Convenience function to validate testing setup"""
    guide = TestGuide()
    return guide.validate_setup()


if __name__ == "__main__":
    # If run directly, show the quick start guide
    show_quick_start()
