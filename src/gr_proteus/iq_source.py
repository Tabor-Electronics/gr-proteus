"""Proteus IQ Source: RF into a Proteus RX channel -> complex baseband into a flowgraph.

The digitizer runs with the complex DDC on (IQ mode only): the input is mixed down from
the centre frequency, decimated, and comes out as complex samples at

    samp_rate = adc_rate / decimation          (2.25 GS/s / 16 = 140.625 MS/s by default)

This version delivers *captures*, not a continuous stream. Each capture is `capture_len`
samples with no gaps inside it, but there is a gap between captures while the data is
read. Every capture starts with stream tags, so downstream blocks can tell:

    burst_start   capture number (long)
    rx_freq       centre frequency in Hz (double)
    rx_rate       output sample rate in S/s (double)

Continuous streaming is a later step.
"""
from __future__ import annotations

import numpy as np
import pmt
from gnuradio import gr
from proteus_studio.rf import IQReceiver

from . import connection

WORDS_STEP = 96                 # RX frame length granularity, in 16-bit words (I and Q)
RANGES = ("HIGH", "MED", "LOW")


def legal_capture_len(n: int) -> int:
    """IQ samples per capture, rounded up so the frame is a multiple of 96 words."""
    step = WORDS_STEP // 2
    return max(480, -(-int(n) // step) * step)


class iq_source(gr.sync_block):
    """RF in, complex out. See the module docstring."""

    def __init__(self, address: str = "sim", channel: int = 1, center_freq: float = 1e9,
                 adc_rate: float = 2.25e9, capture_len: int = 65536, rx_range: str = "HIGH"):
        gr.sync_block.__init__(self, name="Proteus IQ Source", in_sig=None, out_sig=[np.complex64])
        if int(channel) not in (1, 2):
            raise ValueError("RX channel must be 1 or 2")
        if str(rx_range).upper() not in RANGES:
            raise ValueError(f"range must be one of {RANGES}")
        self.address = address
        self.channel = int(channel)
        self.center_freq = float(center_freq)
        self.adc_rate = float(adc_rate)
        self.capture_len = legal_capture_len(capture_len)
        self.rx_range = str(rx_range).upper()
        self._inst = None
        self._rx: IQReceiver | None = None
        self._cap = np.zeros(0, np.complex64)
        self._pos = 0
        self.captures = 0

    # -- flowgraph lifecycle ---------------------------------------------------
    def start(self):
        self._inst = connection.acquire(self.address)
        try:
            connection.claim_rx(self.address, self.channel, "DDC", "Proteus IQ Source")
        except Exception:
            connection.release(self.address)
            self._inst = None
            raise
        self._rx = IQReceiver(self._inst)
        self._rx.configure(channel=self.channel, cf=self.center_freq, adc_rate=self.adc_rate,
                           length=self.capture_len * 2, range=self.rx_range)
        self._cap = np.zeros(0, np.complex64)
        self._pos = 0
        self.captures = 0
        return True

    def stop(self):
        if self._inst is not None:
            try:
                if self._rx is not None:
                    self._rx.stop()
            finally:
                connection.unclaim(self.address, self.channel, tx=False)
                connection.release(self.address)
                self._inst, self._rx = None, None
        return True

    # -- runtime controls (GRC callbacks) ----------------------------------------
    def set_center_freq(self, f: float) -> None:
        self.center_freq = float(f)
        if self._rx is not None:
            with self._inst.lock:
                self._inst.write(f":DIG:DDC:CFR{self.channel} {self.center_freq:.12g}")
            self._rx.cf = self.center_freq

    def get_center_freq(self) -> float:
        return self.center_freq

    def get_samp_rate(self) -> float:
        """Actual output rate (uses the decimation the instrument reports once started)."""
        if self._rx is not None:
            return self._rx.iq_rate
        return self.adc_rate / 16

    # -- streaming ---------------------------------------------------------------
    def work(self, input_items, output_items):
        out = output_items[0]
        if self._pos >= self._cap.size:
            self._cap = self._rx.acquire_iq().astype(np.complex64)
            self._pos = 0
            if self._cap.size == 0:
                raise RuntimeError("Proteus IQ Source: the digitizer returned no data")
            at = self.nitems_written(0)
            self.add_item_tag(0, at, pmt.intern("burst_start"), pmt.from_long(self.captures))
            self.add_item_tag(0, at, pmt.intern("rx_freq"), pmt.from_double(self.center_freq))
            self.add_item_tag(0, at, pmt.intern("rx_rate"), pmt.from_double(self.get_samp_rate()))
            self.captures += 1
        k = min(len(out), self._cap.size - self._pos)
        out[:k] = self._cap[self._pos:self._pos + k]
        self._pos += k
        return k
