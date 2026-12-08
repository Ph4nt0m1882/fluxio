from __future__ import annotations

import math
import random

import pytest
from PIL import Image

import fluxio as fx


def test_spectrum_magnitude_phase_and_angle(tmp_path):
    fs = 1024.0
    n = 512
    # Pure delayed cosine pulse so phase has a clean linear slope
    sig = [
        math.cos(2.0 * math.pi * 128.0 * ((i - 12) / fs))
        + 0.45 * math.cos(2.0 * math.pi * 320.0 * ((i - 12) / fs))
        for i in range(n)
    ]

    m = fx.magnitude_spectrum(sig, fs=fs, peaks=2, card_title="Magnitude")
    p = fx.phase_spectrum(sig, fs=fs, units="rad", card_title="Phase (Unwrapped)")
    a = fx.angle_spectrum(sig, fs=fs, units="deg", card_title="Angle (Wrapped)")

    for chart in (m, p, a):
        assert isinstance(chart, fx.Spectrum)
        assert isinstance(chart, fx.Axis2D)
        assert isinstance(chart, fx.Visual)

    mspec = m.to_spec()["cells"][0]
    assert mspec["kind"] == "spectrum"
    assert mspec["mode"] == "magnitude"
    sr_m = mspec["series"][0]
    best_i = max(range(len(sr_m["values"])), key=lambda k: sr_m["values"][k])
    assert abs(sr_m["freqs"][best_i] - 128.0) <= 4.0
    assert any(abs(pk["freq"] - 320.0) <= 6.0 for pk in sr_m["peaks"])

    # Unwrapped phase span should exceed wrapped [-pi, pi]
    pspec = p.to_spec()["cells"][0]
    pvals = pspec["series"][0]["values"]
    assert max(pvals) - min(pvals) > 2.0 * math.pi

    # Wrapped angle in degrees must stay strictly inside [-180, 180]
    aspec = a.to_spec()["cells"][0]
    avals = aspec["series"][0]["values"]
    assert all(-180.01 <= v <= 180.01 for v in avals)

    fig = fx.Figure(rows=1, cols=3, title="FFT Spectra", size=(960, 360))
    fig[0, 0].magnitude_spectrum(sig, fs=fs, scale="dB", card_title="Mag (dB)")
    fig[0, 1].phase_spectrum(sig, fs=fs, card_title="Phase")
    fig[0, 2].angle_spectrum(sig, fs=fs, card_title="Angle")

    png_p = fig.save(tmp_path / "spectrum.png", scale=1.0)
    svg_p = fig.save(tmp_path / "spectrum.svg")
    html_p = fig.save(tmp_path / "spectrum.html")
    txt_p = fig.save(tmp_path / "spectrum.txt")
    with Image.open(png_p) as im:
        assert im.size == (960, 360)
    assert "Mag (dB)" in svg_p.read_text(encoding="utf-8")
    assert '"spectrum"' in html_p.read_text(encoding="utf-8")
    assert "Phase" in txt_p.read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        fx.Spectrum(sig, mode="invalid")
    with pytest.raises(ValueError):
        fx.angle_spectrum(sig, units="turns")


def test_cross_spectrum_csd_and_cohere(tmp_path):
    rng = random.Random(7)
    fs = 2048.0
    n = 4096
    # Shared coherent tone at 320 Hz (+ 45 deg phase shift in y), independent noise elsewhere
    x = []
    y = []
    for i in range(n):
        t = i / fs
        shared_x = math.sin(2.0 * math.pi * 320.0 * t)
        shared_y = 0.8 * math.sin(2.0 * math.pi * 320.0 * t + math.pi / 4.0)
        x.append(shared_x + rng.gauss(0.0, 0.25))
        y.append(shared_y + rng.gauss(0.0, 0.25))

    c_csd = fx.csd(x, y, fs=fs, nfft=256, card_title="CSD")
    c_coh = fx.cohere(x, y, fs=fs, nfft=256, card_title="Coherence")

    for ch in (c_csd, c_coh):
        assert isinstance(ch, fx.CrossSpectrum)
        assert isinstance(ch, fx.Axis2D)
        assert isinstance(ch, fx.Visual)

    csd_cell = c_csd.to_spec()["cells"][0]
    coh_cell = c_coh.to_spec()["cells"][0]
    assert csd_cell["kind"] == "cross_spectrum" and csd_cell["mode"] == "csd"
    assert coh_cell["kind"] == "cross_spectrum" and coh_cell["mode"] == "cohere"

    # Strongest CSD peak at 320 Hz
    sr_csd = csd_cell["series"][0]
    bi_csd = max(range(len(sr_csd["values"])), key=lambda k: sr_csd["values"][k])
    assert abs(sr_csd["freqs"][bi_csd] - 320.0) <= 10.0

    # Coherence near 1.0 at 320 Hz and strictly in [0, 1] everywhere
    sr_coh = coh_cell["series"][0]
    assert all(0.0 <= v <= 1.0 for v in sr_coh["values"])
    bi_coh = min(range(len(sr_coh["freqs"])), key=lambda k: abs(sr_coh["freqs"][k] - 320.0))
    assert sr_coh["values"][bi_coh] > 0.85
    # Independent noise at 800 Hz has much lower coherence
    bi_noise = min(range(len(sr_coh["freqs"])), key=lambda k: abs(sr_coh["freqs"][k] - 800.0))
    assert sr_coh["values"][bi_noise] < 0.45

    fig = fx.Figure(rows=1, cols=2, title="Cross Spectral Analysis", size=(840, 400))
    fig[0, 0].csd(x, y, fs=fs, nfft=256, fmax=900.0, card_title="Welch CSD")
    c1 = fig[0, 1].cohere(x, y, fs=fs, nfft=256, fmax=900.0, card_title="Coherence")
    c1.threshold(y=0.7, label="High Coherence", color="#10b981")

    png_p = fig.save(tmp_path / "csd.png", scale=1.0)
    svg_p = fig.save(tmp_path / "csd.svg")
    html_p = fig.save(tmp_path / "csd.html")
    txt_p = fig.save(tmp_path / "csd.txt")
    with Image.open(png_p) as im:
        assert im.size == (840, 400)
    assert "Coherence" in svg_p.read_text(encoding="utf-8")
    assert '"cross_spectrum"' in html_p.read_text(encoding="utf-8")
    assert "Welch CSD" in txt_p.read_text(encoding="utf-8")


