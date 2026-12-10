import numpy as np
import pytest

from gr_proteus import connection, iq_sink, iq_source
from gr_proteus.iq_sink import legal_block_len
from gr_proteus.iq_source import legal_capture_len

FS = 1.125e9          # TX IQ rate (X8 -> 9 GS/s DAC)
L = 65536


def tone(k, n=L, amp=0.8):
    """k whole cycles in n samples, so the looped segment is seamless."""
    return (amp * np.exp(2j * np.pi * k * np.arange(n) / n)).astype(np.complex64)


def feed(blk, x, chunk=4096):
    for i in range(0, x.size, chunk):
        part = x[i:i + chunk]
        used = 0
        while used < part.size:
            used += blk.run_work([part[used:]], [])


def pull(blk, n, chunk=1000):
    out, got = np.zeros(n, np.complex64), 0
    while got < n:
        buf = np.zeros(min(chunk, n - got), np.complex64)
        k = blk.run_work([], [buf])
        out[got:got + k] = buf[:k]
        got += k
    return out


def peak_hz(x, rate):
    spec = np.abs(np.fft.fftshift(np.fft.fft(x * np.hanning(x.size))))
    f = np.fft.fftshift(np.fft.fftfreq(x.size, 1 / rate))
    return f[np.argmax(spec)]


@pytest.fixture(autouse=True)
def _no_leaks():
    yield
    assert connection.open_count() == 0, "a block left a connection open"


def state(blk, ch, key):
    return blk._inst.t.state.get((ch, key))


# -- lengths and validation ------------------------------------------------------
def test_legal_lengths():
    assert legal_block_len(65536) == 65536
    assert legal_block_len(1000) == 1024
    assert legal_block_len(1) == 64
    assert legal_capture_len(65536) == 65568          # 2 words per sample, multiple of 96 words
    assert legal_capture_len(65568) * 2 % 96 == 0
    assert legal_capture_len(10) == 480
    with pytest.raises(ValueError):
        legal_block_len(20_000_000)


@pytest.mark.parametrize("kw, msg", [
    ({"samp_rate": 3e9, "interpolation": 2}, "2.5 GS/s"),
    ({"samp_rate": 2.5e9, "interpolation": 8}, "9 GS/s"),
    ({"interpolation": 3}, "interpolation"),
    ({"mode": "stream"}, "mode"),
    ({"channel": 0}, "channel"),
])
def test_sink_rejects_bad_settings(kw, msg):
    with pytest.raises(ValueError, match=msg):
        iq_sink(**kw)


def test_source_rejects_bad_settings():
    with pytest.raises(ValueError):
        iq_source(channel=3)
    with pytest.raises(ValueError):
        iq_source(rx_range="HUGE")


# -- sink --------------------------------------------------------------------------
def test_sink_uploads_one_block_through_the_duc():
    s = iq_sink("sim", channel=1, center_freq=2.2e9, samp_rate=FS, interpolation=8, block_len=L)
    s.start()
    try:
        feed(s, tone(290)[: L - 1])
        assert s.blocks_played == 0                    # not a full block yet
        feed(s, tone(290)[:1])
        assert s.blocks_played == 1
        assert state(s, 1, ":SOUR:MODE") == "DUC"
        assert state(s, 1, ":SOUR:INT") == "X8"
        assert float(state(s, 1, ":FREQ:RAST")) == pytest.approx(9e9)
        assert float(state(s, 1, ":SOUR:NCO:CFR1")) == pytest.approx(2.2e9)
        assert len(s._inst.t.segments[1]) == L * 2 * 2      # I,Q words of 2 bytes
    finally:
        s.stop()


def test_sink_once_keeps_the_first_block_and_drops_the_rest():
    s = iq_sink("sim", samp_rate=FS, block_len=1024, mode="once")
    s.start()
    try:
        feed(s, tone(5, 4096), chunk=300)
        assert s.blocks_played == 1
    finally:
        s.stop()


def test_sink_update_reloads_every_block():
    s = iq_sink("sim", samp_rate=FS, block_len=1024, mode="update")
    s.start()
    try:
        feed(s, tone(5, 4096), chunk=300)
        assert s.blocks_played == 4
    finally:
        s.stop()


def test_sink_counts_clipped_samples():
    s = iq_sink("sim", samp_rate=FS, block_len=64)
    s.start()
    try:
        x = np.full(64, 0.5 + 0.5j, np.complex64)
        x[:3] = 1.5
        feed(s, x)
        assert s.clipped == 3
    finally:
        s.stop()


def test_sink_turns_output_off_at_stop():
    s = iq_sink("sim", samp_rate=FS, block_len=64)
    s.start()
    feed(s, tone(1, 64))
    t = s._inst.t
    s.stop()
    assert t.state.get((1, ":OUTP")) == "OFF"


# -- source and loopback ---------------------------------------------------------
def test_loopback_sink_to_source_shares_one_connection():
    k = 290                                            # 290 cycles / 65536 at 1.125 GS/s
    f_tone = k * FS / L                                # ~4.98 MHz
    s = iq_sink("sim", channel=1, center_freq=1e9, samp_rate=FS, block_len=L)
    r = iq_source("sim", channel=1, center_freq=1e9, adc_rate=2.25e9, capture_len=8192)
    s.start()
    r.start()
    try:
        assert connection.open_count() == 1
        feed(s, tone(k))
        assert r.get_samp_rate() == pytest.approx(140.625e6)
        x = pull(r, r.capture_len)
        assert peak_hz(x, r.get_samp_rate()) == pytest.approx(f_tone, abs=2 * 140.625e6 / x.size)

        s.set_center_freq(1.010e9)                     # retune TX NCO: tone moves +10 MHz
        x = pull(r, r.capture_len)
        assert peak_hz(x, r.get_samp_rate()) == pytest.approx(f_tone + 10e6, abs=40e3)

        r.set_center_freq(1.020e9)                     # retune DDC: tone moves -10 MHz
        x = pull(r, r.capture_len)
        assert peak_hz(x, r.get_samp_rate()) == pytest.approx(f_tone - 10e6, abs=40e3)
    finally:
        r.stop()
        s.stop()


def test_source_tags_every_capture_start():
    r = iq_source("sim", capture_len=480)
    r.start()
    try:
        pull(r, 480 * 3 + 10, chunk=100)              # small output buffers split captures
        starts = [(off, v) for off, key, v in r.tags if key == "burst_start"]
        assert starts == [(0, 0), (480, 1), (960, 2), (1440, 3)]
        rates = {v for off, key, v in r.tags if key == "rx_rate"}
        assert rates == {140.625e6}
        assert {v for _, key, v in r.tags if key == "rx_freq"} == {1e9}
    finally:
        r.stop()


def test_connection_is_reference_counted():
    a = connection.acquire("SIM")
    b = connection.acquire("sim")
    assert a is b and connection.open_count() == 1
    connection.release("sim")
    assert connection.open_count() == 1
    connection.release("sim")
    assert connection.open_count() == 0
