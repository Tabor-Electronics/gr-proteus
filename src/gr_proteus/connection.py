"""One shared connection per instrument, so a sink and a source in the same flowgraph
use the same LAN socket (and the same command lock) instead of fighting over it.

Address strings, as typed in the block's "Address" field:

    sim                 the built-in Proteus simulator (no hardware; TX loops back to RX)
    192.168.1.50        LAN, SCPI port 5025
    192.168.1.50:5025   LAN with an explicit port
    dll                 TEPAdmin.dll (PXI / USB), first instrument found
    dll:3               TEPAdmin.dll, slot 3
"""
from __future__ import annotations

import logging
import threading

from proteus_driver import Proteus

log = logging.getLogger("gr_proteus")
_LOCK = threading.Lock()
_OPEN: dict[str, list] = {}          # key -> [Proteus, users]
_TX: dict[tuple[str, int], tuple[str, float, str]] = {}   # (key, channel) -> (mode, dac_rate, block)
_RX: dict[tuple[str, int], tuple[str, str]] = {}          # (key, channel) -> (mode, block)

#: above this DAC clock the other channel on the same DAC chip is unavailable
PAIR_RATE_LIMIT = 2.5e9


def _key(address: str) -> str:
    a = (address or "sim").strip()
    return a.lower() if a.lower().startswith(("sim", "dll")) else a


def _connect(address: str) -> Proteus:
    a = _key(address)
    if a == "sim":
        return Proteus.connect("sim")
    if a.startswith("dll"):
        slot = a.partition(":")[2]
        return Proteus.connect("dll", slot_id=int(slot) if slot else None)
    host, _, port = a.partition(":")
    return Proteus.connect("lan", host=host, port=int(port) if port else 5025)


def acquire(address: str) -> Proteus:
    """Open (or reuse) the connection for this address. Pair every call with release()."""
    k = _key(address)
    with _LOCK:
        entry = _OPEN.get(k)
        if entry is None:
            entry = _OPEN[k] = [_connect(k), 0]
        entry[1] += 1
        return entry[0]


def release(address: str) -> None:
    """Drop one user; the connection closes when the last block lets go."""
    k = _key(address)
    with _LOCK:
        entry = _OPEN.get(k)
        if entry is None:
            return
        entry[1] -= 1
        if entry[1] <= 0:
            del _OPEN[k]
            for d in (_TX, _RX):
                for c in [c for c in d if c[0] == k]:
                    del d[c]
            try:
                entry[0].close()
            except Exception as e:  # noqa: BLE001 - a dead socket must not crash the flowgraph
                log.debug("closing %s: %s", k, e)


def open_count() -> int:
    with _LOCK:
        return len(_OPEN)


# -- channel rules ------------------------------------------------------------------
class ChannelConflict(RuntimeError):
    """Two blocks in a flowgraph want hardware that can't be shared."""


def partner(channel: int) -> int:
    """The other channel on the same DAC chip: 1<->2, 3<->4."""
    return channel + 1 if channel % 2 else channel - 1


def claim_tx(address: str, channel: int, mode: str, dac_rate: float, block: str) -> None:
    """Reserve a TX channel. Rules confirmed on hardware so far:

    - one sink per channel;
    - a DAC clock above 2.5 GS/s takes the whole DAC chip, so the partner channel
      (1<->2, 3<->4) can't be used at the same time.
    Unconfirmed (warned, not refused): whether the two channels on a chip share one clock,
    and whether one can be Direct while the other is IQ.
    """
    k = _key(address)
    with _LOCK:
        if (k, channel) in _TX:
            other = _TX[(k, channel)][2]
            raise ChannelConflict(f"{block}: TX channel {channel} is already used by {other}")
        p = _TX.get((k, partner(channel)))
        if p is not None:
            p_mode, p_rate, p_block = p
            if max(dac_rate, p_rate) > PAIR_RATE_LIMIT * (1 + 1e-9):
                fast = channel if dac_rate >= p_rate else partner(channel)
                raise ChannelConflict(
                    f"{block}: channels {min(channel, partner(channel))} and "
                    f"{max(channel, partner(channel))} share one DAC, and channel {fast} runs above "
                    f"2.5 GS/s, which leaves no second channel ({p_block} is on channel "
                    f"{partner(channel)}). Use channel {channel + 2 if channel <= 2 else channel - 2} "
                    f"or a DAC clock of 2.5 GS/s or less.")
            if abs(dac_rate - p_rate) > 1:
                log.warning("%s: channels %d and %d share a DAC but run at %.4g and %.4g S/s; "
                            "they may share one clock (not yet confirmed)",
                            block, channel, partner(channel), dac_rate, p_rate)
            if p_mode != mode:
                log.warning("%s: channel %d is %s while channel %d on the same DAC is %s "
                            "(not yet confirmed that this is allowed)",
                            block, channel, mode, partner(channel), p_mode)
        _TX[(k, channel)] = (mode, float(dac_rate), block)


def claim_rx(address: str, channel: int, mode: str, block: str) -> None:
    """Reserve an RX channel. The digitizer runs in one mode at a time: Direct (single
    channel, real samples) or IQ (DDC). So a Direct source can't share the digitizer."""
    k = _key(address)
    with _LOCK:
        mine = {c: v for c, v in _RX.items() if c[0] == k}
        if (k, channel) in mine:
            raise ChannelConflict(f"{block}: RX channel {channel} is already used by "
                                  f"{mine[(k, channel)][1]}")
        for (_, ch), (m, other) in mine.items():
            if m == "DIR" or mode == "DIR":
                raise ChannelConflict(f"{block}: the digitizer is already used by {other} on "
                                      f"RX channel {ch}; a Direct source needs it to itself")
        _RX[(k, channel)] = (mode, block)


def unclaim(address: str, channel: int, tx: bool) -> None:
    with _LOCK:
        (_TX if tx else _RX).pop((_key(address), channel), None)
