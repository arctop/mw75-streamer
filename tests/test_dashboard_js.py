"""The dashboard's JavaScript unit tests (tests/js), run with Node.js when it is installed."""

import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_dashboard_signal_math() -> None:
    tests = sorted(str(p) for p in (Path(__file__).parent / "js").glob("*.test.mjs"))
    assert tests
    result = subprocess.run(
        [str(NODE), "--test", *tests], capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
