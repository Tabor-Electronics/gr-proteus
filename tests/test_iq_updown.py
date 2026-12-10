"""examples/iq_updown_test.py: its cases pass on the simulator, and its checks catch faults.

The real example runs GNU Radio flowgraphs; here a stand-in runner drives the blocks' work()
directly (as the other unit tests do), so the cases and the analysis are tested anywhere.
"""
import dataclasses
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from gr_proteus import iq_sink, iq_source

EXAMPLES = Path(__file__).parents[1] / "examples"
sys.path.insert(0, str(EXAMPLES))
import iq_updown_test as t


def direct_runner(case, cf, address, captures):
    n = np.arange(t.BLOCK)
    x = sum(a * np.exp(2j * np.pi * f * n / case.tx_rate) for f, a in case.tones)
    x = x.astype(np.complex64)
    tx = iq_sink(address, 1, cf + case.tx_df, case.tx_rate, case.interpolation, t.BLOCK,
                 "once", True)
    rx = iq_source(address, 1, cf + case.rx_df, t.ADC_RATE, t.CAPTURE, "HIGH")
    tx.start()
    rx.start()
    try:
        used = 0
        while used < x.size:
            used += tx.run_work([x[used:]], [])

        def capture():
            buf, got = np.zeros(t.CAPTURE, np.complex64), 0
            while got < t.CAPTURE:
                got += rx.run_work([], [buf[got:]])
            return buf

        for _ in range(captures):
            y = capture()
        if case.retune:
            tx.set_center_freq(cf + case.retune[0])
            rx.set_center_freq(cf + case.retune[1])
            capture()
            y = capture()
        return y
    finally:
        tx.stop()
        rx.stop()


def test_all_cases_pass_on_simulator(capsys):
    assert t.main(["--captures", "1"], runner=direct_runner) == 0
    assert "9 of 9 cases passed" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["tone_pos", "two_tone", "rx_detuned"])
def test_swapped_iq_fails(name, capsys):
    swapped = lambda *a: np.conj(direct_runner(*a))
    assert t.main(["--only", name, "--captures", "1"], runner=swapped) == 1
    assert "image only" in capsys.readouterr().out


def test_wrong_offset_fails(capsys):
    def detuned(case, *a):                  # the RX is 1 MHz off, but the analysis isn't told
        return direct_runner(dataclasses.replace(case, rx_df=case.rx_df + 1e6), *a)
    assert t.main(["--only", "tone_pos", "--captures", "1"], runner=detuned) == 1
    assert "FAIL" in capsys.readouterr().out


def test_unknown_case_is_refused():
    with pytest.raises(SystemExit):
        t.main(["--only", "nope"], runner=direct_runner)


@pytest.mark.parametrize("fname", ["iq_updown_demo.grc", "iq_updown_demo_40mhz.grc"])
def test_demo_grc_uses_real_block_parameters(fname):
    grc = yaml.safe_load((EXAMPLES / fname).read_text())
    blockdir = Path(__file__).parents[1] / "src" / "gr_proteus" / "grc"
    names = {b["name"] for b in grc["blocks"]}
    for b in grc["blocks"]:
        f = blockdir / f"{b['id']}.block.yml"
        if f.exists():
            # every Proteus parameter is set; GRC adds its own (alias, affinity...) on save
            ids = {p["id"] for p in yaml.safe_load(f.read_text())["parameters"]}
            assert ids <= set(b["parameters"]), b["name"]
    for src, _, dst, _ in grc["connections"]:
        assert src in names and dst in names
