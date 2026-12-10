"""Proteus Direct Source: a Proteus RX channel sampled directly -> real samples.

Direct mode: no DDC. The 12-bit ADC samples the input as is (up to 5.4 GS/s) and the
block outputs real samples scaled to -1..+1. This is the wide-bandwidth path: a 1 GHz
chirp fits, which the IQ path (140.6 MS/s) can't carry.

The digitizer runs one channel at a time in this mode, so a Direct Source needs the
digitizer to itself (no other source on the same instrument).

Like the IQ Source, it delivers *captures*: gap-free inside, a gap between them. The first
sample of every capture carries the tags burst_start (capture number) and rx_rate (S/s).
"""
from __future__ import annotations

import numpy as np
import pmt
from gnuradio import gr
from proteus_studio.digitizer import ADC_MID, RANGES, Digitizer, ScopeSettings

from . import connection

MAX_RATE = 5.4e9
STEP = 96                       # frame length granularity, samples


def legal_capture_len(n: int) -> int:
    return max(960, -(-int(n) // STEP) * STEP)


class direct_source(gr.sync_block):
    """RF in, real out. See the module docstring."""

    def __init__(self, address: str = "sim", channel: int = 1, samp_rate: float = 5.4e9,
                 capture_len: int = 65536, rx_range: str = "HIGH"):
        gr.sync_block.__init__(self, name="Proteus Direct Source", in_sig=None,
                               out_sig=[np.float32])
        if int(channel) not in (1, 2):
            raise ValueError("RX channel must be 1 or 2")
        if not 0 < float(samp_rate) <= MAX_RATE * (1 + 1e-9):
            raise ValueError(f"ADC rate must be above 0 and at most {MAX_RATE / 1e9:g} GS/s")
        if str(rx_range).upper() not in RANGES:
            raise ValueError(f"range must be one of {RANGES}")
        self.address = address
        self.channel = int(channel)
        self.samp_rate = float(samp_rate)
        self.capture_len = legal_capture_len(capture_len)
        self.rx_range = str(rx_range).upper()
        self._inst = None
        self._dig: Digitizer | None = None
        self._cap = np.zeros(0, np.float32)
        self._pos = 0
        self.captures = 0

    # -- flowgraph lifecycle ---------------------------------------------------
    def start(self):
        self._inst = connection.acquire(self.address)
        try:
            connection.claim_rx(self.address, self.channel, "DIR", "Proteus Direct Source")
        except Exception:
            connection.release(self.address)
            self._inst = None
            raise
        self._dig = Digitizer(self._inst)
        self._dig.configure(ScopeSettings(channel=self.channel, sample_rate=self.samp_rate,
                                          length=self.capture_len, range=self.rx_range))
        self._cap = np.zeros(0, np.float32)
        self._pos = 0
        self.captures = 0
        return True

    def stop(self):
        if self._inst is not None:
            try:
                if self._dig is not None:
                    self._dig.stop()
            finally:
                connection.unclaim(self.address, self.channel, tx=False)
                connection.release(self.address)
                self._inst, self._dig = None, None
        return True

    def get_samp_rate(self) -> float:
        """The rate the digitizer actually runs at (read back once started)."""
        if self._dig is not None:
            return float(getattr(self._dig, "actual_rate", self.samp_rate))
        return self.samp_rate

    # -- streaming ---------------------------------------------------------------
    def work(self, input_items, output_items):
        out = output_items[0]
        if self._pos >= self._cap.size:
            codes = self._dig.acquire().astype(np.float32)
            if codes.size == 0:
                raise RuntimeError("Proteus Direct Source: the digitizer returned no data")
            self._cap = (codes - ADC_MID) / ADC_MID
            self._pos = 0
            at = self.nitems_written(0)
            self.add_item_tag(0, at, pmt.intern("burst_start"), pmt.from_long(self.captures))
            self.add_item_tag(0, at, pmt.intern("rx_rate"), pmt.from_double(self.get_samp_rate()))
            self.captures += 1
        k = min(len(out), self._cap.size - self._pos)
        out[:k] = self._cap[self._pos:self._pos + k]
        self._pos += k
        return k
