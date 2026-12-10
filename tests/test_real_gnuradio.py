"""Runs a real GNU Radio flowgraph (sim instrument) when GNU Radio is installed.

Skipped elsewhere. Runs in a subprocess so the unit tests' GNU Radio stub doesn't interfere.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def _has_gnuradio() -> bool:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, "-c", "import gnuradio.gr"], capture_output=True, env=env,
                       check=False)
    return r.returncode == 0


@pytest.mark.skipif(not _has_gnuradio(), reason="GNU Radio not installed")
@pytest.mark.parametrize("mode", ["iq", "direct"])
def test_loopback_example_runs(mode):
    r = subprocess.run([sys.executable, str(ROOT / "examples" / "loopback_tone.py"),
                        "--address", "sim", "--mode", mode, "--captures", "3"],
                       capture_output=True, text=True, timeout=120, check=False)
    assert r.returncode == 0, r.stderr
    assert "peak at" in r.stdout


@pytest.mark.skipif(not _has_gnuradio(), reason="GNU Radio not installed")
def test_iq_updown_example_runs():
    r = subprocess.run([sys.executable, str(ROOT / "examples" / "iq_updown_test.py"),
                        "--address", "sim", "--only", "tone_pos,two_tone,rx_retune"],
                       capture_output=True, text=True, timeout=300, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "3 of 3 cases passed" in r.stdout
