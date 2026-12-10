"""Copy the block definitions where GNU Radio Companion looks for them.

    python -m gr_proteus.install_grc            # into ~/.grc_gnuradio
    python -m gr_proteus.install_grc C:\\some\\dir

Restart GNU Radio Companion afterwards; the blocks appear under "Proteus".
"""
from __future__ import annotations

import shutil
import sys
from importlib import resources
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    dest = Path(argv[0]) if argv else Path.home() / ".grc_gnuradio"
    dest.mkdir(parents=True, exist_ok=True)
    src = resources.files("gr_proteus") / "grc"
    n = 0
    for f in src.iterdir():
        if f.name.endswith(".yml"):
            with resources.as_file(f) as p:
                shutil.copy(p, dest / f.name)
            n += 1
    print(f"Copied {n} block files to {dest}")
    return 0 if n else 1


if __name__ == "__main__":
    raise SystemExit(main())
