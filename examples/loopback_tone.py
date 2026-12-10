"""Loopback test: a tone out of TX channel 1, captured on RX channel 1, peak reported.

    python examples/loopback_tone.py                          # IQ mode, simulator
    python examples/loopback_tone.py --mode direct            # Direct mode, simulator
    python examples/loopback_tone.py --address 192.168.1.50   # hardware: cable TX1 -> RX1

IQ mode:      Signal Source (complex) -> Proteus IQ Sink (DUC, NCO at --freq)
              Proteus IQ Source (DDC at --freq) -> Head -> Vector Sink
              The tone is 4.98 MHz above the centre frequency.
Direct mode:  Signal Source (float, 1 GHz at 9 GS/s) -> Proteus Direct Sink
              Proteus Direct Source (5.4 GS/s) -> Head -> Vector Sink
"""
from __future__ import annotations

import argparse
import time

import numpy as np
from gnuradio import analog, blocks, gr

from gr_proteus import direct_sink, direct_source, iq_sink, iq_source

BLOCK = 65536                # one looped segment


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--address", default="sim")
    ap.add_argument("--mode", choices=("iq", "direct"), default="iq")
    ap.add_argument("--freq", type=float, default=1e9, help="IQ: centre frequency, Hz")
    ap.add_argument("--captures", type=int, default=5)
    a = ap.parse_args()

    tb = gr.top_block("Proteus loopback")
    if a.mode == "iq":
        tx_rate, cycles, capture = 1.125e9, 290, 65568          # X8 -> 9 GS/s DAC
        tone_hz = cycles * tx_rate / BLOCK
        src = analog.sig_source_c(tx_rate, analog.GR_COS_WAVE, tone_hz, 0.8)
        tx = iq_sink(a.address, 1, a.freq, tx_rate, 8, BLOCK, "once", True)
        rx = iq_source(a.address, 1, a.freq, 2.25e9, capture, "HIGH")
        head = blocks.head(gr.sizeof_gr_complex, capture * a.captures)
        vec = blocks.vector_sink_c()
    else:
        tx_rate, cycles, capture = 9e9, 7282, 19200             # 1.0000 GHz, whole cycles
        tone_hz = cycles * tx_rate / BLOCK
        src = analog.sig_source_f(tx_rate, analog.GR_COS_WAVE, tone_hz, 0.8)
        tx = direct_sink(a.address, 1, tx_rate, BLOCK, "once", True)
        rx = direct_source(a.address, 1, 5.4e9, capture, "HIGH")
        head = blocks.head(gr.sizeof_float, capture * a.captures)
        vec = blocks.vector_sink_f()
    tb.connect(src, tx)
    tb.connect(rx, head, vec)

    tb.start()
    t0 = time.time()
    while len(vec.data()) < capture * a.captures and time.time() - t0 < 60:
        time.sleep(0.05)
    rx_rate = rx.get_samp_rate()
    tb.stop()
    tb.wait()

    x = np.array(vec.data()[-capture:])
    if x.size < capture:
        print("not enough samples captured")
        return 1
    if a.mode == "iq":
        spec = np.abs(np.fft.fftshift(np.fft.fft(x * np.hanning(x.size))))
        f = np.fft.fftshift(np.fft.fftfreq(x.size, 1 / rx_rate))
        what = "offset from the centre"
    else:
        spec = np.abs(np.fft.rfft((x - x.mean()) * np.hanning(x.size)))
        f = np.fft.rfftfreq(x.size, 1 / rx_rate)
        what = "absolute"
    i = int(np.argmax(spec))
    print(f"sent {tone_hz / 1e6:.3f} MHz ({what}); peak at {f[i] / 1e6:.3f} MHz, "
          f"{20 * np.log10(spec[i] / np.median(spec)):.1f} dB above the floor "
          f"(RX rate {rx_rate / 1e6:.3f} MS/s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
