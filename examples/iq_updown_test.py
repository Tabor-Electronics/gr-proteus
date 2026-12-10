"""IQ up/down-conversion test: Proteus IQ Sink (DUC) -> cable -> Proteus IQ Source (DDC).

Runs a set of loopback cases through real GNU Radio flowgraphs and prints PASS/FAIL for
each. Every case is the same flowgraph with different settings:

    Signal Source(s) (complex) -> [Add] -> Proteus IQ Sink    TX: DUC, NCO at tx_cf
    Proteus IQ Source -> Vector Sink                           RX: DDC at rx_cf, / 16

A tone at baseband offset f_bb on TX comes out of the RX at

    f_rx = f_bb + (tx_cf - rx_cf)

so each case knows where every tone should land, and checks:

    frequency   the tone is within a few RX bins of where it should be
    level       tones keep their relative amplitude (two-tone case)
    image       nothing at -f_rx: I and Q aren't swapped or unbalanced (the image level
                is a real hardware figure: sideband suppression of the DUC + DDC chain)

It also reports the LO leakage (the DC spike) and the worst spur, for information.

    python examples/iq_updown_test.py                         # simulator, all cases
    python examples/iq_updown_test.py --address 192.168.1.50  # hardware: TX1 -> RX1, with an attenuator
    python examples/iq_updown_test.py --cf 2.2e9 --only two_tone,rx_retune
    python examples/iq_updown_test.py --plot                  # also saves a spectrum per case (PNG)
    python examples/iq_updown_test.py --list

Exit code 0 when every case passes, 1 otherwise, so it can run in CI or a production script.
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass, field

import numpy as np

BLOCK = 65536                   # TX segment, looped by the Proteus
TX_RATE = 1.125e9               # TX IQ rate; x8 = 9 GS/s DAC clock
ADC_RATE = 2.25e9               # RX: / 16 in the DDC = 140.625 MS/s
CAPTURE = 65568                 # RX samples per capture (multiple of 48)


# -- test cases -----------------------------------------------------------------------
def whole_cycles(f_hz: float, rate: float = TX_RATE, n: int = BLOCK) -> float:
    """Nearest frequency with a whole number of cycles in the TX block, so the loop is seamless."""
    return round(f_hz * n / rate) * rate / n


@dataclass
class Case:
    name: str
    what: str
    tones: list[tuple[float, float]]         # (baseband offset Hz, amplitude) on TX
    tx_df: float = 0.0                       # TX NCO = cf + tx_df
    rx_df: float = 0.0                       # RX DDC = cf + rx_df
    interpolation: int = 8
    retune: tuple[float, float] | None = None   # (new tx_df, new rx_df) while running
    tx_rate: float = TX_RATE
    results: dict = field(default_factory=dict)


def make_cases() -> list[Case]:
    f = whole_cycles
    return [
        Case("tone_pos", "single tone above the carrier",
             [(f(5e6), 0.8)]),
        Case("tone_neg", "single tone below the carrier (checks the sign of the spectrum)",
             [(f(-20e6), 0.8)]),
        Case("tone_edge", "tone near the edge of the RX band",
             [(f(45e6), 0.8)]),
        Case("two_tone", "+10 MHz and -25 MHz, 6 dB apart (orientation, level, image)",
             [(f(10e6), 0.5), (f(-25e6), 0.25)]),
        Case("rx_detuned", "RX tuned 8 MHz above TX: +5 MHz tone lands at -3 MHz",
             [(f(5e6), 0.8)], rx_df=8e6),
        Case("interp_x4", "x4 interpolation (DAC 4.5 GS/s)",
             [(f(15e6), 0.8)], interpolation=4),
        Case("interp_x2", "x2 interpolation (DAC 2.25 GS/s)",
             [(f(15e6), 0.8)], interpolation=2),
        Case("tx_retune", "TX NCO moved +6 MHz while running",
             [(f(5e6), 0.8)], retune=(6e6, 0.0)),
        Case("rx_retune", "RX DDC moved -4 MHz while running",
             [(f(5e6), 0.8)], retune=(0.0, -4e6)),
    ]


# -- the flowgraph (real GNU Radio) ------------------------------------------------------
def run_flowgraph(case: Case, cf: float, address: str, captures: int,
                  timeout: float = 60.0) -> np.ndarray:
    """Run one loopback case; return the last complete capture taken with the final settings."""
    import pmt
    from gnuradio import analog, blocks, gr

    from gr_proteus import iq_sink, iq_source

    tb = gr.top_block(f"Proteus IQ up/down: {case.name}")

    # TX: one Signal Source per tone, summed
    srcs = [analog.sig_source_c(case.tx_rate, analog.GR_COS_WAVE, f_bb, amp)
            for f_bb, amp in case.tones]
    tx = iq_sink(address, 1, cf + case.tx_df, case.tx_rate, case.interpolation, BLOCK,
                 "once", True)
    if len(srcs) == 1:
        tb.connect(srcs[0], tx)
    else:
        add = blocks.add_cc()
        for i, s in enumerate(srcs):
            tb.connect(s, (add, i))
        tb.connect(add, tx)

    # RX
    rx = iq_source(address, 1, cf + case.rx_df, ADC_RATE, CAPTURE, "HIGH")
    vec = blocks.vector_sink_c()
    tb.connect(rx, vec)

    def starts() -> list[int]:
        """Sample offsets where captures start (from the burst_start tags)."""
        return sorted(t.offset for t in vec.tags()
                      if pmt.symbol_to_string(t.key) == "burst_start")

    def wait_for(n_starts: int) -> None:
        """Until n_starts captures have begun and the last one has fully arrived."""
        t0 = time.time()
        while time.time() - t0 < timeout:
            s = starts()
            if len(s) >= n_starts and len(vec.data()) >= s[n_starts - 1] + CAPTURE:
                return
            time.sleep(0.05)
        raise TimeoutError(f"{case.name}: no data from the Proteus IQ Source in {timeout:.0f} s")

    tb.start()
    try:
        wait_for(captures)
        if case.retune is not None:
            # Retune, then skip the capture that may already be in flight, and use a later one
            n = len(starts())
            tx.set_center_freq(cf + case.retune[0])
            rx.set_center_freq(cf + case.retune[1])
            wait_for(n + 2)
        s = starts()[-1]
        data = vec.data()
    finally:
        tb.stop()
        tb.wait()
    x = np.asarray(data[s:s + CAPTURE], dtype=np.complex64)
    if x.size < CAPTURE:              # the last one is still arriving: use the one before
        s = starts()[-2]
        x = np.asarray(data[s:s + CAPTURE], dtype=np.complex64)
    return x


# -- analysis ------------------------------------------------------------------------------
def spectrum_db(x: np.ndarray, rate: float) -> tuple[np.ndarray, np.ndarray]:
    """Blackman-Harris windowed spectrum in dB, frequency axis centred on 0 (Hz)."""
    n = x.size
    k = np.arange(n)
    w = (0.35875 - 0.48829 * np.cos(2 * np.pi * k / n) + 0.14128 * np.cos(4 * np.pi * k / n)
         - 0.01168 * np.cos(6 * np.pi * k / n))
    s = np.fft.fftshift(np.fft.fft(x * w))
    p = 20 * np.log10(np.abs(s) + 1e-12)
    f = np.fft.fftshift(np.fft.fftfreq(n, 1 / rate))
    return f, p


def level_near(f, p, f0, span):
    """(dB, Hz) of the largest bin within +/- span of f0."""
    m = np.abs(f - f0) <= span
    if not m.any():
        return -np.inf, np.nan
    i = np.flatnonzero(m)[np.argmax(p[m])]
    return float(p[i]), float(f[i])


def analyse(case: Case, x: np.ndarray, rx_rate: float, freq_tol: float,
            level_tol: float, min_image: float) -> dict:
    tx_df, rx_df = case.retune if case.retune else (case.tx_df, case.rx_df)
    shift = tx_df - rx_df
    f, p = spectrum_db(x, rx_rate)
    bin_hz = rx_rate / x.size
    win = 6 * bin_hz                           # main lobe of the window, plus a margin
    expect = [(f_bb + shift, amp) for f_bb, amp in case.tones]
    ref_amp = max(a for _, a in expect)

    found, fails = [], []
    for f_exp, amp in expect:
        lv, f_meas = level_near(f, p, f_exp, max(freq_tol, win))
        found.append((f_exp, f_meas, lv, amp))
    # levels are relative to the strongest signal in the band (not counting the DC spike),
    # so a tone that is missing, or an image stronger than the tone, shows up as a level fail
    ref_lv = float(p[np.abs(f) > 3 * win].max())
    for f_exp, f_meas, lv, amp in found:
        err = f_meas - f_exp
        if not abs(err) <= freq_tol:
            fails.append(f"tone {f_exp / 1e6:+.3f} MHz found at {f_meas / 1e6:+.3f} MHz")
        rel_exp = 20 * np.log10(amp / ref_amp)
        if abs((lv - ref_lv) - rel_exp) > level_tol:
            fails.append(f"tone {f_exp / 1e6:+.3f} MHz at {lv - ref_lv:+.1f} dB, "
                         f"expected {rel_exp:+.1f} dB")

    # image: the mirror of each tone, unless another tone sits there
    images = []
    for f_exp, _, lv, _ in found:
        if any(abs(-f_exp - g) < 3 * win for g, *_ in found) or abs(f_exp) < 3 * win:
            continue
        im_lv, _ = level_near(f, p, -f_exp, win)
        images.append(lv - im_lv)
    img = min(images) if images else np.inf
    if img < min_image:
        fails.append(f"image only {img:.1f} dB down (limit {min_image:.0f} dB)")

    # information only: LO leakage at DC, and the worst spur away from tones, images and DC
    lo, _ = level_near(f, p, 0.0, win)
    mask = np.abs(f) > 3 * win
    for f_exp, *_ in found:
        mask &= (np.abs(f - f_exp) > 3 * win) & (np.abs(f + f_exp) > 3 * win)
    mask &= np.abs(f) < 0.4 * rx_rate                       # skip the DDC filter roll-off
    spur_lv = float(p[mask].max()) if mask.any() else -np.inf
    spur_f = float(f[mask][np.argmax(p[mask])]) if mask.any() else np.nan

    case.results = {
        "pass": not fails, "fails": fails, "f": f, "p": p - ref_lv,
        "tones": [(fe, fm, lv - ref_lv) for fe, fm, lv, _ in found],
        "image_db": img, "lo_dbc": lo - ref_lv, "spur_dbc": spur_lv - ref_lv,
        "spur_hz": spur_f, "freq_err_hz": max(abs(fm - fe) for fe, fm, *_ in found),
    }
    return case.results


# -- reporting -----------------------------------------------------------------------------
def report(cases: list[Case]) -> None:
    print()
    print(f"{'case':<11} {'result':<6} {'tone(s) at, MHz':<24} {'f err':>8} "
          f"{'image':>7} {'LO':>7} {'spur':>7}")
    print(f"{'':<11} {'':<6} {'':<24} {'kHz':>8} {'dB':>7} {'dBc':>7} {'dBc':>7}")
    print("-" * 76)
    for c in cases:
        r = c.results
        if "error" in r:
            print(f"{c.name:<11} {'ERROR':<6} {r['error']}")
            continue
        tones = ", ".join(f"{fm / 1e6:+.3f}" for _, fm, _ in r["tones"])
        img = "  -" if np.isinf(r["image_db"]) else f"{r['image_db']:.1f}"
        print(f"{c.name:<11} {'PASS' if r['pass'] else 'FAIL':<6} {tones:<24} "
              f"{r['freq_err_hz'] / 1e3:8.2f} {img:>7} {r['lo_dbc']:7.1f} {r['spur_dbc']:7.1f}")
        for msg in r["fails"]:
            print(f"{'':<18}- {msg}")
    print()


def plot(cases: list[Case], path: str) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("--plot needs matplotlib: conda install -c conda-forge matplotlib")
        return
    done = [c for c in cases if "f" in c.results]
    cols = 3
    rows = -(-len(done) // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(5 * cols, 3.2 * rows), squeeze=False)
    for ax, c in zip(axes.flat, done):
        r = c.results
        ax.plot(r["f"] / 1e6, r["p"], lw=0.6)
        for fe, *_ in r["tones"]:
            ax.axvline(fe / 1e6, color="tab:green", lw=0.8, ls="--")
        ax.set_title(f"{c.name}: {'PASS' if r['pass'] else 'FAIL'}", fontsize=10)
        ax.set_ylim(-100, 5)
        ax.set_xlabel("offset from RX centre (MHz)")
        ax.set_ylabel("dBc")
        ax.grid(alpha=0.3)
    for ax in list(axes.flat)[len(done):]:
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    print(f"spectra saved to {path}")


# -- main ----------------------------------------------------------------------------------
def main(argv=None, runner=run_flowgraph) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--address", default="sim", help="sim, an IP address, or dll[:slot]")
    ap.add_argument("--cf", type=float, default=1e9, help="carrier / centre frequency, Hz")
    ap.add_argument("--only", default="", help="comma-separated case names to run")
    ap.add_argument("--list", action="store_true", help="list the cases and exit")
    ap.add_argument("--captures", type=int, default=2, help="captures to let pass before measuring")
    ap.add_argument("--freq-tol", type=float, default=10e3, help="frequency tolerance, Hz")
    ap.add_argument("--level-tol", type=float, default=1.5, help="relative level tolerance, dB")
    ap.add_argument("--min-image", type=float, default=30.0, help="minimum image rejection, dB")
    ap.add_argument("--plot", nargs="?", const="iq_updown_test.png", default=None,
                    help="save the spectra to a PNG (default iq_updown_test.png)")
    a = ap.parse_args(argv)

    cases = make_cases()
    if a.list:
        for c in cases:
            print(f"{c.name:<11} {c.what}")
        return 0
    if a.only:
        want = {s.strip() for s in a.only.split(",") if s.strip()}
        unknown = want - {c.name for c in cases}
        if unknown:
            ap.error(f"unknown case(s): {', '.join(sorted(unknown))} (see --list)")
        cases = [c for c in cases if c.name in want]

    rx_rate = ADC_RATE / 16
    print(f"Proteus IQ up/down test at {a.cf / 1e9:.4f} GHz on '{a.address}': "
          f"TX {TX_RATE / 1e6:.3f} MS/s, RX {rx_rate / 1e6:.3f} MS/s")
    for c in cases:
        print(f"  {c.name:<11} {c.what} ...", flush=True)
        try:
            x = runner(c, a.cf, a.address, a.captures)
            analyse(c, x, rx_rate, a.freq_tol, a.level_tol, a.min_image)
        except Exception as e:  # noqa: BLE001 - report it and carry on with the next case
            c.results = {"pass": False, "error": f"{type(e).__name__}: {e}"}
    report(cases)
    if a.plot:
        plot(cases, a.plot)
    n_pass = sum(c.results.get("pass", False) for c in cases)
    print(f"{n_pass} of {len(cases)} cases passed")
    return 0 if n_pass == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
