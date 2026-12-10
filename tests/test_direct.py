import numpy as np
import pytest

from gr_proteus import connection, direct_sink, direct_source, iq_sink, iq_source
from gr_proteus.connection import ChannelConflict
from gr_proteus.direct_sink import legal_block_len
from gr_proteus.direct_source import legal_capture_len

L = 65536


def tone(k, n=L, amp=0.8):
    return (amp * np.cos(2 * np.pi * k * np.arange(n) / n)).astype(np.float32)


def feed(blk, x, chunk=8192):
    for i in range(0, x.size, chunk):
        part, used = x[i:i + chunk], 0
        while used < part.size:
            used += blk.run_work([part[used:]], [])


def pull(blk, n, chunk=4000):
    out, got = np.zeros(n, np.float32), 0
    while got < n:
        buf = np.zeros(min(chunk, n - got), np.float32)
        k = blk.run_work([], [buf])
        out[got:got + k] = buf[:k]
        got += k
    return out


@pytest.fixture(autouse=True)
def _no_leaks():
    yield
    assert connection.open_count() == 0, "a block left a connection open"


def test_lengths():
    assert legal_block_len(65536) == 65536
    assert legal_block_len(100) == 1024
    assert legal_block_len(65537) == 65600
    assert legal_capture_len(65536) == 65568
    assert legal_capture_len(1) == 960


@pytest.mark.parametrize("kw", [{"samp_rate": 10e9}, {"samp_rate": 1e6}, {"mode": "x"},
                                {"channel": 0}])
def test_direct_sink_rejects_bad_settings(kw):
    with pytest.raises(ValueError):
        direct_sink(**kw)


@pytest.mark.parametrize("kw", [{"samp_rate": 6e9}, {"channel": 3}, {"rx_range": "HUGE"}])
def test_direct_source_rejects_bad_settings(kw):
    with pytest.raises(ValueError):
        direct_source(**kw)


def test_direct_sink_plays_straight_to_the_dac():
    s = direct_sink("sim", channel=1, samp_rate=9e9, block_len=L)
    s.start()
    try:
        s._inst.write(":SOUR:INT X8")                  # left over from an IQ session
        feed(s, tone(7282))
        st = s._inst.t.state
        assert s.blocks_played == 1
        assert st[(1, ":SOUR:MODE")] == "DIR"
        assert st[(1, ":SOUR:INT")] == "NONE"          # interpolation cleared
        assert float(st[(1, ":FREQ:RAST")]) == pytest.approx(9e9)
        assert s.dac_bits == 16
        assert len(s._inst.t.segments[1]) == L * 2
    finally:
        s.stop()


def test_direct_sink_counts_clipped_samples():
    s = direct_sink("sim", samp_rate=2e9, block_len=1024)
    s.start()
    try:
        x = np.zeros(1024, np.float32)
        x[:5] = 1.2
        feed(s, x)
        assert s.clipped == 5
    finally:
        s.stop()


def test_direct_loopback_1ghz_tone():
    k = 7282                                           # 7282 cycles / 65536 at 9 GS/s = 1.0000 GHz
    f = k * 9e9 / L
    s = direct_sink("sim", channel=1, samp_rate=9e9, block_len=L)
    r = direct_source("sim", channel=1, samp_rate=5.4e9, capture_len=19200)
    s.start()
    r.start()
    try:
        feed(s, tone(k))
        x = pull(r, r.capture_len * 2)[-r.capture_len:]
        spec = np.abs(np.fft.rfft((x - x.mean()) * np.hanning(x.size)))
        peak = np.fft.rfftfreq(x.size, 1 / r.get_samp_rate())[np.argmax(spec)]
        assert peak == pytest.approx(f, abs=2 * 5.4e9 / x.size)
        starts = [(o, v) for o, key, v in r.tags if key == "burst_start"]
        assert starts == [(0, 0), (19200, 1)]
    finally:
        r.stop()
        s.stop()


# -- channel rules -------------------------------------------------------------------
def test_two_sinks_on_one_channel_are_refused():
    a = direct_sink("sim", channel=1, samp_rate=2e9)
    b = iq_sink("sim", channel=1, samp_rate=250e6, interpolation=8)
    a.start()
    try:
        with pytest.raises(ChannelConflict, match="already used"):
            b.start()
    finally:
        a.stop()


def test_above_2g5_the_partner_channel_is_refused():
    fast = direct_sink("sim", channel=1, samp_rate=9e9)
    other = direct_sink("sim", channel=2, samp_rate=9e9)
    fast.start()
    try:
        with pytest.raises(ChannelConflict, match="share one DAC.*Use channel 4"):
            other.start()
        ok = direct_sink("sim", channel=3, samp_rate=9e9)   # next DAC chip is fine
        ok.start()
        ok.stop()
    finally:
        fast.stop()


def test_iq_above_2g5_takes_the_pair_too():
    iq = iq_sink("sim", channel=2, samp_rate=1.125e9, interpolation=8)   # DAC 9 GS/s
    slow = direct_sink("sim", channel=1, samp_rate=1e9)
    iq.start()
    try:
        with pytest.raises(ChannelConflict, match="channel 2 runs above"):
            slow.start()
    finally:
        iq.stop()


def test_pair_below_2g5_is_allowed_with_warnings(caplog):
    a = direct_sink("sim", channel=1, samp_rate=2e9)
    b = iq_sink("sim", channel=2, samp_rate=250e6, interpolation=8)      # DAC 2 GS/s
    a.start()
    b.start()
    try:
        assert "not yet confirmed" in caplog.text           # Direct next to IQ
    finally:
        b.stop()
        a.stop()


def test_direct_source_needs_the_digitizer_to_itself():
    d = direct_source("sim", channel=1)
    q = iq_source("sim", channel=2)
    d.start()
    try:
        with pytest.raises(ChannelConflict, match="Direct source needs it"):
            q.start()
    finally:
        d.stop()
    q.start()                                          # free again once the Direct one stops
    q.stop()


def test_a_refused_start_leaves_nothing_open():
    a = direct_sink("sim", channel=1, samp_rate=9e9)
    b = direct_sink("sim", channel=2, samp_rate=9e9)
    a.start()
    with pytest.raises(ChannelConflict):
        b.start()
    a.stop()
    assert connection.open_count() == 0
