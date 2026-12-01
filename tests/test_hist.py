"""Tests for 1D `fx.Hist` / `fx.hist` / `fig.hist` (`Visual` -> `Axis2D` -> `Hist`)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx


def _normal_like(n: int = 200, mu: float = 0.0, sigma: float = 1.0, phase: int = 0) -> list[float]:
    out: list[float] = []
    for i in range(n):
        # Deterministic Box-Muller-like quasi-random sequence in (0, 1)
        u1 = ((i * 0.61803398875 + 0.137 * (phase + 1)) % 1.0) * 0.998 + 0.001
        u2 = ((i * 0.38196601125 + 0.293 * (phase + 1)) % 1.0)
        z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
        out.append(round(mu + sigma * z, 5))
    return out


def test_hist_hierarchy_binning_and_strictly_2d():
    data = _normal_like(240, mu=50.0, sigma=12.0)
    h = fx.Hist(data, bins="auto", kde=True, label="Latency (ms)", title="API Latency")
    assert isinstance(h, fx.Hist)
    assert isinstance(h, fx.Axis2D)
    assert isinstance(h, fx.Visual)
    assert not isinstance(h, fx.Field2D)

    spec = h.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "hist"
    assert "allow_3d" not in cell  # Strictly 1D/2D Axis2D chart
    assert cell["histtype"] == "bar"
    assert cell["orientation"] == "v"
    assert len(cell["series"]) == 1
    sr = cell["series"][0]
    assert len(sr["edges"]) >= 7
    assert len(sr["values"]) == len(sr["edges"]) - 1
    assert sum(sr["values"]) == pytest.approx(240.0)
    # Smooth KDE curve generated and scaled to count * bin_width!
    assert len(sr["kde_x"]) >= 40
    assert len(sr["kde_x"]) == len(sr["kde_y"])
    assert max(sr["kde_y"]) > 5.0


def test_hist_stats_weights_cumulative_and_explicit_edges():
    xs = [1.0, 2.0, 2.5, 4.0, 8.0]
    ws = [2.0, 1.0, 3.0, 4.0, 10.0]
    edges = [0.0, 3.0, 6.0, 10.0]

    # Weighted counts: [0,3)->2+1+3=6, [3,6)->4, [6,10]->10
    hw = fx.hist(xs, bins=edges, weights=ws)
    vw = hw.to_spec()["cells"][0]["series"][0]["values"]
    assert vw == pytest.approx([6.0, 4.0, 10.0])

    # Percent normalization sums to 100
    hp = fx.Hist(xs, bins=edges, weights=ws, stat="percent")
    vp = hp.to_spec()["cells"][0]["series"][0]["values"]
    assert vp == pytest.approx([30.0, 20.0, 50.0])

    # Density integral sum(v_i * dx_i) == 1.0
    hd = fx.Hist(xs, bins=edges, weights=ws, density=True, kde=True)
    sd = hd.to_spec()["cells"][0]["series"][0]
    integral = sum(v * (edges[i + 1] - edges[i]) for i, v in enumerate(sd["values"]))
    assert integral == pytest.approx(1.0)

    # Cumulative ascending & reverse (-1 survival)
    hc_up = fx.Hist(xs, bins=edges, weights=ws, stat="percent", cumulative=True)
    assert hc_up.to_spec()["cells"][0]["series"][0]["values"] == pytest.approx([30.0, 50.0, 100.0])

    hc_rev = fx.Hist(xs, bins=edges, weights=ws, stat="percent", cumulative=-1)
    assert hc_rev.to_spec()["cells"][0]["series"][0]["values"] == pytest.approx([100.0, 70.0, 50.0])


def test_hist_multiseries_dict_histtypes_and_shared_edges():
    d_a = _normal_like(150, mu=-1.0, sigma=0.8, phase=1)
    d_b = _normal_like(150, mu=+1.2, sigma=1.0, phase=2)

    for htype in ("bar", "stepfilled", "step", "stack", "dodge"):
        h = fx.Hist({"Model A": d_a, "Model B": d_b}, bins=14, histtype=htype, kde=True)
        c = h.to_spec()["cells"][0]
        assert len(c["series"]) == 2
        # Multi-series distributions share synchronized bin edges for clean stacking/dodging
        assert c["series"][0]["edges"] == c["series"][1]["edges"]

    with pytest.raises(ValueError, match="histtype"):
        fx.Hist(d_a, histtype="unknown")


def test_hist_horizontal_thresholds_exports_and_tui(tmp_path: Path):
    d1 = _normal_like(220, mu=42.0, sigma=9.0, phase=0)
    d2 = _normal_like(220, mu=64.0, sigma=11.0, phase=3)

    fig = fx.Figure(rows=1, cols=2, title="1D Histograms — Overlaid KDE & Horizontal Stack", size=(900, 400))
    fig[0, 0].hist(
        {"v1 Baseline": d1, "v2 Turbo": d2},
        bins=16,
        histtype="stepfilled",
        kde=True,
        color=["#38bdf8", "#f97316"],
        card_title="Overlaid stepfilled + KDE",
        xlabel="Latency (ms)",
    ).threshold(x=75.0, label="p95 SLO", color="#ef4444")

    fig[0, 1].hist(
        {"CPU": d1, "GPU": d2},
        bins=14,
        histtype="stack",
        orientation="h",
        color=["#22c55e", "#a855f7"],
        card_title="Horizontal Stacked Histogram",
        xlabel="Requests",
        ylabel="Latency (ms)",
    )

    p_png = tmp_path / "hist.png"
    p_svg = tmp_path / "hist.svg"
    p_html = tmp_path / "hist.html"
    p_txt = tmp_path / "hist.txt"

    fig.save(p_png)
    fig.save(p_svg)
    fig.save(p_html)
    fig.save(p_txt)

    assert Image.open(p_png).size == (1800, 800)
    svg_txt = p_svg.read_text(encoding="utf-8")
    assert "Overlaid stepfilled" in svg_txt
    assert "p95 SLO" in svg_txt
    html_txt = p_html.read_text(encoding="utf-8")
    assert '"kind": "hist"' in html_txt or '"kind":"hist"' in html_txt
    txt_out = fig.to_text(ansi=False, width=84)
    assert "Overlaid stepfilled" in txt_out
    assert "Horizontal Stacked" in txt_out


def test_hist_live_callable_and_generator():
    def clt_samples(t: float) -> list[float]:
        shift = math.sin(t * 2.0) * 1.5
        return _normal_like(120, mu=shift, sigma=1.0)

    h_live = fx.Hist(clt_samples, bins=12, range=(-5.0, 5.0), kde=True, color="#38bdf8")
    spec = h_live.to_spec(bake_duration=1.0)
    c = spec["cells"][0]
    assert c["dynamic"] is True
    assert len(c["series"][0]["frames"]) > 5

    def gen_samples():
        for k in range(4):
            yield _normal_like(80, mu=k * 0.5, sigma=0.9, phase=k)

    h_gen = fx.Hist(gen_samples(), bins=10)
    assert h_gen.to_spec()["cells"][0]["dynamic"] is True
