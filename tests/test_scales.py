from __future__ import annotations

import math

import pytest
from PIL import Image

import fluxio as fx


def test_semilogx_semilogy_loglog_and_base2_scales(tmp_path):
    xs = [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0, 128.0]
    ys_lin = list(xs)
    ys_exp = [10.0 ** (0.02 * x) for x in xs]
    ys_pow = [0.5 * (x ** 1.5) for x in xs]

    p_sx = fx.semilogx(xs, ys_lin, base=2, card_title="Semilog-X (Base 2)")
    p_sy = fx.semilogy(xs, ys_exp, base=10, card_title="Semilog-Y (Base 10)")
    p_ll = fx.loglog(xs, ys_pow, basex=10, basey=10, card_title="Log-Log")

    for ch in (p_sx, p_sy, p_ll):
        assert isinstance(ch, fx.Plot)
        assert isinstance(ch, fx.Axis2D)
        assert isinstance(ch, fx.Visual)

    c_sx = p_sx.to_spec()["cells"][0]
    assert c_sx["xscale_spec"]["type"] == "log"
    assert abs(c_sx["xscale_spec"]["base"] - 2.0) < 1e-6
    assert c_sx["yscale_spec"]["type"] == "linear"

    c_sy = p_sy.to_spec()["cells"][0]
    assert c_sy["xscale_spec"]["type"] == "linear"
    assert c_sy["yscale_spec"]["type"] == "log"
    assert abs(c_sy["yscale_spec"]["base"] - 10.0) < 1e-6

    c_ll = p_ll.to_spec()["cells"][0]
    assert c_ll["xscale_spec"]["type"] == "log"
    assert c_ll["yscale_spec"]["type"] == "log"

    # Verify visual difference between linear and log-Y PNGs
    p_lin_ref = fx.plot(xs, ys_lin, size=(420, 300), card_title="Linear")
    p_log_ref = fx.semilogy(xs, ys_lin, size=(420, 300), card_title="LogY")
    im1 = p_lin_ref.save(tmp_path / "lin.png", scale=1.0)
    im2 = p_log_ref.save(tmp_path / "logy.png", scale=1.0)
    assert im1.read_bytes() != im2.read_bytes()


def test_custom_sequence_callable_symlog_and_sqrt_scales(tmp_path):
    # 1. Sequence scale (doubling steps [1, 2, 4, 8, 16, 32])
    seq_ticks = [1, 2, 4, 8, 16, 32]
    p_seq = fx.plot(seq_ticks, [10, 18, 25, 31, 36, 40], xscale=seq_ticks, card_title="Sequence X Scale")
    spec_seq = p_seq.to_spec()["cells"][0]
    assert spec_seq["xscale_spec"]["type"] == "sequence"
    assert spec_seq["xscale_spec"]["ticks"] == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0]

    # 2. Callable scale (e.g. cube root transform)
    xs = [float(i) for i in range(1, 30)]
    ys = [x * x for x in xs]
    p_fn = fx.plot(xs, ys, yscale=lambda v: v ** (1.0 / 3.0), card_title="Callable Y Scale")
    spec_fn = p_fn.to_spec()["cells"][0]
    assert spec_fn["yscale_spec"]["type"] == "lut"
    assert len(spec_fn["yscale_spec"]["domain"]) >= 32
    assert len(spec_fn["yscale_spec"]["mapped"]) == len(spec_fn["yscale_spec"]["domain"])

    # 3. Symlog & sqrt scales in a multi-cell Figure + all exports
    fig = fx.Figure(rows=1, cols=3, title="Custom Scales Showcase", size=(960, 360))
    fig[0, 0].semilogx([1, 2, 4, 8, 16, 32, 64], [1, 2, 3, 4, 5, 6, 7], base=2, card_title="Doubling X (log2)")
    fig[0, 1].plot([-100, -10, -1, 0, 1, 10, 100], [-100, -10, -1, 0, 1, 10, 100], xscale="symlog", yscale="symlog", card_title="Symlog")
    fig[0, 2].loglog([1, 10, 100, 1000], [1, 100, 10000, 1000000], card_title="Log-Log")

    png_p = fig.save(tmp_path / "scales.png", scale=1.0)
    svg_p = fig.save(tmp_path / "scales.svg")
    html_p = fig.save(tmp_path / "scales.html")
    txt_p = fig.save(tmp_path / "scales.txt")
    with Image.open(png_p) as im:
        assert im.size == (960, 360)
    assert "Doubling X" in svg_p.read_text(encoding="utf-8")
    assert '"xscale_spec"' in html_p.read_text(encoding="utf-8")
    assert "Symlog" in txt_p.read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        fx.plot([1, 2, 3], [1, 2, 3], xscale="unknown_scale")
    with pytest.raises(ValueError):
        fx.plot([1, 2, 3], [1, 2, 3], xscale=[5, 2, 1])  # non-increasing sequence
