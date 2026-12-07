"""
MW75 Testing Tools - Main Entry Point

Simple command-line interface for running WebSocket test servers.
"""

import argparse
import asyncio
import sys

from .. import __version__
from ..utils.logging import get_logger, setup_logging
from .websocket_server import SimpleWebSocketServer, WebSocketTestServer


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        prog="mw75-test-server",
        description="MW75 WebSocket Test Server - Validate EEG streaming functionality",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  mw75-test-server                     # Simple test server
  mw75-test-server --advanced          # Advanced test server with stats
  mw75-test-server --port 9000         # Custom port
  mw75-test-server --host 0.0.0.0      # Listen on all interfaces

Usage:
  1. Start the test server
  2. In another terminal: mw75-streamer --ws ws://localhost:8080 (add --mock without hardware)
  3. For browser visualization (advanced server):
     - Open http://localhost:8080/ (or press 'b' + Enter)
        """,
    )

    parser.add_argument("--host", default="localhost", help="Host to bind to (default: localhost)")

    parser.add_argument(
        "--port", "-p", type=int, default=8080, help="Port to listen on (default: 8080)"
    )

    parser.add_argument(
        "--advanced",
        "-a",
        action="store_true",
        help="Use advanced server with detailed statistics and browser support",
    )

    parser.add_argument(
        "--allow-origin",
        action="append",
        default=[],
        metavar="ORIGIN",
        help=(
            "advanced mode: also accept connections that send this Origin header, for example "
            "http://streamer.example.com:8080 (repeatable; '*' accepts any origin). Local "
            "pages, IP addresses, .local names and clients without an Origin are always accepted"
        ),
    )

    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    return parser.parse_args()


async def run_server(args: argparse.Namespace) -> bool:
    """Run the appropriate WebSocket test server"""
    logger = get_logger(__name__)

    try:
        server: SimpleWebSocketServer | WebSocketTestServer
        if args.advanced:
            logger.info("Starting advanced WebSocket test server...")
            server = WebSocketTestServer(
                host=args.host,
                port=args.port,
                verbose=args.verbose,
                allowed_origins=args.allow_origin,
            )
        else:
            logger.info("Starting simple WebSocket test server...")
            server = SimpleWebSocketServer(host=args.host, port=args.port, verbose=args.verbose)

        await server.start()

    except ImportError as e:
        logger.error(f"Missing dependency: {e}")
        logger.info("Install WebSocket support: pip install websockets")
        return False
    except OSError as e:
        if "Address already in use" in str(e):
            logger.error(f"Port {args.port} is already in use. Try a different port with --port")
        else:
            logger.error(f"Network error: {e}")
        return False
    except Exception as e:
        logger.error(f"Server error: {e}")
        return False

    return True


def main() -> None:
    """Main entry point (exits with status 2 on invalid arguments)"""
    args = parse_arguments()

    # Setup logging
    setup_logging(args.verbose, "mw75_streamer.testing")
    logger = get_logger(__name__)

    logger.info("MW75 WebSocket Test Server")
    logger.info(f"Starting on {args.host}:{args.port}")
    if args.advanced:
        logger.info("🔬 Advanced mode: Detailed statistics and browser support enabled")
        logger.info("Browser shortcut: Press 'b' + Enter to open EEG visualization")

    try:
        success = asyncio.run(run_server(args))
        if not success:
            sys.exit(1)
    except KeyboardInterrupt:
        logger.info("\nServer stopped by user")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
