# gr-proteus

GNU Radio blocks for the Tabor Proteus AWT, in two sets:

| Block | Port | Path |
|---|---|---|
| **Proteus IQ Sink** | complex in | DUC: uploaded at the IQ rate, interpolated X2/X4/X8 to the DAC clock, mixed up to the centre frequency by the NCO |
| **Proteus IQ Source** | complex out | DDC: mixed down from the centre frequency, decimated by 16 |
| **Proteus Direct Sink** | float in | straight to the DAC: the sample rate is the DAC clock (up to 9 GS/s), no NCO |
| **Proteus Direct Source** | float out | straight from the 12-bit ADC, up to 5.4 GS/s, no DDC |

Use **IQ** for modulated signals around a carrier (QAM, OFDM, LTE-style work). Use
**Direct** when you want the whole bandwidth, such as a 1 GHz chirp for fine radar
range resolution, or when you build the RF waveform yourself.

All four appear in GNU Radio Companion under **Proteus**. They use
[proteus-driver](https://github.com/Tabor-Electronics/proteus-driver)
([docs](https://tabor-electronics.github.io/proteus-driver/)), the same driver as Proteus
Studio, so the command sequences are the ones proven on hardware there.

## What this version does, and doesn't

This is block-based I/O, not continuous streaming yet.

- **Sinks:** collect *Block length* samples, upload them as one segment, and the Proteus
  loops it. *Load once and loop* keeps the first block (right for test signals);
  *Reload every block* uploads each new block, with a jump and a short gap at each reload.
  Make the block a whole number of signal periods so the loop is seamless.
- **Sources:** each capture is gap-free inside, with a gap between captures while data
  is read. The first sample of every capture carries tags: `burst_start` (capture
  number) and `rx_rate` (S/s); the IQ Source also adds `rx_freq` (Hz).

Continuous streaming (needed for a live LTE link) and a TX-locked capture trigger (from
the task table) are next steps.

## Rates and limits

| | IQ | Direct |
|---|---|---|
| TX sample rate | IQ rate ≤ 2.5 GS/s | DAC clock 0.1–9 GS/s |
| TX DAC clock | IQ rate × interpolation ≤ 9 GS/s | = sample rate |
| TX full scale | \|I\|, \|Q\| = 1 | −1..+1 |
| TX block length | multiple of 32, ≥ 64 | multiple of 64, ≥ 1024 |
| TX sample size | 16-bit | by model: 16-bit (P9484M and most), 8-bit (P908x) |
| RX output rate | ADC rate ÷ 16 (2.25 GS/s → 140.625 MS/s) | ADC rate, ≤ 5.4 GS/s |
| RX channels | 1 or 2 | 1 or 2, one at a time |

Values above full scale are clipped, with a warning.

## Channel rules

The blocks check these when the flowgraph starts and refuse with a clear message:

- **One sink per TX channel.**
- **DAC pairs:** channels 1 and 2 share one DAC chip, as do 3 and 4. If either channel
  of a pair runs its DAC clock above 2.5 GS/s, the other channel is unavailable. Put a
  second fast signal on channel 3 instead.
- **One mode for the digitizer:** a Direct Source needs the digitizer to itself, so it
  can't run alongside another Proteus source on the same instrument.

Not yet confirmed on hardware, so these only give a warning: whether the two channels
of a pair must share one DAC clock, and whether one can be Direct while the other is IQ.

**Address** (all blocks): `sim` for the built-in simulator (TX channel N loops back to
RX channel N, no hardware needed), an IP address such as `192.168.1.50`, or `dll` /
`dll:<slot>` for TEPAdmin.dll. Blocks with the same address share one connection.

Changing **Centre frequency** on an IQ block while the flowgraph runs (for example from
a QT GUI range) retunes the TX NCO or the RX DDC without reloading.

## Install (Anaconda)

GNU Radio comes from conda-forge. **To use the blocks**, in an Anaconda Prompt:

```
conda create -n gnuradio -c conda-forge python=3.11 gnuradio
conda activate gnuradio
pip install "proteus-driver[lan] @ git+https://github.com/Tabor-Electronics/proteus-driver"
pip install "gr-proteus @ git+https://github.com/Tabor-Electronics/gr-proteus"
gr-proteus-install-grc
gnuradio-companion
```

The packages aren't on PyPI yet, so a plain `pip install proteus-driver` doesn't work yet.
Publishing there (and then on conda-forge) is planned; these commands will get shorter then.

**To change the code** (or run the tests), clone the repositories side by side instead:

```
conda create -n gnuradio -c conda-forge python=3.11 gnuradio
conda activate gnuradio
cd C:\Users\<you>\PycharmProjects
git clone https://github.com/Tabor-Electronics/proteus-driver.git
pip install -e proteus-driver[lan]
pip install -e gr-proteus[dev]
gr-proteus-install-grc
gnuradio-companion
```

After `git pull` in a cloned repo, nothing needs reinstalling: editable installs (`-e`) run
the code in place. The one exception is a change of version number in `pyproject.toml`: then run
`pip install -e .` in that repo again so pip sees the new version.

`gr-proteus-install-grc` copies the block files to `~/.grc_gnuradio`, where GNU Radio
Companion looks for extra blocks. Run it again after updating this repo.

## Try it

Simulator first, then hardware with TX1 cabled to RX1 (use an attenuator):

```
python examples/loopback_tone.py                       # IQ: 4.98 MHz above 1 GHz
python examples/loopback_tone.py --mode direct         # Direct: 1 GHz at 9 GS/s
python examples/loopback_tone.py --address 192.168.1.50 --mode direct
```

Each prints where the peak lands in the captured spectrum.

In GNU Radio Companion: *Signal Source* → *Proteus IQ Sink* (complex) or *Proteus Direct
Sink* (float), and the matching Source → *QT GUI Frequency Sink*.

### IQ up/down-conversion test

`examples/iq_updown_test.py` checks the whole IQ chain, TX1 (DUC) → cable → RX1 (DDC), with
nine loopback cases and prints PASS/FAIL for each:

| Case | What it checks |
|---|---|
| `tone_pos`, `tone_neg` | a tone above and below the carrier lands on the right side |
| `tone_edge` | a tone at +45 MHz, near the edge of the 140.625 MS/s RX band |
| `two_tone` | +10 MHz and −25 MHz, 6 dB apart: orientation, relative level, image |
| `rx_detuned` | RX tuned 8 MHz above TX: the +5 MHz tone lands at −3 MHz |
| `interp_x4`, `interp_x2` | the DUC at x4 (DAC 4.5 GS/s) and x2 (DAC 2.25 GS/s) |
| `tx_retune`, `rx_retune` | moving the TX NCO / RX DDC while the flowgraph runs |

A tone at baseband offset *f* comes out at *f* + (TX centre − RX centre); each case checks
the tone is there (within 10 kHz), at the right relative level (±1.5 dB), and that its image
at −*f* is at least 30 dB down. LO leakage and the worst spur are reported for information.

```
python examples/iq_updown_test.py                          # simulator
python examples/iq_updown_test.py --address 192.168.1.50   # hardware: TX1 -> RX1, attenuator
python examples/iq_updown_test.py --cf 2.2e9 --only two_tone,rx_retune --plot
python examples/iq_updown_test.py --list
```

Exit code 0 means every case passed. `--plot` saves the spectra as a PNG (needs matplotlib).

`examples/iq_updown_demo.grc` is the interactive version for GNU Radio Companion: the
two-tone signal on TX1, RX1 shown as spectrum, waterfall and I/Q (with the capture tags),
and sliders for the TX and RX centre frequencies. Set the address with the *Proteus address*
parameter, or run the generated script with `-a 192.168.1.50`.

`examples/iq_updown_demo_40mhz.grc` is a faster version for a 40 MHz bandwidth: a short TX
block (8192 samples at 562.5 MS/s, x8 = 4.5 GS/s DAC) and short RX captures (12288 samples,
about 5x less to read each time), with the RX low-pass filtered and decimated by 3 for
display (46.875 MS/s). The RX rate itself stays at 140.625 MS/s: the DDC runs from a
2.25 GS/s ADC clock with a fixed decimation of 16. Each capture still costs a few SCPI
commands and a read, so below a few thousand samples shorter captures stop helping; gap-free
updates need continuous streaming.

## Tests

```
pytest
```

Unit tests use a small stand-in for GNU Radio and the Proteus simulator, so they run
anywhere. `test_real_gnuradio.py` runs the loopback example in both modes under real
GNU Radio, and is skipped when GNU Radio isn't installed.

## Licence

MIT — see [LICENSE](LICENSE).
