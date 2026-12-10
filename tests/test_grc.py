"""The GRC block files must match the Python constructors and install cleanly."""
import inspect
import re
from pathlib import Path

import pytest

from gr_proteus import direct_sink, direct_source, install_grc, iq_sink, iq_source

yaml = pytest.importorskip("yaml")
GRC = Path(__file__).parents[1] / "src" / "gr_proteus" / "grc"


@pytest.mark.parametrize("fname, cls", [("proteus_iq_sink.block.yml", iq_sink),
                                        ("proteus_iq_source.block.yml", iq_source),
                                        ("proteus_direct_sink.block.yml", direct_sink),
                                        ("proteus_direct_source.block.yml", direct_source)])
def test_block_file_matches_constructor(fname, cls):
    d = yaml.safe_load((GRC / fname).read_text())
    assert d["category"] == "[Proteus]"
    ids = [p["id"] for p in d["parameters"]]
    make = d["templates"]["make"]
    args = re.findall(r"\$\{(\w+)\}", make)
    assert args == ids, "make() arguments must follow the parameter order"
    sig = list(inspect.signature(cls.__init__).parameters)[1:]
    assert sig == ids, "parameter ids must match the constructor"
    assert d["templates"]["imports"] == f"from gr_proteus import {cls.__name__}"
    for p in d["parameters"]:                          # enum defaults must be one of the options
        if "options" in p:
            assert p["default"] in p["options"], p["id"]


def test_install_copies_all_blocks(tmp_path, capsys):
    assert install_grc.main([str(tmp_path)]) == 0
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        "proteus_direct_sink.block.yml", "proteus_direct_source.block.yml",
        "proteus_iq_sink.block.yml", "proteus_iq_source.block.yml"]
