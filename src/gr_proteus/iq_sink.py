"""Proteus IQ Sink: complex baseband from a flowgraph -> RF out of a Proteus TX channel.

The samples go through the DUC (IQ mode only): uploaded at the IQ rate, interpolated
X2/X4/X8 to the DAC clock and mixed up to the centre frequency by the NCO.

This version plays *blocks*, not a continuous stream. It collects `block_len` samples,
uploads them as one segment and the Proteus loops that segment:

    mode "once"   - load the first block and keep looping it (the rest of the input
                    is read and dropped). Right for test signals and loopable waveforms.
    mode "update" - reload with each new block. The output jumps at every reload and
                    there is a short gap while the segment is written.

Make the block an exact whole number of periods of your signal, or the loop will click
where the end meets the start. Continuous streaming is a later step.
"""
from __future__ import annotations

import logging
import time

import numpy as np
from gnuradio import gr
from proteus_driver import rf
from proteus_driver.modulation import IQWaveform

from . import connection

log = logging.getLogger("gr_proteus")

PAIRS_STEP = 32                 # segment length granularity, in IQ pairs
MIN_PAIRS = 64
MAX_PAIRS = 16_000_000
MODES = ("once", "update")


def legal_block_len(n: int) -> int:
    """Round a requested block length up to one the Proteus accepts."""
    n = max(MIN_PAIRS, int(n))
    n = -(-n // PAIRS_STEP) * PAIRS_STEP
    if n > MAX_PAIRS:
        raise ValueError(f"block length {n} is above the {MAX_PAIRS} IQ-sample limit")
    return n


class iq_sink(gr.sync_block):
    """Complex in, RF out. See the module docstring."""

    def __init__(self, address: str = "sim", channel: int = 1, center_freq: float = 1e9,
                 samp_rate: float = 1.125e9, interpolation: int = 8, block_len: int = 65536,
                 mode: str = "once", stop_output: bool = True):
        gr.sync_block.__init__(self, name="Proteus IQ Sink", in_sig=[np.complex64], out_sig=None)
        if int(interpolation) not in rf.INTERPOLATIONS:
            raise ValueError(f"interpolation must be one of {rf.INTERPOLATIONS}")
        rf.check_iq_rates(float(samp_rate), int(interpolation))
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if int(channel) < 1:
            raise ValueError("channel must be 1 or higher")
        self.address = address
        self.channel = int(channel)
        self.center_freq = float(center_freq)
        self.samp_rate = float(samp_rate)
        self.interpolation = int(interpolation)
        self.block_len = legal_block_len(block_len)
        if self.block_len != int(block_len):
            log.warning("Proteus IQ Sink: block length rounded up from %d to %d samples",
                        int(block_len), self.block_len)
        self.mode = mode
        self.stop_output = bool(stop_output)
        self._inst = None
        self._buf = np.zeros(self.block_len, np.complex64)
        self._fill = 0
        self.blocks_played = 0
        self.clipped = 0                 # samples with |I| or |Q| above 1 in the last block

    # -- flowgraph lifecycle ---------------------------------------------------
    def start(self):
        self._inst = connection.acquire(self.address)
        try:
            connection.claim_tx(self.address, self.channel, "DUC",
                                self.samp_rate * self.interpolation, "Proteus IQ Sink")
        except Exception:
            connection.release(self.address)
            self._inst = None
            raise
        self._fill = 0
        self.blocks_played = 0
        return True

    def stop(self):
        if self._inst is not None:
            try:
                if self.stop_output:
                    rf.VSG(self._inst).stop(self.channel)
            finally:
                connection.unclaim(self.address, self.channel, tx=True)
                connection.release(self.address)
                self._inst = None
        return True

    # -- runtime controls (GRC callbacks) ----------------------------------------
    def set_center_freq(self, f: float) -> None:
        self.center_freq = float(f)
        if self._inst is not None and self.blocks_played:
            with self._inst.lock:
                self._inst.write(f":INST:CHAN {self.channel}")
                self._inst.write(f":SOUR:NCO:CFR1 {self.center_freq:.12g}")

    def get_center_freq(self) -> float:
        return self.center_freq

    # -- streaming ---------------------------------------------------------------
    def work(self, input_items, output_items):
        x = input_items[0]
        if self.mode == "once" and self.blocks_played:
            time.sleep(0.002)            # nothing more to send; don't spin the CPU
            return len(x)
        take = min(len(x), self.block_len - self._fill)
        self._buf[self._fill:self._fill + take] = x[:take]
        self._fill += take
        if self._fill == self.block_len:
            self._fill = 0
            self.play_block(self._buf)
        return take

    def play_block(self, iq: np.ndarray) -> dict:
        """Upload one block and play it looping. Values are full scale at |I|,|Q| = 1."""
        iq = np.asarray(iq, dtype=np.complex128)
        over = (np.abs(iq.real) > 1) | (np.abs(iq.imag) > 1)
        self.clipped = int(over.sum())
        if self.clipped:
            log.warning("Proteus IQ Sink: %d of %d samples above full scale were clipped "
                        "(keep |I| and |Q| <= 1)", self.clipped, iq.size)
        w = IQWaveform(iq=iq, symbols=np.empty(0, complex), modulation="GNU Radio",
                       symbol_rate=self.samp_rate, iq_rate=self.samp_rate, filter="none",
                       alpha=0.0)
        if self._inst is None:
            raise RuntimeError("Proteus IQ Sink is not started")
        info = rf.VSG(self._inst).play(w, channel=self.channel, cf=self.center_freq,
                                       interpolation=self.interpolation)
        self.blocks_played += 1
        return info
