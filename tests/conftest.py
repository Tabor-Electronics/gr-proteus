import os
import sys
from pathlib import Path

# Unit tests call work() directly, so they use a small stub of GNU Radio even when the real
# one is installed. test_real_gnuradio.py runs a real flowgraph in a subprocess instead.
sys.path.insert(0, str(Path(__file__).parent / "stubs"))
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
# proteus-driver checked out next to this repo, if it isn't pip-installed
_ps = Path(__file__).parents[2] / "proteus-driver" / "src"
if _ps.is_dir() and "PROTEUS_DRIVER_INSTALLED" not in os.environ:
    sys.path.insert(1, str(_ps))
