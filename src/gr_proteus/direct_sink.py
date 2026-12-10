"""Proteus Direct Sink: real samples from a flowgraph -> straight to a Proteus DAC.

Direct mode: no IQ, no interpolation, no NCO. Every sample you send is a DAC sample, so
the flowgraph's sample rate *is* the DAC clock (0.1 to 9 GS/s). A 1 GHz tone is built in
the flowgraph at, say, 9 GS/s and played as is.

Sample size follows the model, as in Proteus Studio's TX: AFG: 16-bit on most Proteus
models (including the P9484M at 9 GS/s), 8-bit on the P908x.

Like the IQ Sink, this plays *blocks*: it collects `block_len` samples, uploads them as
one segment and the Proteus loops it ("once"), or reloads with every block ("update").
Make the block a whole number of signal periods so the loop is seamless.

Above 2.5 GS/s the other channel on the same DAC chip (1<->2, 3<->4) is unavailable.
"""
from __future__ import annotations

import logging
import time

import numpy as np
from gnuradio import gr
from proteus_studio import afg, rf
from proteus_studio.instrument import to_dac_codes

from . import connection

log = logging.getLogger("gr_proteus")

STEP = 64                       # segment length granularity, samples
MIN_LEN = 1024
MAX_LEN = 16_000_000
MODES = ("once", "update")


def legal_block_len(n: int) -> int:
    """Round a requested block length up to one the Proteus accepts in direct mode."""
    n = max(MIN_LEN, int(n))
    n = -(-n // STEP) * STEP
    if n > MAX_LEN:
        raise ValueError(f"block length {n} is above the {MAX_LEN}-sample limit")
    return n


class direct_sink(gr.sync_block):
    """Real in, DAC out. See the module docstring."""

    def __init__(self, address: str = "sim", channel: int = 1, samp_rate: float = 9e9,
                 block_len: int = 65536, mode: str = "once", stop_output: bool = True):
        gr.sync_block.__init__(self, name="Proteus Direct Sink", in_sig=[np.float32], out_sig=None)
        afg.check_rate(float(samp_rate))
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if int(channel) < 1:
            raise ValueError("channel must be 1 or higher")
        self.address = address
        self.channel = int(channel)
        self.samp_rate = float(samp_rate)
        self.block_len = legal_block_len(block_len)
        if self.block_len != int(block_len):
            log.warning("Proteus Direct Sink: block length rounded up from %d to %d samples",
                        int(block_len), self.block_len)
        self.mode = mode
        self.stop_output = bool(stop_output)
        self._inst = None
        self._buf = np.zeros(self.block_len, np.float32)
        self._fill = 0
        self.blocks_played = 0
        self.clipped = 0
        self.dac_bits = 0

    # -- flowgraph lifecycle ---------------------------------------------------
    def start(self):
        self._inst = connection.acquire(self.address)
        try:
            connection.claim_tx(self.address, self.channel, "DIR", self.samp_rate,
                                "Proteus Direct Sink")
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
                    with self._inst.lock:
                        self._inst.write(f":INST:CHAN {self.channel}")
                        self._inst.write(":OUTP OFF")
            finally:
                connection.unclaim(self.address, self.channel, tx=True)
                connection.release(self.address)
                self._inst = None
        return True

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

    def play_block(self, x: np.ndarray) -> dict:
        """Upload one block and play it looping. Full scale is -1..+1."""
        if self._inst is None:
            raise RuntimeError("Proteus Direct Sink is not started")
        x = np.asarray(x, dtype=np.float64)
        self.clipped = int((np.abs(x) > 1).sum())
        if self.clipped:
            log.warning("Proteus Direct Sink: %d of %d samples above full scale were clipped "
                        "(keep samples within -1..+1)", self.clipped, x.size)
        inst, ch, seg = self._inst, self.channel, self.channel
        self.dac_bits = afg.dac_bits_for(self.samp_rate, inst)
        codes = to_dac_codes(x, self.dac_bits)
        data = codes.astype("<u2").tobytes() if self.dac_bits == 16 else codes.tobytes()

        def wr(cmd: str) -> None:
            inst.write(cmd)
            afg._check(inst, cmd)

        with inst.lock:                       # same sequence as Proteus Studio's TX: AFG
            inst.write("*CLS")
            wr(f":INST:CHAN {ch}")
            wr(":SOUR:MODE DIR")
            wr(":SOUR:INT NONE")              # DIR alone keeps an earlier X8 interpolation
            rf.CHANNEL_MODE[ch] = "DIR"
            wr(f":FREQ:RAST {self.samp_rate:.12g}")
            wr(":INIT:CONT ON")
            wr(f":TRAC:DEF {seg},{codes.size}")
            wr(f":TRAC:SEL {seg}")
            inst.t.write_binary(":TRAC:DATA 0,#", data)
            afg._check(inst, f":TRAC:DATA ({len(data)} bytes, {self.dac_bits}-bit)")
            wr(f":FUNC:MODE:SEGM {seg}")
            wr(":OUTP ON")
        self.blocks_played += 1
        return {"channel": ch, "fs": self.samp_rate, "length": codes.size, "dac_bits": self.dac_bits}