def test_correlogram_acorr_xcorr_and_dynamic_gif(tmp_path):
    rng = random.Random(11)
    n = 240
    # Periodic signal (period = 16 samples) + slight noise for acorr
    sig_per = [math.sin(2.0 * math.pi * i / 16.0) + rng.gauss(0.0, 0.15) for i in range(n)]

    # Delayed pulse/noise for xcorr: x is delayed by +9 samples relative to y
    base = [rng.gauss(0.0, 1.0) for _ in range(n + 20)]
    y_ref = base[:n]
    x_delayed = [0.0] * 9 + base[: n - 9]

    ac = fx.acorr(sig_per, maxlags=36, card_title="Autocorrelation")
    xc = fx.xcorr(x_delayed, y_ref, maxlags=25, card_title="Cross-Correlation")

    for ch in (ac, xc):
        assert isinstance(ch, fx.Correlogram)
        assert isinstance(ch, fx.Axis2D)
        assert isinstance(ch, fx.Visual)

    ac_cell = ac.to_spec()["cells"][0]
    xc_cell = xc.to_spec()["cells"][0]
    assert ac_cell["kind"] == "correlogram" and ac_cell["mode"] == "acorr"
    assert xc_cell["kind"] == "correlogram" and xc_cell["mode"] == "xcorr"

    # Autocorrelation at lag 0 must be 1.0, and detected periodic peak must be at lag 16
    zero_idx = ac_cell["lags"].index(0)
    assert abs(ac_cell["values"][zero_idx] - 1.0) < 1e-4
    assert ac_cell["peak_lag"] == 16
    assert ac_cell["conf_bound"] is not None and ac_cell["conf_bound"] > 0.0

    # Cross-correlation must pin down exact delay lag = +9
    assert xc_cell["peak_lag"] == 9
    assert xc_cell["peak_val"] > 0.7

    fig = fx.Figure(rows=1, cols=2, title="Correlograms", size=(840, 400))
    fig[0, 0].acorr(sig_per, maxlags=36, card_title="Autocorrelation")
    fig[0, 1].xcorr(x_delayed, y_ref, maxlags=25, bar_style="bar", card_title="Cross-Correlation (Bars)")

    png_p = fig.save(tmp_path / "corr.png", scale=1.0)
    svg_p = fig.save(tmp_path / "corr.svg")
    html_p = fig.save(tmp_path / "corr.html")
    txt_p = fig.save(tmp_path / "corr.txt")
    with Image.open(png_p) as im:
        assert im.size == (840, 400)
    assert "Autocorrelation" in svg_p.read_text(encoding="utf-8")
    assert '"correlogram"' in html_p.read_text(encoding="utf-8")
    assert "Cross-Correlation" in txt_p.read_text(encoding="utf-8")

    # Dynamic callable GIF test
    def shifting_pair(t: float):
        shift = int(round(4 + 6 * math.sin(2.0 * math.pi * t)))
        sx = [0.0] * max(0, shift) + y_ref[: n - max(0, shift)]
        return (sx, y_ref)

    dyn = fx.xcorr(shifting_pair, maxlags=20, size=(420, 260), card_title="Dynamic Delay")
    gif_p = dyn.save(tmp_path / "live_xcorr.gif", duration=0.4, fps=5)
    assert gif_p.exists() and gif_p.stat().st_size > 1000
