"""AI-optimized documentation, visual gallery & thumbnail generator (`python -m fluxio.ai_docs`)."""

from __future__ import annotations
import argparse
import inspect
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from PIL import Image

_ASSETS_DIR = Path(__file__).parent / "_assets"
_REPO_ROOT = Path(__file__).resolve().parents[2]
_DOCS_DIR = _REPO_ROOT / "docs"

_STUB_HEADER = '''"""Auto-generated condensed PEP 484 type stub for Fluxio (token-optimized for LLMs & IDEs)."""

from __future__ import annotations
from collections.abc import Callable, Iterator, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any

NumberSource = int | float | Callable[[float], int | float] | Iterator[int | float]
'''


@dataclass(frozen=True)
class GalleryEntry:
    slug: str
    title: str
    family: str
    category: str
    accent_class: str
    summary: str
    builder: Callable[[], Any]


def _build_number_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(rows=1, cols=2, title="Number — Classic & Reverse", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#1e1b4b"], angle=135),
        radius=20,
        accent_width=7.5,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").number(
        42.5, unit="°C", precision=1, label="SoC Temp", description="Classic translucent"
    )
    fig[0, 1].style(variant="reverse", accent="#059669", accent_side="right").number(
        99.95, unit="%", precision=2, label="Uptime", description="Reverse solid accent"
    )
    return fig


def _build_plot_thumb() -> Any:
    import fluxio as fx

    xs = [round(i * 0.25, 2) for i in range(29)]
    y1 = [75.0 * math.exp(-0.22 * x) + 20.0 for x in xs]
    y2 = [75.0 * math.exp(-0.22 * x) + 20.0 + 9.0 * math.sin(x * 2.4) for x in xs]

    fig = fx.Figure(rows=1, cols=2, title="Plot & stackplot — Curves & Grafana Stacked Area", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").plot(
        xs,
        y1,
        label="Model",
        color="#38bdf8",
        card_title="Curves + fill_between (±σ)",
        xlabel="Time (s)",
    ).fill_between(
        xs,
        [v - 8.5 for v in y1],
        [v + 8.5 for v in y1],
        color="#38bdf8",
        alpha=0.22,
    ).plot(
        xs,
        y2,
        label="Sensor",
        color="#f97316",
        linestyle="dashed",
        marker="circle",
        fill_alpha=0.0,
    )

    sx = [0, 1, 2, 3, 4, 5]
    fig[0, 1].style(accent="#22c55e", accent_side="right").stackplot(
        {
            "Weights": [16, 16, 16, 16, 16, 16],
            "KV": [4, 11, 20, 30, 38, 44],
            "Act": [6, 9, 12, 11, 14, 12],
        },
        x=sx,
        color=["#38bdf8", "#22c55e", "#a855f7"],
        unit=" GB",
        card_title="Stacked Area (VRAM)",
        xlabel="Step (k)",
        ylim=(0, 90, 25),
    ).threshold(y=80, label="80G", color="#ef4444")
    return fig


def _build_scatter_thumb() -> Any:
    import fluxio as fx

    shapes_6 = ["circle", "diamond", "plus", "cross", "triangle", "square"]
    colors_6 = ["#38bdf8", "#06b6d4", "#d946ef", "#eab308", "#22c55e", "#ef4444"]
    xs = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0] + [1.8, 1.8] + [3.5] * 4 + [5.2] * 6
    ys = [4.7] * 6 + [2.0, 2.0] + [2.0] * 4 + [2.0] * 6
    ss = [13.0] * 6 + [21.0, 21.0] + [23.0] * 4 + [25.0] * 6
    cs = (
        list(colors_6)
        + ["#38bdf8", "#f97316"]
        + ["#38bdf8", "#06b6d4", "#22c55e", "#ef4444"]
        + list(colors_6)
    )
    ms = (
        list(shapes_6)
        + ["circle", "diamond"]
        + ["circle", "diamond", "triangle", "square"]
        + list(shapes_6)
    )
    sc = fx.Scatter(
        xs,
        ys,
        s=ss,
        color=cs,
        marker=ms,
        label="6 Shapes & Fused Clusters (2, 4 & 6 slices)",
        xlabel="X",
        ylabel="Y",
        xlim=(0, 7, 1),
        ylim=(0, 6.2, 2),
        title="Scatter — Variable Shapes & Radial Overlap Fusion",
        size=(760, 428),
    )
    sc.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        accent="#a855f7",
        accent_side="left",
        radius=20,
    )
    return sc


def _build_bar_thumb() -> Any:
    import fluxio as fx

    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")
    ic_mis = fx.Icon.brand("mistral", badge="#ffffff", symbol="▲")

    fig = fx.Figure(rows=1, cols=2, title="Bar & barh — Brand Logos, Percent & Thresholds", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").bar(
        ["Gemini", "Claude", "GPT", "Mistral"],
        [92.6, 89.4, 88.1, 84.5],
        color=["#38bdf8", "#f97316", "#10a37f", "#a855f7"],
        icon=[ic_gem, ic_cla, ic_gpt, ic_mis],
        track=100,
        gradient=True,
        show_values=True,
        unit="%",
        precision=1,
        card_title="AI Benchmark + Logos",
        ylim=(0, 122, 25),
    ).threshold(y=90.0, label="SOTA", color="#ef4444")

    fig[0, 1].style(accent="#f97316", accent_side="right").barh(
        ["Paris", "Lyon", "Lille"],
        [64, 45, 58],
        label="Burger",
        color="#f97316",
        mode="percent",
        card_title="Horizontal 100%",
    ).barh(
        ["Paris", "Lyon", "Lille"],
        [36, 55, 42],
        label="Pizza",
        color="#ef4444",
    )
    return fig


def _build_stem_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(rows=1, cols=2, title="Stem — Impulse Signals & Signed SHAP Lollipops", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    ns = list(range(11))
    imp = [math.exp(-0.18 * n) * math.cos(0.95 * n) for n in ns]
    fig[0, 0].style(accent="#38bdf8", accent_side="left").stem(
        ns,
        imp,
        color=("#38bdf8", "#f97316"),
        marker="circle",
        s=6.5,
        card_title="Impulse Response h[n]",
        xlabel="n",
        ylim=(-1.0, 1.25, 0.5),
    )
    fig[0, 1].style(accent="#22c55e", accent_side="right").stem(
        {"ctx_len": 0.46, "top_p": 0.28, "dropout": -0.19, "temp": -0.37},
        orientation="h",
        color="signed",
        sort="desc",
        marker="diamond",
        s=7.5,
        show_values=True,
        precision=2,
        card_title="SHAP Attribution (h)",
        xlim=(-0.75, 0.75, 0.25),
    )
    return fig


def _build_step_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(rows=1, cols=2, title="Step & stairs — Schedules & Binned Steps", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").step(
        [0, 10, 20, 30, 40],
        [0.98, 0.54, 0.28, 0.14, 0.06],
        where="post",
        fill=True,
        riser_style="dashed",
        marker="circle",
        s=6.5,
        label="StepLR",
        card_title="Step Schedule (post)",
        xlabel="Epoch",
        xlim=(-2, 42, 10),
        ylim=(0, 1.18, 0.25),
    ).step(
        [2, 14, 26, 38],
        [0.84, 0.62, 0.42, 0.22],
        where="post",
        riser_style="none",
        marker="circle",
        s=7.0,
        color="#a855f7",
        label="Piecewise Jumps",
    )
    fig[0, 1].style(accent="#f97316", accent_side="right").stairs(
        [14.0, 38.0, 52.0, 29.0, 11.0],
        [0.0, 15.0, 35.0, 65.0, 95.0, 130.0],
        fill=True,
        fill_alpha=0.25,
        color="#f97316",
        label="p99 Bins",
        card_title="Interval Stairs (edges)",
        xlabel="Latency (ms)",
        ylim=(0, 62, 15),
    ).threshold(y=45.0, label="SLO", color="#ef4444")
    return fig


def _build_hist_thumb() -> Any:
    import random
    import fluxio as fx

    rng = random.Random(42)
    d1 = [rng.gauss(62.0, 9.5) for _ in range(360)]
    d2 = [rng.gauss(38.0, 6.8) for _ in range(360)]

    fig = fx.Figure(rows=1, cols=2, title="Hist — Overlaid KDE & Stacked Distributions", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").hist(
        {"Baseline": d1, "Flash": d2},
        bins=16,
        histtype="stepfilled",
        kde=True,
        color=["#f97316", "#38bdf8"],
        card_title="stepfilled + Gaussian KDE",
        xlabel="Latency (ms)",
    ).threshold(x=82.0, label="SLO", color="#ef4444")

    fig[0, 1].style(accent="#22c55e", accent_side="right").hist(
        {"Flash": d2, "Baseline": d1},
        bins=14,
        histtype="stack",
        stat="percent",
        color=["#22c55e", "#a855f7"],
        card_title="Stacked Percent (%)",
        xlabel="Latency (ms)",
    )
    return fig


def _build_hist2d_thumb() -> Any:
    import fluxio as fx

    xs: list[float] = []
    ys: list[float] = []
    for i in range(380):
        a = i * 2.399963229728653
        r = math.sqrt(((i % 95) + 0.5) / 95.0) * 1.45
        if i % 3 == 0:
            xs.append(-1.4 + r * math.cos(a))
            ys.append(-1.0 + r * math.sin(a) * 0.85)
        else:
            xs.append(1.5 + r * math.cos(a) * 1.1)
            ys.append(1.2 + r * math.sin(a))

    fig = fx.Figure(rows=1, cols=2, title="Hist2D — 2D Top-Down & 3D Extruded Prisms", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").hist2d(
        xs,
        ys,
        bins=(15, 13),
        cmap="viridis",
        card_title="2D Orthographic (Default)",
        xlabel="Latent X",
        ylabel="Latent Y",
    )
    fig[0, 1].style(accent="#f97316", accent_side="right").hist2d(
        xs,
        ys,
        bins=(15, 13),
        cmap="plasma",
        view="3d",
        elev=36,
        azim=-52,
        card_title="3D Desynchronized Prisms",
        xlabel="Latent X",
        ylabel="Latent Y",
        zlabel="Count",
    )
    return fig


def _build_hexbin_thumb() -> Any:
    import random
    import fluxio as fx

    rng = random.Random(42)
    xs: list[float] = []
    ys: list[float] = []
    for i in range(520):
        if i % 3 == 0:
            xs.append(rng.gauss(-1.35, 0.78))
            ys.append(rng.gauss(-0.95, 0.74))
        else:
            xs.append(rng.gauss(1.30, 0.88))
            ys.append(rng.gauss(1.05, 0.82))

    ic_py = fx.Icon.brand("python", badge="#ffffff", symbol="P")
    ic_nv = fx.Icon.brand("nvidia", badge="#ffffff", symbol="N")

    fig = fx.Figure(rows=1, cols=2, title="Hexbin — Flush Borders, Icons & 3D Basalt Columns", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    hb0 = fig[0, 0].style(accent="#38bdf8", accent_side="left").hexbin(
        xs,
        ys,
        gridsize=12,
        mincnt=0,
        gap=0.0,
        cmap="viridis",
        icon=ic_nv,
        icon_pos="peak",
        xlim=(-3.2, 3.4),
        ylim=(-2.8, 3.0),
        card_title="Flush 2D Honeycomb + Icons",
        xlabel="UMAP-1",
        ylabel="UMAP-2",
    )
    hb0.add_icon(-1.35, -0.95, ic_py, label="Python")

    hb1 = fig[0, 1].style(accent="#f97316", accent_side="right").hexbin(
        xs,
        ys,
        gridsize=12,
        mincnt=1,
        cmap="plasma",
        view="3d",
        elev=36,
        azim=-52,
        icon=ic_nv,
        icon_pos="peak",
        card_title="3D Hexagonal Columns",
        xlabel="UMAP-1",
        ylabel="UMAP-2",
        zlabel="Count",
    )
    hb1.add_icon(-1.35, -0.95, ic_py, label="Python")
    return fig


def _build_boxplot_thumb() -> Any:
    import random
    import fluxio as fx

    rng = random.Random(42)
    d_gem = [rng.gauss(17.5, 3.2) for _ in range(95)]
    d_bim = [rng.gauss(24.0, 2.6) for _ in range(48)] + [rng.gauss(39.0, 2.8) for _ in range(48)]
    d_sml = [rng.gauss(29.0, 6.5) for _ in range(18)]

    fig = fx.Figure(rows=1, cols=2, title="Boxplot — Raincloud-Lite Jitter & Notched Quantiles", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").boxplot(
        {"Flash": d_gem, "Bimodal": d_bim, "Small N": d_sml},
        points=True,
        varwidth=True,
        showmeans=True,
        color=["#38bdf8", "#f97316", "#a855f7"],
        unit=" ms",
        card_title="points=True + varwidth",
    ).threshold(y=42.0, label="SLO", color="#ef4444")

    fig[0, 1].style(accent="#22c55e", accent_side="right").boxplot(
        [
            {"label": "EU Edge", "q1": 9.0, "med": 13.0, "q3": 18.5, "whislo": 5.0, "whishi": 27.0, "mean": 14.1, "n": 600},
            {"label": "US East", "q1": 15.0, "med": 22.0, "q3": 31.0, "whislo": 8.5, "whishi": 46.0, "fliers": [55.0, 61.0], "n": 400},
            {"label": "AP South", "q1": 24.0, "med": 33.0, "q3": 44.0, "whislo": 14.0, "whishi": 58.0, "mean": 34.5, "n": 250},
        ],
        orientation="h",
        notch=True,
        showmeans=True,
        color=["#22c55e", "#38bdf8", "#f97316"],
        unit=" ms",
        card_title="Notched Horizontal (bxp)",
    )
    return fig


def _build_violinplot_thumb() -> Any:
    import random
    import fluxio as fx

    rng = random.Random(42)
    fig = fx.Figure(rows=1, cols=2, title="Violinplot — Split A/B Half-Violins & Raincloud Density", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").violinplot(
        {
            "EU": ([rng.gauss(38.0, 5.8) for _ in range(95)], [rng.gauss(21.0, 3.4) for _ in range(95)]),
            "US": ([rng.gauss(46.0, 6.5) for _ in range(95)], [rng.gauss(26.5, 4.0) for _ in range(95)]),
        },
        split=True,
        split_labels=("v1", "v2"),
        inner="quartiles",
        color=["#f97316", "#22c55e"],
        unit=" ms",
        card_title="Split Half-Violins (v1 vs v2)",
    )

    fig[0, 1].style(accent="#a855f7", accent_side="right").violinplot(
        {
            "Flash": [rng.gauss(18.0, 3.0) for _ in range(85)],
            "Bimodal": [rng.gauss(23.5, 2.4) for _ in range(48)] + [rng.gauss(38.5, 2.6) for _ in range(48)],
        },
        side="right",
        points=True,
        inner="box",
        orientation="h",
        color=["#38bdf8", "#a855f7"],
        unit=" ms",
        card_title="Raincloud (side='right' + points)",
    )
    return fig


def _build_errorbar_thumb() -> Any:
    import fluxio as fx

    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")

    fig = fx.Figure(rows=1, cols=2, title="Errorbar — Confidence Bands & 2D Pareto Crosses", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    epochs = [1, 2, 3, 4, 5, 6]
    fig[0, 0].style(accent="#38bdf8", accent_side="left").errorbar(
        epochs,
        [64.0, 75.0, 82.5, 87.5, 90.5, 92.4],
        yerr=([2.8, 2.4, 1.9, 1.5, 1.2, 0.9], [3.4, 2.9, 2.2, 1.8, 1.4, 1.1]),
        band=True,
        color="#38bdf8",
        label="Flash v2",
        unit="%",
        card_title="Asymmetric yerr + band=True",
        xlabel="Epoch",
    ).errorbar(
        epochs,
        [58.0, 66.5, 73.5, 78.5, 81.5, 83.8],
        yerr=2.3,
        linestyle="dashed",
        marker="diamond",
        color="#f97316",
        label="Baseline",
    )

    fig[0, 1].style(accent="#22c55e", accent_side="right").errorbar(
        [17.5, 28.5, 36.0],
        [93.0, 89.2, 87.6],
        xerr=[3.2, 3.8, 4.4],
        yerr=[1.3, 1.4, 1.6],
        line=False,
        marker=[ic_gem, ic_cla, ic_gpt],
        color=["#38bdf8", "#d97757", "#10a37f"],
        s=7.5,
        unit="%",
        card_title="2D Pareto Crosses + Logos",
        xlabel="Latency (ms)",
        xlim=(11, 44),
        ylim=(84.5, 96.0),
    ).threshold(y=91.0, label="SOTA", color="#ef4444")
    return fig


def _build_eventplot_thumb() -> Any:
    import fluxio as fx

    ic_py = fx.Icon.brand("python", badge="#ffffff", symbol="P")
    ic_pg = fx.Icon.brand("postgresql", badge="#ffffff", symbol="D")
    ic_rd = fx.Icon.brand("redis", badge="#ffffff", symbol="R")

    fig = fx.Figure(rows=1, cols=2, title="Eventplot — Burst-Rate Header & Severity Raster", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").eventplot(
        {
            "Worker": [0.8, 2.2, 4.6, 4.75, 4.9, 5.1, 7.5, 9.0],
            "Postgres": [1.9, 4.55, 4.7, 4.88, 5.05, 6.9],
            "Redis": [3.1, 4.65, 4.82, 8.3],
        },
        icon=[ic_py, ic_pg, ic_rd],
        color=["#38bdf8", "#22c55e", "#ef4444"],
        rate=True,
        unit=" s",
        card_title="Burst RATE + Lane Icons",
        xlabel="Time (s)",
    ).threshold(x=4.35, label="Deploy", color="#f97316")

    fig[0, 1].style(accent="#a855f7", accent_side="right").eventplot(
        {
            "Neuron A": [0.6, 1.8, 3.2, 5.0, 5.25, 6.5, 8.1],
            "Neuron B": [1.1, 2.9, 4.95, 5.2, 5.4, 7.6],
            "Neuron C": [0.9, 3.4, 5.1, 5.35, 8.6],
        },
        weights={
            "Neuron A": [15, 35, 58, 98, 90, 42, 24],
            "Neuron B": [22, 44, 94, 96, 84, 30],
            "Neuron C": [18, 50, 92, 86, 20],
        },
        cmap="plasma",
        rate=True,
        unit=" ms",
        card_title="Weighted Spikes (plasma)",
        xlabel="Time (ms)",
    )
    return fig


def _build_ecdf_thumb() -> Any:
    import random
    import fluxio as fx

    rng = random.Random(42)
    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")

    fig = fx.Figure(rows=1, cols=2, title="Ecdf — Staircase vs Points + Horizontal Traits", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").ecdf(
        {
            "Flash": [max(6.0, rng.gauss(17.5, 4.2)) for _ in range(75)],
            "Sonnet": [max(14.0, rng.gauss(36.0, 6.8)) for _ in range(75)],
        },
        mode="step",
        ci=0.95,
        icon=[ic_gem, ic_cla],
        color=["#38bdf8", "#f97316"],
        unit=" ms",
        card_title="Staircase (mode='step') + DKW",
        xlabel="Latency (ms)",
    ).threshold(y=0.90, label="p90 SLA", color="#ef4444")

    fig[0, 1].style(accent="#22c55e", accent_side="right").ecdf(
        {
            "Cache Hit": [4.0, 6.5, 9.0, 12.0, 15.5, 19.5, 24.5, 31.0],
            "Cold Start": [16.0, 22.0, 28.5, 35.5, 43.0, 51.0, 60.0, 70.0],
        },
        mode="segments",
        stat="percent",
        color=["#22c55e", "#a855f7"],
        unit=" ms",
        card_title="Points + Traits (mode='segments')",
        xlabel="Response Time (ms)",
    )
    return fig


def _build_pie_thumb() -> Any:
    import fluxio as fx

    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")
    ic_mis = fx.Icon.brand("mistral", badge="#ffffff", symbol="▲")

    fig = fx.Figure(rows=1, cols=2, title="Pie & Donut — Brand Share & Grafana Live Total", size=(760, 428))
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").pie(
        {"Gemini": 44, "Claude": 28, "GPT": 18, "Mistral": 10},
        color=["#38bdf8", "#f97316", "#10a37f", "#a855f7"],
        icon=[ic_gem, ic_cla, ic_gpt, ic_mis],
        explode={"Gemini": 0.06},
        legend="bottom",
        card_title="Pie + Brand Icons",
    )
    fig[0, 1].style(accent="#22c55e", accent_side="right").pie(
        {"Compute": 52, "KV Cache": 25, "Storage": 14, "Net": 9},
        donut=True,
        color=["#22c55e", "#38bdf8", "#a855f7", "#f59e0b"],
        center_label="CLUSTER",
        unit=" TB",
        legend="right",
        card_title="Grafana Donut + Total",
    )
    return fig


def _build_geomap_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        size=(960, 440),
        title="Geospatial Maps — Global Low-Poly Choropleth & Local 2.5D Routing",
    )
    fig.style(
        background=fx.Gradient(["#080f1e", "#0f172a", "#172554"], angle=135),
        accent="#38bdf8",
    )
    eu = fig[0, 0].geomap(
        {
            "FR": 94,
            "DE": 89,
            "GB": 85,
            "NL": 91,
            "SE": 87,
            "ES": 76,
            "IT": 73,
            "PL": 69,
            "CH": 93,
            "NO": 88,
        },
        scope="global",
        map_style="lowpoly",
        region="europe",
        cmap="viridis",
        unit="%",
        offline=True,
        card_title="Global Low-Poly Choropleth + Arcs",
    )
    eu.arc("Paris, France", "Frankfurt", color="#38bdf8", label="400G Core")
    eu.arc("Paris, France", "London, UK", color="#f59e0b", label="Subsea Link")
    eu.arc("Frankfurt", "Stockholm", color="#10b981", label="Nordic Ring")
    eu.pin("Paris, France", label="Paris Core", icon=fx.Icon.lucide("server", force_color=True), color="#38bdf8", size=0.9)
    eu.pin("Frankfurt", label="DE-CIX", icon=fx.Icon.lucide("cpu", force_color=True), color="#10b981", size=0.9)

    city = fig[0, 1].geomap(
        scope="local",
        map_style="buildings",
        center=(48.8566, 2.3522),
        radius_m=520,
        offline=True,
        card_title="Local 2.5D Buildings + A* Route",
    )
    city.pin(
        (48.8532, 2.3465),
        label="Dispatch Hub",
        description="Autonomous Fleet · Open 24/7",
        details={"rating": 4.9},
        icon=fx.Icon.lucide("package", force_color=True),
        color="#10b981",
        size=0.95,
        radius_m=110,
        bubble="always",
    )
    city.pin(
        (48.8598, 2.3582),
        label="Destination",
        icon=fx.Icon.lucide("flag", force_color=True),
        color="#f43f5e",
        size=0.95,
    )
    city.route(
        [(48.8532, 2.3465), (48.8598, 2.3582)],
        mode="driving",
        weight="shortest",
        color="#38bdf8",
        linewidth=3.6,
    )
    return fig


def _build_image_thumb() -> Any:
    import fluxio as fx

    # Left: RGB synthetic wafer die inspection + A/B split + tangent inset loupe
    w_px, h_px = 96, 72
    raw_im = Image.new("RGBA", (w_px, h_px), (12, 19, 34, 255))
    clean_im = Image.new("RGBA", (w_px, h_px), (12, 19, 34, 255))
    p_raw = raw_im.load()
    p_cln = clean_im.load()
    assert p_raw is not None and p_cln is not None
    for y in range(h_px):
        for x in range(w_px):
            bus = (y % 12 in (5, 6) and 10 <= x <= 86) or (x % 16 in (7, 8) and 8 <= y <= 64)
            pad = abs(x - 24) <= 4 and abs(y - 42) <= 4
            defect = (x - 24) ** 2 + (y - 42) ** 2 <= 5
            if defect:
                base_c = (244, 63, 94)
            elif pad:
                base_c = (245, 158, 11)
            elif bus:
                base_c = (56, 189, 248)
            else:
                base_c = (18 + (x + y) % 6, 28 + (x * 3 + y) % 8, 48)
            # Deterministic salt/sensor noise on raw left half
            noise = ((x * 73 + y * 137) % 29) - 14
            p_raw[x, y] = (
                max(0, min(255, base_c[0] + noise * 2)),
                max(0, min(255, base_c[1] + noise * 2)),
                max(0, min(255, base_c[2] + noise * 2)),
                255,
            )
            p_cln[x, y] = (base_c[0], base_c[1], base_c[2], 255)

    # Right: 2D scalar interference matrix + dynamic loupe
    mat = [
        [
            math.cos(math.hypot(x - 22.0, y - 16.0) * 0.55)
            * math.exp(-((x - 22.0) ** 2 + (y - 16.0) ** 2) / 360.0)
            * 10.0
            for x in range(44)
        ]
        for y in range(34)
    ]

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Image — Light/NumPy Inputs, Optical Loupes & A/B Split",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").image(
        raw_im,
        compare=clean_im,
        compare_pos=0.40,
        compare_labels=("Raw", "Clean"),
        credit="Source : Wafer Fab Lab",
        card_title="RGB + A/B Split + Inset Loupe",
    ).loupe("fixed", x=24, y=42, size=11, zoom=3.3, inset="bottom-right", color="#f43f5e")

    fig[0, 1].style(accent="#a855f7", accent_side="right").image(
        mat,
        cmap="magma",
        colorbar=True,
        card_title="2D Matrix + Dynamic 4-Input Loupe",
    ).loupe("dynamic", x=22, y=16, size=8, zoom=3.2, color="#38bdf8")
    return fig


def _build_colormesh_thumb() -> Any:
    import fluxio as fx

    val_acc = [
        [0.72, 0.81, 0.86, 0.79],
        [0.78, float("nan"), 0.93, 0.88],
        [0.84, 0.91, 0.96, 0.90],
        [0.69, 0.85, 0.92, 0.83],
    ]
    radii = [0.8 + 0.42 * i for i in range(8)]
    angles = [math.pi * j / 14.0 for j in range(15)]
    xg = [[r * math.cos(th) for th in angles] for r in radii]
    yg = [[r * math.sin(th) for th in angles] for r in radii]
    cg = [
        [math.sin(radii[i] * 1.15) * math.cos(2.0 * angles[j]) for j in range(len(angles) - 1)]
        for i in range(len(radii) - 1)
    ]

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Colormesh — Annotated Grids, NaN Holes & Curvilinear Quads",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").colormesh(
        val_acc,
        cmap="viridis",
        xticklabels=["1e-4", "3e-4", "1e-3", "3e-3"],
        yticklabels=["16", "32", "64", "128"],
        edgecolors="#0f172a",
        linewidth=1.2,
        annotate=".2f",
        xlabel="Learning Rate",
        ylabel="Batch Size",
        card_title="Annotated Grid + NaN Hole",
    )
    fig[0, 1].style(accent="#a855f7", accent_side="right").colormesh(
        xg,
        yg,
        cg,
        cmap="plasma",
        edgecolors="#0f172a",
        linewidth=0.7,
        xlabel="X (Polar)",
        ylabel="Y (Polar)",
        card_title="Curvilinear 2D Quad Mesh",
    )
    return fig


def _build_matrix_thumb() -> Any:
    import fluxio as fx

    corr = [
        [1.00, 0.82, -0.45, 0.12],
        [0.82, 1.00, -0.30, 0.55],
        [-0.45, -0.30, 1.00, -0.78],
        [0.12, 0.55, -0.78, 1.00],
    ]
    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Matrix — Real Correlation & Complex Domain Coloring",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").matrix(
        corr,
        labels=["CPU", "RAM", "Lat", "Err"],
        cmap="coolwarm",
        center=0.0,
        triangle="lower",
        annotate=".2f",
        card_title="Lower Correlation (Real)",
    )
    fig[0, 1].style(accent="#a855f7", accent_side="right").matrix(
        fx.Matrix.dft(8),
        complex_mode="phase_mag",
        annotate=False,
        card_title="8×8 Complex DFT (ℂ)",
    )
    return fig


def _build_sparse_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Sparse — Block-Density Spy, Marginals & Matrix.sparse",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )

    # Left: 36x36 block-diagonal + sparse cross-couplings built with fx.Matrix
    n = 36
    block_mat = fx.Matrix.zeros(n, n)
    for blk in range(0, n, 9):
        for i in range(blk, blk + 9):
            for j in range(blk, blk + 9):
                if abs(i - j) <= 2 or ((i * 5 + j * 3) % 7 == 0):
                    block_mat[i, j] = 1.0
    # Add a few long-range skip connections
    for k in range(0, n, 6):
        block_mat[k, (k + 15) % n] = 1.0
        block_mat[(k + 15) % n, k] = 1.0

    fig[0, 0].style(accent="#38bdf8", accent_side="left").sparse(
        block_mat,
        color="#38bdf8",
        marginals=True,
        show_stats=True,
        card_title="36×36 Block-Diagonal Matrix",
    )

    # Right: Large 240x240 banded + arrowhead COO matrix (auto block-aggregated)
    m = 240
    rows_coo: list[int] = []
    cols_coo: list[int] = []
    for i in range(m):
        for d in (-18, -6, -1, 0, 1, 6, 18):
            j = i + d
            if 0 <= j < m:
                rows_coo.append(i)
                cols_coo.append(j)
        # Arrowhead hub border every 2 rows
        if i % 2 == 0:
            rows_coo.append(0)
            cols_coo.append(i)
            rows_coo.append(i)
            cols_coo.append(0)
            rows_coo.append(m - 1)
            cols_coo.append(i)
            rows_coo.append(i)
            cols_coo.append(m - 1)
        # Periodic harmonic coupling
        j_harm = int((m - 1) * (0.5 + 0.42 * math.sin(i * 0.08)))
        if i % 3 == 0:
            rows_coo.append(i)
            cols_coo.append(j_harm)

    fig[0, 1].style(accent="#f43f5e", accent_side="right").sparse(
        (rows_coo, cols_coo),
        shape=(m, m),
        max_grid=60,
        color="#f43f5e",
        marginals=True,
        show_stats=True,
        card_title="240×240 Arrowhead COO (Aggregated)",
    )
    return fig


def _build_contour_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Contour & contourf — Isolines, Filled Bands & fx.Matrix",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )

    nx, ny = 36, 32
    xs = [-3.0 + 6.0 * j / (nx - 1) for j in range(nx)]
    ys = [-2.5 + 5.0 * i / (ny - 1) for i in range(ny)]
    # Classic two-peak + saddle potential landscape stored as fx.Matrix
    z_mat = fx.Matrix(
        [
            [
                1.35 * math.exp(-((x - 1.0) ** 2 + (y - 0.65) ** 2) / 1.1)
                - 1.15 * math.exp(-((x + 1.05) ** 2 + (y + 0.55) ** 2) / 1.25)
                + 0.45 * math.exp(-((x + 0.2) ** 2 + (y - 1.35) ** 2) / 0.8)
                for x in xs
            ]
            for y in ys
        ]
    )

    fig[0, 0].style(accent="#38bdf8", accent_side="left").contour(
        z_mat,
        x=xs,
        y=ys,
        levels=9,
        clabel=True,
        cmap="viridis",
        xlabel="x",
        ylabel="y",
        card_title="Isolines + clabel (fx.Matrix)",
    )

    fig[0, 1].style(accent="#f97316", accent_side="right").contourf(
        z_mat,
        x=xs,
        y=ys,
        levels=10,
        lines=True,
        cmap="inferno",
        xlabel="x",
        ylabel="y",
        card_title="Filled Bands + Isolines (contourf)",
    )
    return fig


def _build_quiver_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Quiver — 2D Vector Fields, Magnitude Coloring & Normalization",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )

    n = 13
    xs = [-2.2 + 4.4 * j / (n - 1) for j in range(n)]
    ys = [-2.2 + 4.4 * i / (n - 1) for i in range(n)]

    # Left: Swirling Rankine-like vortex stored in fx.Matrix
    u_vortex = fx.Matrix(
        [[-y * math.exp(-0.22 * (x * x + y * y)) - 0.12 * x for x in xs] for y in ys]
    )
    v_vortex = fx.Matrix(
        [[x * math.exp(-0.22 * (x * x + y * y)) - 0.12 * y for x in xs] for y in ys]
    )

    fig[0, 0].style(accent="#38bdf8", accent_side="left").quiver(
        u_vortex,
        v_vortex,
        x=xs,
        y=ys,
        cmap="viridis",
        xlabel="x",
        ylabel="y",
        colorbar_label="|v|",
        card_title="Swirling Vortex (fx.Matrix)",
    )

    # Right: Electric dipole field with normalize=True (uniform arrow length, color = log-like |E|)
    u_dip: list[list[float]] = []
    v_dip: list[list[float]] = []
    c_dip: list[list[float]] = []
    for y in ys:
        ru, rv, rc = [], [], []
        for x in xs:
            dx1, dy1 = x + 0.9, y
            dx2, dy2 = x - 0.9, y
            r1 = (dx1 * dx1 + dy1 * dy1 + 0.18) ** 1.5
            r2 = (dx2 * dx2 + dy2 * dy2 + 0.18) ** 1.5
            ex = dx1 / r1 - dx2 / r2
            ey = dy1 / r1 - dy2 / r2
            ru.append(ex)
            rv.append(ey)
            rc.append(math.log1p(math.hypot(ex, ey)))
        u_dip.append(ru)
        v_dip.append(rv)
        c_dip.append(rc)

    fig[0, 1].style(accent="#a855f7", accent_side="right").quiver(
        u_dip,
        v_dip,
        x=xs,
        y=ys,
        c=c_dip,
        normalize=True,
        cmap="plasma",
        xlabel="x",
        ylabel="y",
        colorbar_label="log|E|",
        card_title="Electric Dipole (normalize=True)",
    )
    return fig


def _build_streamplot_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Streamplot — RK2 Flow Lines, Speed Coloring & Dynamic Width",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )

    n = 24
    xs = [-3.0 + 6.0 * j / (n - 1) for j in range(n)]
    ys = [-3.0 + 6.0 * i / (n - 1) for i in range(n)]

    # Left: Classic nonlinear phase-plane flow stored as fx.Matrix
    u_phase = fx.Matrix([[-1.0 - x * x + y for x in xs] for y in ys])
    v_phase = fx.Matrix([[1.0 + x - y * y for x in xs] for y in ys])

    fig[0, 0].style(accent="#38bdf8", accent_side="left").streamplot(
        u_phase,
        v_phase,
        x=xs,
        y=ys,
        density=0.95,
        cmap="viridis",
        xlabel="x",
        ylabel="y",
        colorbar_label="|v|",
        card_title="Phase Portrait (fx.Matrix)",
    )

    # Right: Double vortex / cylinder wake with speed-proportional linewidth
    u_wake: list[list[float]] = []
    v_wake: list[list[float]] = []
    for y in ys:
        ru, rv = [], []
        for x in xs:
            r2 = x * x + y * y + 0.35
            # Potential flow past a cylinder + mild circulation
            ux = 1.0 - (x * x - y * y) / (r2 * r2) - 0.65 * y / r2
            vy = -(2.0 * x * y) / (r2 * r2) + 0.65 * x / r2
            ru.append(ux)
            rv.append(vy)
        u_wake.append(ru)
        v_wake.append(rv)

    fig[0, 1].style(accent="#f97316", accent_side="right").streamplot(
        u_wake,
        v_wake,
        x=xs,
        y=ys,
        density=1.0,
        linewidth="speed",
        cmap="plasma",
        xlabel="x",
        ylabel="y",
        colorbar_label="|v|",
        card_title="Cylinder Flow (linewidth='speed')",
    )
    return fig


def _build_triplot_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Triplot — Delaunay Mesh, Sierpinski Recursion & Math Zoom",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )

    # Left: Concentric Delaunay ring mesh with radial scalar coloring + nodes
    xs = [0.0]
    ys = [0.0]
    for count, rad, phase in ((7, 0.36, 0.0), (14, 0.72, 0.2), (20, 1.08, 0.1)):
        for k in range(count):
            ang = 2.0 * math.pi * k / count + phase
            xs.append(rad * math.cos(ang))
            ys.append(rad * math.sin(ang))
    c_vals = [math.cos(2.0 * x) * math.cos(2.0 * y) + 0.5 * math.hypot(x, y) for x, y in zip(xs, ys)]

    fig[0, 0].style(accent="#38bdf8", accent_side="left").triplot(
        xs,
        ys,
        c=c_vals,
        cmap="plasma",
        edgecolor="#0f172a",
        linewidth=1.0,
        show_nodes=True,
        node_size=2.8,
        xlabel="x",
        ylabel="y",
        card_title="Delaunay Mesh + Nodes",
    )

    # Right: Recursive Sierpinski Triangle with infinite mathematical LOD zoom
    fig[0, 1].style(accent="#10b981", accent_side="right").triplot(
        [0.0, 1.0, 0.5],
        [0.0, 0.0, math.sqrt(3.0) * 0.5],
        triangles=[[0, 1, 2]],
        subdivide="sierpinski",
        depth=5,
        fill=True,
        cmap="viridis",
        edgecolor="#090d16",
        linewidth=0.5,
        xlabel="x",
        ylabel="y",
        card_title="Sierpinski (Scroll = Math Zoom)",
    )
    return fig


def _build_tricontour_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Tricontour & tricontourf — Unstructured Isolines & Filled Bands",
        size=(760, 428),
        theme="dark",
    )
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    rings = (
        (1, 0.0, 0.0),
        (9, 0.42, 0.12),
        (16, 0.88, 0.28),
        (24, 1.38, 0.07),
        (30, 1.88, 0.19),
    )
    for count, rad, phase in rings:
        for k in range(count):
            ang = 2.0 * math.pi * k / count + phase
            xv = rad * math.cos(ang)
            yv = rad * math.sin(ang)
            zv = (
                1.25 * math.exp(-0.55 * ((xv - 0.45) ** 2 + (yv - 0.35) ** 2))
                - 0.95 * math.exp(-0.65 * ((xv + 0.55) ** 2 + (yv + 0.4) ** 2))
                + 0.25 * math.sin(1.4 * xv) * math.cos(1.2 * yv)
            )
            xs.append(xv)
            ys.append(yv)
            zs.append(zv)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").tricontour(
        xs,
        ys,
        zs,
        levels=7,
        cmap="turbo",
        clabel=True,
        show_mesh=True,
        linewidth=1.8,
        xlabel="x",
        ylabel="y",
        card_title="Isolines + clabel + Mesh",
    )
    fig[0, 1].style(accent="#f43f5e", accent_side="right").tricontourf(
        xs,
        ys,
        zs,
        levels=10,
        cmap="viridis",
        lines=True,
        show_points=True,
        colorbar=True,
        colorbar_label="z",
        xlabel="x",
        ylabel="y",
        card_title="Filled Bands + Samples",
    )
    return fig


def _build_plot3d_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Plot3D — Auto-Detected 3D Torus Knot & Dual Lorenz Strands",
        size=(760, 428),
        theme="dark",
    )
    ts = [2.0 * math.pi * i / 160 for i in range(161)]
    xs = [(1.8 + 0.65 * math.cos(3.0 * t)) * math.cos(2.0 * t) for t in ts]
    ys = [(1.8 + 0.65 * math.cos(3.0 * t)) * math.sin(2.0 * t) for t in ts]
    zs = [0.75 * math.sin(3.0 * t) for t in ts]
    fig[0, 0].style(accent="#38bdf8", accent_side="left").plot(
        xs,
        ys,
        zs,
        c=ts,
        cmap="turbo",
        linewidth=2.6,
        colorbar=True,
        colorbar_label="t",
        card_title="Auto fig.plot(x, y, z) Knot",
    )

    hs = [i * 0.14 for i in range(95)]
    fig[0, 1].style(accent="#f97316", accent_side="right").plot3d(
        [math.cos(t) for t in hs],
        [math.sin(t) for t in hs],
        hs,
        label="Helix A",
        color="#38bdf8",
        linewidth=2.4,
        card_title="Multi-Series fig.plot3d()",
    ).plot3d(
        [-math.cos(t) for t in hs],
        [-math.sin(t) for t in hs],
        hs,
        label="Helix B",
        color="#f97316",
        linewidth=2.4,
    )
    return fig


def _build_scatter3d_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Scatter3D — Colormapped 3D Spiral Cloud & Drop Stems",
        size=(760, 428),
        theme="dark",
    )
    xs, ys, zs, ss = [], [], [], []
    for k in range(54):
        t = k * 0.34
        r = 0.35 + 0.032 * k
        xs.append(r * math.cos(t))
        ys.append(r * math.sin(t))
        zs.append(math.sin(t * 0.55) + 0.05 * k)
        ss.append(6.0 + 4.5 * (0.5 + 0.5 * math.cos(t)))

    fig[0, 0].style(accent="#a855f7", accent_side="left").scatter(
        xs,
        ys,
        zs,
        c=zs,
        s=ss,
        cmap="plasma",
        colorbar=True,
        colorbar_label="Z",
        card_title="Auto fig.scatter(x, y, z)",
    )

    sx = [math.cos(k * 0.55) * 1.2 for k in range(16)]
    sy = [math.sin(k * 0.55) * 1.2 for k in range(16)]
    sz = [1.0 + 0.8 * math.sin(k * 0.6) for k in range(16)]
    fig[0, 1].style(accent="#10b981", accent_side="right").scatter3d(
        sx,
        sy,
        sz,
        c=sz,
        s=8.5,
        cmap="viridis",
        stems=True,
        card_title="Drop Stems (stems=True)",
    )
    return fig


def _build_surface_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Surface3D — Unified Shaded Surface, Contours & Wireframe",
        size=(760, 428),
        theme="dark",
    )
    coords = [-2.4 + 4.8 * k / 20 for k in range(21)]
    z_grid = [
        [
            math.cos(math.hypot(x, y) * 1.85) * math.exp(-0.18 * (x * x + y * y))
            for x in coords
        ]
        for y in coords
    ]
    fig[0, 0].style(accent="#10b981", accent_side="left").surface(
        z_grid,
        x=coords,
        y=coords,
        cmap="viridis",
        contours=True,
        colorbar=True,
        colorbar_label="z",
        card_title="Shaded Surface + Contours",
    )

    tx, ty, tz = [], [], []
    for count, rad, ph in ((1, 0.0, 0.0), (8, 0.65, 0.1), (15, 1.35, 0.25), (22, 2.05, 0.08)):
        for k in range(count):
            ang = 2.0 * math.pi * k / count + ph
            xv, yv = rad * math.cos(ang), rad * math.sin(ang)
            tx.append(xv)
            ty.append(yv)
            tz.append(math.cos(1.3 * xv) * math.cos(1.3 * yv) - 0.15 * (xv * xv + yv * yv))

    fig[0, 1].style(accent="#f43f5e", accent_side="right").trisurf(
        tx,
        ty,
        tz,
        cmap="plasma",
        colorbar=False,
        card_title="Delaunay Trisurf (1D x,y,z)",
    )
    return fig


def _build_bar3d_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Bar3D — 3D Shaded Prism Grids & Custom Coordinates",
        size=(760, 428),
        theme="dark",
    )
    mat = [
        [32, 48, 66, 54],
        [45, 76, 94, 79],
        [38, 62, 83, 69],
        [26, 44, 59, 49],
    ]
    fig[0, 0].style(accent="#38bdf8", accent_side="left").bar3d(
        mat,
        xlabels=["BS1", "BS4", "BS16", "BS32"],
        ylabels=["7B", "14B", "32B", "70B"],
        cmap="viridis",
        colorbar=True,
        colorbar_label="tok/s",
        zlabel="tok/s",
        card_title="LLM Throughput Grid",
    )

    bx, by, bz = [], [], []
    for k in range(14):
        ang = 2.0 * math.pi * k / 14
        bx.append(2.2 * math.cos(ang))
        by.append(2.2 * math.sin(ang))
        bz.append(3.0 + 2.2 * math.sin(2.0 * ang))
    fig[0, 1].style(accent="#f59e0b", accent_side="right").bar3d(
        bx,
        by,
        bz,
        dx=0.55,
        dy=0.55,
        cmap="plasma",
        colorbar=False,
        card_title="Radial 3D Prisms",
    )
    return fig


def _build_quiver3d_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Quiver3D — Auto-Detected 3D Swirl & Normalized Dipole",
        size=(760, 428),
        theme="dark",
    )
    xs, ys, zs, us, vs, ws = [], [], [], [], [], []
    pts = (-1.0, 0.0, 1.0)
    for iz in pts:
        for iy in pts:
            for ix in pts:
                if ix == 0.0 and iy == 0.0 and iz == 0.0:
                    continue
                xs.append(ix)
                ys.append(iy)
                zs.append(iz)
                us.append(-iy - 0.25 * ix)
                vs.append(ix - 0.25 * iy)
                ws.append(0.65 + 0.35 * iz)

    fig[0, 0].style(accent="#06b6d4", accent_side="left").quiver(
        xs,
        ys,
        zs,
        us,
        vs,
        ws,
        cmap="turbo",
        scale=1.1,
        colorbar=True,
        colorbar_label="|v|",
        card_title="Auto fig.quiver() Vortex",
    )
    fig[0, 1].style(accent="#22c55e", accent_side="right").quiver3d(
        xs,
        ys,
        zs,
        us,
        vs,
        ws,
        normalize=True,
        cmap="viridis",
        scale=0.95,
        colorbar=False,
        card_title="Unit Vectors (normalize=True)",
    )
    return fig


def _build_voxels_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Voxels — 3D Volumetric Face Culling & Exploded View",
        size=(760, 428),
        theme="dark",
    )
    n = 6
    c = (n - 1) * 0.5
    menger = [
        [
            [
                (
                    int(abs(i - c) > 1.2)
                    + int(abs(j - c) > 1.2)
                    + int(abs(k - c) > 1.2)
                )
                >= 2
                for k in range(n)
            ]
            for j in range(n)
        ]
        for i in range(n)
    ]
    fig[0, 0].style(accent="#10b981", accent_side="left").voxels(
        menger,
        cmap="viridis",
        card_title="Culled Hollow Cube (gap=0)",
    )

    n2 = 5
    sphere = [
        [
            [
                (
                    (5.0 - ((i - 2) ** 2 + (j - 2) ** 2 + (k - 2) ** 2))
                    if ((i - 2) ** 2 + (j - 2) ** 2 + (k - 2) ** 2) <= 4.2
                    else 0.0
                )
                for k in range(n2)
            ]
            for j in range(n2)
        ]
        for i in range(n2)
    ]
    fig[0, 1].style(accent="#f97316", accent_side="right").voxels(
        sphere,
        cmap="plasma",
        gap=0.18,
        colorbar=True,
        colorbar_label="ρ",
        card_title="Exploded Voxel Sphere (gap=0.18)",
    )
    return fig


def _build_specgram_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Specgram — Time-Frequency STFT, Mel Scale & 3D Waterfall",
        size=(760, 428),
        theme="dark",
    )
    fs = 4096.0
    n = 4096
    sig = []
    for i in range(n):
        t = i / fs
        chirp = 0.85 * math.sin(2.0 * math.pi * (140.0 * t + 420.0 * t * t))
        fm = 0.55 * math.sin(2.0 * math.pi * (1150.0 * t + 35.0 * math.sin(2.0 * math.pi * 3.0 * t)))
        pulse = (0.75 * math.sin(2.0 * math.pi * 1650.0 * t) * math.exp(-38.0 * (t - 0.52) ** 2))
        sig.append(chirp + fm + pulse)

    fig[0, 0].style(accent="#f97316", accent_side="left").specgram(
        sig,
        fs=fs,
        nfft=256,
        noverlap=192,
        cmap="magma",
        card_title="STFT Chirp + FM (dB)",
    )
    fig[0, 1].style(accent="#a855f7", accent_side="right").specgram(
        sig,
        fs=fs,
        nfft=256,
        noverlap=192,
        mode="mel",
        n_mels=40,
        view="3d",
        cmap="inferno",
        card_title="Mel Waterfall (3D)",
    )
    return fig


def _build_psd_thumb() -> Any:
    import math
    import random
    import fluxio as fx

    rng = random.Random(42)
    fs = 4096.0
    n = 4096
    clean = []
    noisy = []
    for i in range(n):
        t = i / fs
        base = (
            1.0 * math.sin(2.0 * math.pi * 440.0 * t)
            + 0.42 * math.sin(2.0 * math.pi * 880.0 * t)
            + 0.22 * math.sin(2.0 * math.pi * 1320.0 * t)
        )
        clean.append(base + rng.gauss(0.0, 0.04))
        noisy.append(base + 0.55 * math.sin(2.0 * math.pi * 60.0 * t) + rng.gauss(0.0, 0.25))

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Psd — Welch Power Spectral Density (dB/Hz & Linear)",
        size=(760, 428),
        theme="dark",
    )
    p0 = fig[0, 0].style(accent="#38bdf8", accent_side="left").psd(
        {"Raw + 60 Hz Hum": noisy, "Filtered": clean},
        fs=fs,
        nfft=512,
        fmax=1800.0,
        peaks=3,
        color=["#f43f5e", "#38bdf8"],
        card_title="Welch PSD Comparison (dB/Hz)",
    )
    p0.threshold(y=-42.0, label="Noise Floor", color="#f59e0b", linestyle="dashed")

    fig[0, 1].style(accent="#10b981", accent_side="right").psd(
        clean,
        fs=fs,
        nfft=512,
        scale="linear",
        fmax=1600.0,
        peaks=3,
        color="#10b981",
        card_title="Harmonic Peaks (Linear Scale)",
    )
    return fig


def _build_csd_thumb() -> Any:
    import math
    import random
    import fluxio as fx

    rng = random.Random(19)
    fs = 2048.0
    n = 4096
    x, y = [], []
    for i in range(n):
        t = i / fs
        s1 = math.sin(2.0 * math.pi * 240.0 * t) + 0.55 * math.sin(2.0 * math.pi * 620.0 * t)
        s2 = (
            0.85 * math.sin(2.0 * math.pi * 240.0 * t + 0.6)
            + 0.48 * math.sin(2.0 * math.pi * 620.0 * t - 0.9)
        )
        x.append(s1 + rng.gauss(0.0, 0.25))
        y.append(s2 + rng.gauss(0.0, 0.25))

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="CrossSpectrum — fig.csd() & fig.cohere()",
        size=(760, 428),
        theme="dark",
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").csd(
        x,
        y,
        fs=fs,
        nfft=256,
        fmax=950.0,
        peaks=2,
        color="#38bdf8",
        card_title="Cross Spectral Density (dB/Hz)",
    )
    c1 = fig[0, 1].style(accent="#a855f7", accent_side="right").cohere(
        x,
        y,
        fs=fs,
        nfft=256,
        fmax=950.0,
        peaks=2,
        color="#a855f7",
        card_title="Coherence Cxy(f)",
    )
    c1.threshold(y=0.75, label="Coherent > 0.75", color="#10b981", linestyle="dashed")
    return fig


def _build_spectrum_thumb() -> Any:
    import math
    import fluxio as fx

    fs = 1024.0
    n = 256
    # Damped multi-tone pulse shifted by 10 samples -> clean magnitude peaks + linear phase slope
    sig = []
    for i in range(n):
        t = (i - 10) / fs
        env = math.exp(-5.0 * (i / n))
        sig.append(
            env
            * (
                1.0 * math.cos(2.0 * math.pi * 110.0 * t)
                + 0.55 * math.cos(2.0 * math.pi * 260.0 * t)
                + 0.30 * math.cos(2.0 * math.pi * 390.0 * t)
            )
        )

    fig = fx.Figure(
        rows=1,
        cols=3,
        title="Spectrum — Magnitude, Unwrapped Phase & Wrapped Angle",
        size=(760, 428),
        theme="dark",
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="top").magnitude_spectrum(
        sig,
        fs=fs,
        fmax=480.0,
        peaks=3,
        color="#38bdf8",
        card_title="Magnitude |X(f)|",
    )
    fig[0, 1].style(accent="#f59e0b", accent_side="top").phase_spectrum(
        sig,
        fs=fs,
        fmax=480.0,
        color="#f59e0b",
        card_title="Phase (Unwrapped)",
    )
    fig[0, 2].style(accent="#f43f5e", accent_side="top").angle_spectrum(
        sig,
        fs=fs,
        fmax=480.0,
        units="deg",
        color="#f43f5e",
        card_title="Angle (Wrapped °)",
    )
    return fig


def _build_correlogram_thumb() -> Any:
    import math
    import random
    import fluxio as fx

    rng = random.Random(23)
    n = 260
    sig_per = [
        math.sin(2.0 * math.pi * i / 18.0) + 0.35 * math.cos(2.0 * math.pi * i / 9.0) + rng.gauss(0.0, 0.2)
        for i in range(n)
    ]
    base = [rng.gauss(0.0, 1.0) for _ in range(n + 20)]
    y_ref = base[:n]
    x_del = [0.0] * 12 + [v + rng.gauss(0.0, 0.35) for v in base[: n - 12]]

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Correlogram — Autocorrelation (acorr) & Cross-Correlation (xcorr)",
        size=(760, 428),
        theme="dark",
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").acorr(
        sig_per,
        maxlags=36,
        color="#38bdf8",
        card_title="Autocorrelation (Period = 18)",
    )
    fig[0, 1].style(accent="#10b981", accent_side="right").xcorr(
        x_del,
        y_ref,
        maxlags=26,
        color="#10b981",
        card_title="Cross-Correlation (Delay = +12)",
    )
    return fig


def _build_polar_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=3,
        title="Polar — Wind Rose, Polar Scatter & Antenna Lobes",
        size=(760, 428),
        theme="dark",
    )

    # 1. Stacked Wind Rose (compass, North-clockwise, trapezoidal sectors)
    ang_deg = [i * 30.0 for i in range(12)]
    w_base = [2.4, 3.8, 4.6, 3.1, 1.9, 1.4, 1.8, 2.6, 3.4, 4.2, 3.0, 2.2]
    w_gust = [1.0, 1.8, 2.2, 1.2, 0.7, 0.5, 0.8, 1.1, 1.5, 1.9, 1.2, 0.9]
    rose = fig[0, 0].style(accent="#38bdf8", accent_side="top").bar(
        ang_deg,
        w_base,
        projection="polar",
        theta_unit="deg",
        theta_zero="N",
        clockwise=True,
        compass=True,
        inner_radius=0.14,
        color="#38bdf8",
        label="5-15 kt",
        card_title="Wind Rose",
    )
    rose.bar(ang_deg, w_gust, bottom=w_base, color="#f59e0b", label="15+ kt")

    # 2. Polar Scatter (points grow and shift color outward along radius)
    sc_th = [i * 0.42 for i in range(36)]
    sc_r = [0.6 + 0.12 * i for i in range(36)]
    sc_s = [2.8 + 0.24 * i for i in range(36)]
    fig[0, 1].style(accent="#f43f5e", accent_side="top").scatter(
        sc_th,
        sc_r,
        s=sc_s,
        c=sc_r,
        cmap="plasma",
        projection="polar",
        card_title="Polar Scatter",
    )

    # 3. Polar Curves (superposed filled radiation lobes + radial threshold)
    th = [2.0 * math.pi * i / 120 for i in range(121)]
    r1 = [1.0 + 0.65 * math.cos(3.0 * t) for t in th]
    r2 = [0.75 + 0.40 * math.sin(2.0 * t) for t in th]
    p2 = fig[0, 2].style(accent="#10b981", accent_side="top").plot(
        th,
        r1,
        projection="polar",
        fill=True,
        color="#10b981",
        label="Main",
        card_title="Antenna Lobes",
    )
    p2.plot(th, r2, fill=True, color="#a855f7", label="Side")
    p2.threshold(r=1.35, label="Gain", color="#f43f5e")
    return fig


def _build_loglog_thumb() -> Any:
    import math
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=3,
        title="Log & Custom Scales — semilogy, semilogx (base=2) & loglog",
        size=(760, 428),
        theme="dark",
    )

    # 1. semilogy: f(x)=x bends like a log while exp(0.15x) becomes a straight line!
    xs1 = [float(i) for i in range(1, 31)]
    p0 = fig[0, 0].style(accent="#38bdf8", accent_side="top").semilogy(
        xs1,
        [math.exp(0.18 * x) for x in xs1],
        color="#38bdf8",
        label="exp(0.18x)",
        card_title="semilogy() (base 10)",
        xlabel="x",
        ylabel="y (log10)",
    )
    p0.plot(xs1, xs1, color="#f59e0b", label="f(x) = x")

    # 2. semilogx(base=2): doubling X steps (1, 2, 4, 8, 16, 32, 64)
    xs2 = [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0]
    fig[0, 1].style(accent="#10b981", accent_side="top").semilogx(
        xs2,
        [12.0, 23.0, 42.0, 68.0, 84.0, 93.0, 97.0],
        base=2,
        marker="circle",
        fill=True,
        color="#10b981",
        card_title="semilogx(base=2)",
        xlabel="Batch Size (×2)",
        ylabel="Throughput %",
    )

    # 3. loglog: power laws x^0.5, x, x^2 become straight lines
    xs3 = [10.0 ** (i / 12.0) for i in range(0, 37)]
    p2 = fig[0, 2].style(accent="#a855f7", accent_side="top").loglog(
        xs3,
        [x * x for x in xs3],
        color="#f43f5e",
        label="x²",
        card_title="loglog() Power Laws",
        xlabel="N (log10)",
        ylabel="Ops (log10)",
    )
    p2.plot(xs3, xs3, color="#a855f7", label="x")
    p2.plot(xs3, [math.sqrt(x) for x in xs3], color="#38bdf8", label="x^0.5")
    return fig


def _build_axline_thumb() -> Any:
    import math
    import fluxio as fx

    xs = [float(i) for i in range(11)]
    ys = [0.45 * x + 0.75 * math.sin(x * 0.9) for x in xs]

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Reference Lines, Segments & Spans (with fx.infty)",
        size=(760, 428),
        theme="dark",
    )

    p0 = fig[0, 0].style(accent="#38bdf8", accent_side="left").plot(
        xs,
        ys,
        color="#38bdf8",
        label="Signal",
        card_title="axhline, axvline, axline & Spans",
        xlabel="x",
        ylabel="y",
    )
    p0.axhspan(3.6, fx.infty, label="Alert > 3.6", color="#f43f5e", alpha=0.14)
    p0.axvspan(4.0, 6.0, label="Window", color="#a855f7", alpha=0.12)
    p0.axhline(2.0, label="Target", color="#f59e0b")
    p0.axvline(5.0, label="Cutoff", color="#a855f7")
    p0.axline((0.0, 0.0), slope=0.45, label="Trend", color="#10b981")

    fig[0, 1].style(accent="#10b981", accent_side="right").scatter(
        xs,
        ys,
        color="#38bdf8",
        card_title="hlines, vlines & Half-Infinite Rays",
        xlabel="x",
        ylabel="y",
    )
    fig[0, 1].hlines([1.0, 3.0], xmin=[1.0, 4.5], xmax=[4.0, "infinite"], color="#f59e0b", label="H-Rays")
    fig[0, 1].vlines([2.0, 8.0], ymin="-infty", ymax=[1.8, 3.9], color="#10b981", label="V-Rays")
    fig[0, 1].axline((1.0, 0.4), (9.0, 4.0), color="#f43f5e", linestyle="dotted", label="2-Point Line")
    return fig


def _build_state_timeline_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(1, 1, title="StateTimeline — Continuous States + Translucent Forecast", size=(760, 428), theme="dark")
    fig.style(accent="#38bdf8", accent_side="left").state_timeline(
        {
            "API": [(0, 5, "OK"), (5, 7, "WARN"), (7, 12, "OK")],
            "Worker": [(0, 3, "IDLE"), (3, 9, "OK"), (9, 11, "ERR"), (11, 12, "WARN")],
            "DB": [(0, 12, "OK")],
            "Cache": [(0, 8, "OK"), (8, 10, "MAINT"), (10, 12, "OK")],
        },
        prediction={
            "API": [(12, 16, "OK")],
            "Worker": [(12, 14, "OK"), (14, 16, "IDLE")],
            "DB": [(12, 16, "OK")],
            "Cache": [(12, 15, "OK"), (15, 16, "WARN")],
        },
        icons=[
            fx.Icon.lucide("globe", force_color="#38bdf8"),
            fx.Icon.lucide("cpu", force_color="#a855f7"),
            fx.Icon.lucide("database", force_color="#22c55e"),
            fx.Icon.lucide("zap", force_color="#f59e0b"),
        ],
        unit="h",
        label="Cluster State Timeline",
    )
    return fig


def _build_status_history_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(1, 1, title="StatusHistory — Periodic Health Grid + Forecast", size=(760, 428), theme="dark")
    fig.style(accent="#22c55e", accent_side="left").status_history(
        {
            "Gateway": ["OK", "OK", "OK", "WARN", "OK", "OK", "OK"],
            "Auth": ["OK", "OK", "ERR", "WARN", "OK", "OK", "OK"],
            "Inference": ["OK", "WARN", "WARN", "OK", "OK", "ERR", "WARN"],
            "Storage": ["OK", "OK", "OK", "OK", "OK", "OK", "OK"],
        },
        prediction={
            "Gateway": ["OK", "OK", "OK"],
            "Auth": ["OK", "OK", "WARN"],
            "Inference": ["OK", "OK", "OK"],
            "Storage": ["OK", "OK", "OK"],
        },
        x=["09h", "10h", "11h", "12h", "13h", "14h", "15h"],
        prediction_x=["16h", "17h", "18h"],
        show_values=True,
        icons=[
            fx.Icon.lucide("globe", force_color="#38bdf8"),
            fx.Icon.lucide("shield", force_color="#a855f7"),
            fx.Icon.lucide("cpu", force_color="#f59e0b"),
            fx.Icon.lucide("hard-drive", force_color="#22c55e"),
        ],
        label="Service Health Checks",
    )
    return fig


def _build_candlestick_thumb() -> Any:
    import fluxio as fx

    hist = [
        ("D1", 102, 106, 99, 105, 1120),
        ("D2", 105, 110, 103, 108, 1480),
        ("D3", 108, 111, 104, 106, 1050),
        ("D4", 106, 109, 101, 102, 1340),
        ("D5", 102, 108, 100, 107, 1620),
        ("D6", 107, 114, 106, 113, 1950),
        ("D7", 113, 117, 110, 115, 1740),
        ("D8", 115, 116, 109, 111, 1280),
        ("D9", 111, 118, 110, 117, 2100),
    ]
    pred = [
        ("D10", 117, 122, 115, 120, 1850),
        ("D11", 120, 124, 117, 122, 1680),
        ("D12", 122, 126, 119, 125, 1790),
    ]
    fig = fx.Figure(1, 1, title="Candlestick — Japanese OHLC + Translucent Forecast", size=(760, 428), theme="dark")
    fig.style(accent="#38bdf8", accent_side="left").candlestick(
        hist,
        prediction=pred,
        ma=[3, 5],
        show_volume=True,
        unit="$",
        label="NVDA · Daily OHLC",
    )
    return fig


def _build_gauge_thumb() -> Any:
    import fluxio as fx

    ths = {0: "#22c55e", 70: "#f59e0b", 85: "#ef4444"}
    fig = fx.Figure(
        1,
        2,
        title="Unified Gauge — Concentric Comparator & Retro LCD Bar",
        size=(760, 428),
        theme="dark",
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").gauge(
        {"Target": 78, "Node A": 64, "Node B": 91, "Node C": 52},
        min=0,
        max=100,
        unit="%",
        reference="Target",
        label="Concentric Comparator",
    )
    fig[0, 1].style(accent="#22c55e", accent_side="right").bar_gauge(
        {"CPU": 48, "RAM": 74, "GPU": 91, "NVMe": 34},
        min=0,
        max=100,
        unit="%",
        bar_style="lcd",
        thresholds=ths,
        icons=[
            fx.Icon.lucide("cpu", force_color="#22c55e"),
            fx.Icon.lucide("database", force_color="#f59e0b"),
            fx.Icon.lucide("zap", force_color="#ef4444"),
            fx.Icon.lucide("hard-drive", force_color="#38bdf8"),
        ],
        label="Cluster Resources",
    )
    return fig


def _build_table_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        1,
        2,
        title="Editable Table <-> Live Curve Fitting",
        size=(760, 428),
        theme="dark",
    )
    tbl = fig[0, 0].style(accent="#38bdf8", accent_side="left").table(
        columns=["x", "y"],
        data=[[0, 1], [1, 2], [2, 5], [3, 10]],
        editable=True,
        add_rows=True,
        label="Control Points",
    )
    fig[0, 1].style(accent="#22c55e", accent_side="right").plot(
        tbl["x"],
        tbl["y"],
        fit="auto",
        show_equation=True,
        label="f(x) Fit",
        xlabel="x",
        ylabel="y",
    )
    return fig


def _build_broken_barh_thumb() -> Any:
    import fluxio as fx

    ic_py = fx.Icon.brand("python", badge="#ffffff")
    fig = fx.Figure(
        title="BrokenBarh — Gantt Schedule, Icons & Milestones",
        size=(760, 428),
        theme="dark",
    )
    g = fig.style(accent="#38bdf8", accent_side="left").broken_barh(
        {
            "Design": [
                {"start": 0, "duration": 2.5, "label": "Specs", "color": "#a855f7", "progress": 1.0, "group": "Design"},
                {"start": 3.5, "duration": 2.0, "label": "Review", "color": "#a855f7", "progress": 0.85, "group": "Design"},
            ],
            "Backend": [
                {"start": 1.5, "duration": 4.5, "label": "Core API", "color": "#38bdf8", "progress": 0.75, "icon": ic_py, "group": "Engineering"},
                {"start": 6.8, "duration": 2.0, "label": "Hardening", "color": "#38bdf8", "progress": 0.3, "group": "Engineering"},
            ],
            "Frontend": [
                {"start": 2.5, "duration": 5.0, "label": "Canvas UI", "color": "#10b981", "progress": 0.65, "group": "Engineering"},
            ],
            "QA & Release": [
                {"start": 6.0, "duration": 3.5, "label": "E2E & GA", "color": "#f59e0b", "progress": 0.35, "group": "QA"},
            ],
        },
        milestones=[
            {"x": 2.5, "lane": "Design", "label": "Spec Freeze", "symbol": "diamond", "color": "#f59e0b"},
            {"x": 6.0, "lane": "Backend", "label": "Beta Cut", "symbol": "star", "color": "#38bdf8"},
            {"x": 9.5, "lane": "QA & Release", "label": "GA Launch", "symbol": "flag", "color": "#f43f5e", "vline": True},
        ],
        card_title="Q4 Launch Schedule",
        xlabel="Week",
        unit="wk",
    )
    g.axvline(5.5, label="Today", color="#f59e0b")
    return fig


def _build_tex_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="LaTeX Equations, Matrices & Proofs (Zero Dependencies)",
        size=(760, 428),
        theme="dark",
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").tex(
        [
            r"\int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}",
            r"\sum_{k=1}^{n} k = \frac{n(n+1)}{2}",
            r"\begin{pmatrix} \cos\theta & -\sin\theta \\ \sin\theta & \cos\theta \end{pmatrix} \vec{v}",
        ],
        label="Classic Identities & Matrices",
        align="center",
        font_size=19.0,
        colors=["#38bdf8", "#10b981", "#f59e0b"],
    )
    fig[0, 1].style(accent="#a855f7", accent_side="right").tex(
        [
            r"f(x) = 5x + 2",
            r"f(0) = 2",
            r"f(5) = 27",
            r"\forall\, x \in \mathbb{R},\; f'(x) = 5",
        ],
        label="Function & Step-by-Step Proof",
        align="left",
        font_size=18.0,
        numbered=True,
        notes=["Definition", "Origin", "Sample", "Derivative"],
        highlight=2,
    )
    return fig


def _build_tex_calculator_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Interactive TexCalculator <-> Live Plot",
        size=(760, 428),
        theme="dark",
    )
    calc = fig[0, 0].style(accent="#38bdf8", accent_side="left").tex_calculator(
        [
            (r"f(x) = ", True, "0.5x^2 - 2"),
            (r"f(0) = ", False),
            (r"f(3) = ", False),
            (r"\int_0^3 f(x)\,dx = ", False),
        ],
        add=True,
        label="Edit f(x) Live",
        font_size=18.0,
    )
    fig[0, 1].style(accent="#10b981", accent_side="right").plot(
        calc,
        xlim=(-4.0, 4.0),
        color="#38bdf8",
        card_title="Reactive Linked Curve",
        xlabel="x",
        ylabel="f(x)",
    )
    return fig


def _build_radar_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Radar — Multi-Series Spiderweb, Icons & Smooth Sonar",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )

    icons = [
        fx.Icon.lucide("lock", badge="#1e293b", force_color="#38bdf8"),
        fx.Icon.lucide("wifi", badge="#1e293b", force_color="#10b981"),
        fx.Icon.lucide("shield", badge="#1e293b", force_color="#a855f7"),
        fx.Icon.lucide("cpu", badge="#1e293b", force_color="#f97316"),
        fx.Icon.lucide("eye", badge="#1e293b", force_color="#eab308"),
    ]
    fig[0, 0].style(accent="#38bdf8", accent_side="left").radar(
        ["Auth", "Net", "Crypto", "CPU", "Logs"],
        {
            "Legacy": [28, 46, 22, 38, 19],
            "Hardened": [92, 88, 95, 84, 90],
        },
        color=["#f43f5e", "#10b981"],
        icon=icons,
        rlim=(0, 100),
        unit="%",
        card_title="Polygon Web + Icons + SLA",
    ).threshold(78, label="SLA", color="#f59e0b")

    fig[0, 1].style(accent="#a855f7", accent_side="right").radar(
        ["Latency", "Uptime", "RPS", "Energy", "Safety"],
        {
            "v1": [125.0, 96.8, 420.0, 62.0, 6.8],
            "v2": [22.0, 99.7, 910.0, 91.0, 9.4],
        },
        ranges={
            "Latency": (200.0, 0.0, " ms"),
            "Uptime": (95.0, 100.0, "%"),
            "RPS": (0.0, 1000.0, ""),
            "Energy": (0.0, 100.0, "%"),
            "Safety": (0.0, 10.0, "/10"),
        },
        color=["#38bdf8", "#a855f7"],
        grid_shape="circle",
        curve="smooth",
        card_title="Smooth Sonar + Multi-Ranges",
    )
    return fig


def _build_pavage_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Pavage — Escher Monkey Tessellation & Constructive Tile Auto-Checker",
        size=(1040, 460),
        theme="dark",
    )
    fig[0, 0].style(accent="#facc15", accent_side="left").pavage(
        "escher_monkey",
        repeat=(4, 3),
        show_vectors=True,
        editable=True,
        card_title="Escher Monkeys (v₁, v₂ + Live Handles)",
    )
    fig[0, 1].style(accent="#38bdf8", accent_side="left").pavage(
        "escher_bird",
        repeat=(4, 3),
        colors=["#0ea5e9", "#6366f1", "#14b8a6", "#f43f5e"],
        show_vectors=False,
        card_title="Escher Flying Birds (100% Valid)",
    )
    return fig


def _build_model_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=3,
        title="Model3D — Wireframe, Isometric & Rainbow Textured Meshes",
        size=(1060, 440),
        theme="dark",
    )
    fig[0, 0].style(accent="#38bdf8", accent_side="left").model(
        "cube",
        mode="wireframe",
        projection="isometric",
        exposition="static",
        linewidth=2.0,
        card_title="1. Wireframe Cube (Static)",
    )
    fig[0, 1].style(accent="#a855f7", accent_side="left").model(
        "cube",
        mode="solid",
        texture="rainbow",
        projection="isometric",
        exposition="rotate",
        card_title="2. Rainbow Cube (Rotate)",
    )
    fig[0, 2].style(accent="#10b981", accent_side="left").model(
        "torus",
        mode="both",
        texture="rainbow",
        edge_color="#0f172a",
        linewidth=0.7,
        exposition="fix",
        card_title="3. Rainbow Torus (Fix/Orbit)",
    )
    return fig


def _build_flame_graph_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=1,
        title="FlameGraph & Icicle — Interactive Call-Stack Profiling (Click to Zoom)",
        size=(960, 500),
        theme="dark",
    )
    stacks = {
        "app.main;torch.train;torch.forward;cuda.matmul": 145,
        "app.main;torch.train;torch.forward;cuda.softmax": 35,
        "app.main;torch.train;torch.backward;cuda.grad_matmul": 190,
        "app.main;torch.train;optim.adamw_step": 55,
        "app.main;io.dataloader;io.decode_jpeg": 45,
        "app.main;io.dataloader;numpy.normalize": 20,
    }
    fig[0, 0].style(accent="#f59e0b", accent_side="left").flame_graph(
        stacks,
        direction="icicle",
        palette="package",
        unit="ms",
        card_title="PyTorch Training Step — Module-Colored Icicle View",
    )
    return fig


def _build_traces_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=1,
        title="Traces & Waterfall — Hierarchical Spans, Links & Critical Path",
        size=(960, 520),
        theme="dark",
    )
    tr = fig[0, 0].style(accent="#38bdf8", accent_side="left").traces(
        unit="ms",
        card_title="RAG Inference Request (POST /chat)",
    )
    tr.span(
        "req",
        "POST /chat",
        start=0,
        duration=420,
        service="gateway",
        description="Incoming user chat completion request",
        link="https://grafana.com",
        icon=fx.Icon.lucide("globe", force_color=True),
    )
    tr.span("auth", "auth.verify", start=4, duration=42, parent="req", service="auth", description="JWT verification")
    tr.span("rag", "rag.search", start=48, duration=178, parent="req", service="retrieval", description="Hybrid dense + BM25 search")
    tr.span("emb", "embed.query", start=52, duration=58, parent="rag", service="gpu", description="BGE-M3 embedding on GPU")
    tr.span(
        "db",
        "qdrant.knn",
        start=112,
        duration=112,
        parent="rag",
        service="vector-db",
        status="warn",
        description="High p99 latency on shard-3",
        link="https://qdrant.tech",
    )
    tr.span("llm", "llm.generate", start=230, duration=190, parent="req", service="inference", description="vLLM streaming generation")
    tr.span("prefill", "vllm.prefill", start=232, duration=38, parent="llm", service="inference")
    tr.span("decode", "vllm.decode", start=270, duration=148, parent="llm", service="inference")
    return fig


def _build_node_graph_thumb() -> Any:
    import fluxio as fx

    fig = fx.Figure(
        rows=1,
        cols=1,
        title="NodeGraph — Segmented Network Topology, Zones & Live Flows",
        size=(760, 428),
    )
    fig.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        radius=20,
    )
    g = fig[0, 0].style(accent="#38bdf8", accent_side="left").node_graph(
        layout="layered",
        direction="LR",
        card_title="DMZ / Core Segmentation & Lateral Pivot Path",
    )
    g.zone("dmz", label="DMZ (VLAN 10)", color="#38bdf8")
    g.zone("core", label="Internal Core (VLAN 20)", color="#a855f7")

    g.node(
        "inet",
        "WAN Edge",
        shape="circle",
        icon=fx.Icon.lucide("globe", force_color=True),
        color="#38bdf8",
        status="ok",
    )
    g.node(
        "waf",
        "WAF Proxy",
        subtitle="10.0.10.4 :443",
        zone="dmz",
        status="ok",
        icon=fx.Icon.lucide("shield", force_color=True),
    )
    g.node(
        "vpn",
        "Legacy VPN",
        subtitle="10.0.10.9 :1194",
        zone="dmz",
        status="warn",
        icon=fx.Icon.lucide("key", force_color=True),
    )
    g.node(
        "api",
        "API Cluster",
        subtitle="10.0.20.15",
        zone="core",
        status="ok",
        icon=fx.Icon.lucide("server", force_color=True),
    )
    g.node(
        "plc",
        "Cold-Room PLC",
        subtitle="10.0.20.88 :502",
        zone="core",
        status="crit",
        icon=fx.Icon.lucide("cpu", force_color=True),
    )

    g.edge("inet", "waf", label="TLS 1.3", color="#38bdf8", animate=True)
    g.edge("inet", "vpn", label="UDP :1194", color="#f59e0b", linestyle="dashed")
    g.edge("waf", "api", label="mTLS", color="#10b981", animate=True)
    g.edge("vpn", "plc", label="Pivot :502", color="#f43f5e", linestyle="dashed", animate=True)
    g.edge("api", "plc", label="MQTT", color="#a855f7")
    return fig


GALLERY_ENTRIES: tuple[GalleryEntry, ...] = (
    GalleryEntry(
        slug="plot",
        title="Plot — Curves, stackplot & fill_between",
        family="Axis2D",
        category="1. Basic 1D / 2D Charts",
        accent_class="fx-cyan",
        summary="Multi-series curves, Grafana stacked areas (stackplot), confidence bands (fill_between / fill_betweenx), and Braille TUI.",
        builder=_build_plot_thumb,
    ),
    GalleryEntry(
        slug="scatter",
        title="Scatter — fig.scatter()",
        family="Axis2D",
        category="1. Basic 1D / 2D Charts",
        accent_class="fx-purple",
        summary="Point clouds with variable size/color/shape, custom SVG icons (fx.Icon), and radial N-sector overlap fusion.",
        builder=_build_scatter_thumb,
    ),
    GalleryEntry(
        slug="bar",
        title="Bar & barh — fig.bar()",
        family="Axis2D",
        category="1. Basic 1D / 2D Charts",
        accent_class="fx-orange",
        summary="Unified vertical & horizontal bars (grouped, stacked, 100%, waterfall), Bar Chart Race, and brand logos.",
        builder=_build_bar_thumb,
    ),
    GalleryEntry(
        slug="stem",
        title="Stem — fig.stem()",
        family="Axis2D",
        category="1. Basic 1D / 2D Charts",
        accent_class="fx-cyan",
        summary="Discrete impulse & lollipop charts (vertical/horizontal, signed +/- colors, SHAP attributions, and custom icons).",
        builder=_build_stem_thumb,
    ),
    GalleryEntry(
        slug="step",
        title="Step & stairs — fig.step()",
        family="Axis2D",
        category="1. Basic 1D / 2D Charts",
        accent_class="fx-purple",
        summary="Unified staircase curves (where='post'|'pre'|'mid', ●─○ jump rings) and N+1 interval stairs histograms.",
        builder=_build_step_thumb,
    ),
    GalleryEntry(
        slug="hist",
        title="Hist — fig.hist()",
        family="Axis2D",
        category="2. Statistical Distributions",
        accent_class="fx-emerald",
        summary="1D statistical histograms (bar, stepfilled, step, stack, dodge), Silverman Gaussian KDE, cumulative CDF/survival, and thresholds.",
        builder=_build_hist_thumb,
    ),
    GalleryEntry(
        slug="hist2d",
        title="Hist2D — fig.hist2d()",
        family="Field2D",
        category="2. Statistical Distributions",
        accent_class="fx-cyan",
        summary="2D rectangular density histogram with top-down 2D heatmap default and interactive 3D extruded prism desynchronization.",
        builder=_build_hist2d_thumb,
    ),
    GalleryEntry(
        slug="hexbin",
        title="Hexbin — fig.hexbin()",
        family="Field2D",
        category="2. Statistical Distributions",
        accent_class="fx-purple",
        summary="2D pointy-top honeycomb histogram with flush borders, C reductions, hover-magnifying fx.Icon badges, and 3D basalt columns.",
        builder=_build_hexbin_thumb,
    ),
    GalleryEntry(
        slug="boxplot",
        title="Boxplot — fig.boxplot()",
        family="Axis2D",
        category="2. Statistical Distributions",
        accent_class="fx-orange",
        summary="Box-and-whisker & raincloud-lite jittered strip (points=True), sqrt(N) varwidth, 95% notches, precomputed SQL quantiles, and .switch() morphing.",
        builder=_build_boxplot_thumb,
    ),
    GalleryEntry(
        slug="violinplot",
        title="Violinplot — fig.violinplot()",
        family="Axis2D",
        category="2. Statistical Distributions",
        accent_class="fx-emerald",
        summary="Kernel density violins with embedded mini-boxplot / quartiles, split left-vs-right A/B comparisons, and half-violin raincloud plots.",
        builder=_build_violinplot_thumb,
    ),
    GalleryEntry(
        slug="errorbar",
        title="Errorbar — fig.errorbar()",
        family="Axis2D",
        category="2. Statistical Distributions",
        accent_class="fx-cyan",
        summary="Symmetric & asymmetric X/Y error bars with caps, confidence ribbons (band=True), 2D Pareto icon crosses, and .switch() morphing.",
        builder=_build_errorbar_thumb,
    ),
    GalleryEntry(
        slug="eventplot",
        title="Eventplot — fig.eventplot()",
        family="Axis2D",
        category="2. Statistical Distributions",
        accent_class="fx-purple",
        summary="Parallel event raster timelines with rounded track rails, pooled Gaussian KDE burst-rate header (rate=True), severity weights, and .switch() gliding.",
        builder=_build_eventplot_thumb,
    ),
    GalleryEntry(
        slug="ecdf",
        title="Ecdf — fig.ecdf()",
        family="Axis2D",
        category="2. Statistical Distributions",
        accent_class="fx-emerald",
        summary="Empirical CDF & survival curves (complementary=True) in staircase ('step') or R-style points + horizontal traits ('segments'), with DKW confidence bands.",
        builder=_build_ecdf_thumb,
    ),
    GalleryEntry(
        slug="pie",
        title="Pie & Donut — fig.pie()",
        family="Polar2D",
        category="2. Statistical Distributions",
        accent_class="fx-cyan",
        summary="Grafana-style modern Pie & Donut with live center KPI total, brand fx.Icon badges, spider callouts, and zero-teleportation fluid .update() morphing.",
        builder=_build_pie_thumb,
    ),
    GalleryEntry(
        slug="image",
        title="Image — fig.image()",
        family="Field2D",
        category="3. 2D Grids, Images & Scalar Fields",
        accent_class="fx-cyan",
        summary="Light file/PIL & Hard 2D/3D NumPy/tensor viewer with 3-mode optical Loupe ('fixed' callout, 'dynamic' 4-input bar, 'follow' cursor) and A/B split slider.",
        builder=_build_image_thumb,
    ),
    GalleryEntry(
        slug="colormesh",
        title="Colormesh — fig.colormesh()",
        family="Field2D",
        category="3. 2D Grids, Images & Scalar Fields",
        accent_class="fx-purple",
        summary="2D/3D pseudocolor quad mesh supporting non-uniform 1D axes, curvilinear 2D quads, NaN transparent holes, Gouraud shading, and in-cell annotations.",
        builder=_build_colormesh_thumb,
    ),
    GalleryEntry(
        slug="matrix",
        title="Matrix — fig.matrix()",
        family="Field2D",
        category="3. 2D Grids, Images & Scalar Fields",
        accent_class="fx-emerald",
        summary="Strict 2D real & complex algebraic matrix viewer with HLS domain coloring, triangle masking, and built-in linear algebra (+, @, .T, .H, .det(), .inv(), .dft()).",
        builder=_build_matrix_thumb,
    ),
    GalleryEntry(
        slug="sparse",
        title="Sparse — fig.sparse() & M.sparse",
        family="Field2D",
        category="3. 2D Grids, Images & Scalar Fields",
        accent_class="fx-cyan",
        summary="Modern sparsity pattern inspector with adaptive block-density aggregation, marginal spark-bars, structural diagnostics, and a Pandas-style Matrix.sparse accessor.",
        builder=_build_sparse_thumb,
    ),
    GalleryEntry(
        slug="contour",
        title="Contour & contourf — fig.contour()",
        family="Field2D",
        category="3. 2D Grids, Images & Scalar Fields",
        accent_class="fx-orange",
        summary="2D scalar field isolines (contour) and filled contour bands (contourf) with Marching Squares, inline clabel badges, native fx.Matrix support, and bilinear hover.",
        builder=_build_contour_thumb,
    ),
    GalleryEntry(
        slug="quiver",
        title="Quiver — fig.quiver()",
        family="Field2D",
        category="3. 2D Grids, Images & Scalar Fields",
        accent_class="fx-purple",
        summary="2D vector field arrows accepting fx.Matrix, 2D grids, or 1D scattered vectors with magnitude colormaps, normalize=True, pivot control, and Unicode TUI arrows.",
        builder=_build_quiver_thumb,
    ),
    GalleryEntry(
        slug="streamplot",
        title="Streamplot — fig.streamplot()",
        family="Field2D",
        category="3. 2D Grids, Images & Scalar Fields",
        accent_class="fx-cyan",
        summary="Continuous 2D flow streamlines integrated via bidirectional RK2 with Jobard-Lefer spacing masks, segment-by-segment speed colormapping, arrowheads, and linewidth='speed'.",
        builder=_build_streamplot_thumb,
    ),
    GalleryEntry(
        slug="triplot",
        title="Triplot — fig.triplot() & Sierpinski",
        family="Field2D",
        category="4. Unstructured Grids & Triangulation",
        accent_class="fx-emerald",
        summary="Unstructured 2D triangular meshes with pure-Python Bowyer-Watson Delaunay triangulation, recursive Sierpinski/midpoint subdivision, and 60 FPS mathematical LOD zoom.",
        builder=_build_triplot_thumb,
    ),
    GalleryEntry(
        slug="tricontour",
        title="Tricontour & tricontourf — fig.tricontour()",
        family="Field2D",
        category="4. Unstructured Grids & Triangulation",
        accent_class="fx-pink",
        summary="Unified unstructured isolines (tricontour) and filled contour bands (tricontourf) over irregular (x, y, z) clouds with Bowyer-Watson Delaunay, clabel badges, mesh/point overlays, and barycentric hover.",
        builder=_build_tricontour_thumb,
    ),
    GalleryEntry(
        slug="plot3d",
        title="Plot3D — fig.plot3d() & fig.plot(x, y, z)",
        family="Space3D",
        category="5. 3D Visualizations (Space3D)",
        accent_class="fx-cyan",
        summary="3D spatial curves, helices, and attractors with automatic 2D->3D detection on plot(x, y, z), per-segment colormapping, floor shadow traces, and 360° orbit.",
        builder=_build_plot3d_thumb,
    ),
    GalleryEntry(
        slug="scatter3d",
        title="Scatter3D — fig.scatter3d() & fig.scatter(x, y, z)",
        family="Space3D",
        category="5. 3D Visualizations (Space3D)",
        accent_class="fx-purple",
        summary="Depth-sorted 3D point clouds with automatic 2D->3D detection on scatter(x, y, z), perspective sizing, specular highlights, drop stems, and fx.Icon markers.",
        builder=_build_scatter3d_thumb,
    ),
    GalleryEntry(
        slug="surface",
        title="Surface3D — fig.surface(), wireframe() & trisurf()",
        family="Space3D",
        category="5. 3D Visualizations (Space3D)",
        accent_class="fx-emerald",
        summary="Unified 3D Lambert-shaded surfaces, 3D wireframes, and unstructured Bowyer-Watson Delaunay triangulated surfaces (trisurf) with optional projected floor contours.",
        builder=_build_surface_thumb,
    ),
    GalleryEntry(
        slug="bar3d",
        title="Bar3D — fig.bar3d()",
        family="Space3D",
        category="5. 3D Visualizations (Space3D)",
        accent_class="fx-amber",
        summary="3D shaded rectangular prism bar charts over 2D matrices or 1D (x, y, z) coordinates with camera back-face culling and categorical tick labels.",
        builder=_build_bar3d_thumb,
    ),
    GalleryEntry(
        slug="quiver3d",
        title="Quiver3D — fig.quiver3d() & fig.quiver(x, y, z, u, v, w)",
        family="Space3D",
        category="5. 3D Visualizations (Space3D)",
        accent_class="fx-cyan",
        summary="3D spatial vector fields with automatic 2D->3D detection on quiver(x, y, z, u, v, w), magnitude colormapping, unit-vector normalization, and depth-sorted 3D arrowheads.",
        builder=_build_quiver3d_thumb,
    ),
    GalleryEntry(
        slug="voxels",
        title="Voxels — fig.voxels()",
        family="Space3D",
        category="5. 3D Visualizations (Space3D)",
        accent_class="fx-pink",
        summary="3D volumetric voxel grids [nx][ny][nz] with 6-bit hidden interior face culling, directional shading, boolean/scalar/hex support, and exploded gap views.",
        builder=_build_voxels_thumb,
    ),
    GalleryEntry(
        slug="specgram",
        title="Specgram — fig.specgram() & AudioStream",
        family="Field2D",
        category="6. Signal Processing & Spectra",
        accent_class="fx-amber",
        summary="Time-frequency STFT and AI-ready Mel spectrograms with 2D heatmap <-> 3D waterfall view, zero-dependency FFT, and live mic/system PC AudioStream capture.",
        builder=_build_specgram_thumb,
    ),
    GalleryEntry(
        slug="psd",
        title="Psd — fig.psd() Welch Spectrum",
        family="Axis2D",
        category="6. Signal Processing & Spectra",
        accent_class="fx-cyan",
        summary="Welch Power Spectral Density (dB/Hz or linear) with zero-dependency FFT, automatic spectral peak annotations, multi-series comparison, thresholds, and live AudioStream input.",
        builder=_build_psd_thumb,
    ),
    GalleryEntry(
        slug="csd",
        title="CrossSpectrum — fig.csd() & fig.cohere()",
        family="Axis2D",
        category="6. Signal Processing & Spectra",
        accent_class="fx-purple",
        summary="Two-signal Welch Cross Spectral Density (|Pxy|) and Magnitude-Squared Coherence (Cxy in [0, 1]) with cross-phase tooltips, automatic peak badges, and threshold bands.",
        builder=_build_csd_thumb,
    ),
    GalleryEntry(
        slug="spectrum",
        title="Spectrum — Magnitude, Phase & Angle FFT",
        family="Axis2D",
        category="6. Signal Processing & Spectra",
        accent_class="fx-amber",
        summary="Single-signal FFT amplitude (magnitude_spectrum), continuous unwrapped phase (phase_spectrum), and wrapped angle (angle_spectrum) spectra with clean wrap segmentation.",
        builder=_build_spectrum_thumb,
    ),
    GalleryEntry(
        slug="correlogram",
        title="Correlogram — fig.acorr() & fig.xcorr()",
        family="Axis2D",
        category="6. Signal Processing & Spectra",
        accent_class="fx-emerald",
        summary="Lag-domain autocorrelation (acorr) and cross-correlation (xcorr) lollipop/bar correlograms with 95% statistical confidence bands and automatic period / delay lag callouts.",
        builder=_build_correlogram_thumb,
    ),
    GalleryEntry(
        slug="radar",
        title="Radar — fig.radar()",
        family="Polar2D",
        category="7. Polar & Projections",
        accent_class="fx-purple",
        summary="Multi-series polygonal or circular spider/radar chart with linear/smooth curves, heterogeneous/inverted axis ranges, fx.Icon spoke badges, and SLA thresholds.",
        builder=_build_radar_thumb,
    ),
    GalleryEntry(
        slug="polar",
        title="Polar — fig.polar() & projection='polar'",
        family="Polar2D",
        category="7. Polar & Projections",
        accent_class="fx-cyan",
        summary="Continuous (theta, r) polar coordinates supporting curves/lobes, stacked wind-rose sector bars, radius-scaled scatter clouds, compass mode, and radial threshold rings.",
        builder=_build_polar_thumb,
    ),
    GalleryEntry(
        slug="loglog",
        title="Log & Custom Scales — semilogx, semilogy, loglog",
        family="Axis2D",
        category="7. Polar & Projections",
        accent_class="fx-emerald",
        summary="Logarithmic (base 10, base 2 doubling, natural ln, custom base), symlog, sqrt, custom sequence, and arbitrary monotone callable axis scales across Canvas, Pillow, SVG & Terminal.",
        builder=_build_loglog_thumb,
    ),
    GalleryEntry(
        slug="axline",
        title="Reference Lines & Spans — axhline, axvline, axline, hlines, vlines, spans",
        family="Axis2D",
        category="7. Polar & Projections",
        accent_class="fx-amber",
        summary="Infinite horizontal/vertical/slanted guide lines (axhline, axvline, axline), bounded segments & half-infinite rays (hlines, vlines), and shaded bands (axhspan, axvspan) with fx.infty support.",
        builder=_build_axline_thumb,
    ),
    GalleryEntry(
        slug="broken_barh",
        title="BrokenBarh — fig.broken_barh()",
        family="Axis2D",
        category="7. Polar & Projections",
        accent_class="fx-cyan",
        summary="Horizontal broken-bar timelines & Gantt schedules with progress bars, per-lane/segment fx.Icon, symbolic milestones (diamond, star, flag), and sticky tooltips.",
        builder=_build_broken_barh_thumb,
    ),
    GalleryEntry(
        slug="table",
        title="Table — fig.table()",
        family="Scene",
        category="7. Polar & Projections",
        accent_class="fx-cyan",
        summary="Modern sortable & editable data tables with fx.Icon rows and live declarative Table <-> Plot/Scatter/Bar linking (1 pt constant -> line -> parabola -> cubic -> spline).",
        builder=_build_table_thumb,
    ),
    GalleryEntry(
        slug="number",
        title="Number — fig.number()",
        family="Indicator",
        category="8. Indicators & KPIs",
        accent_class="fx-emerald",
        summary="Single KPI metric card supporting static values, f(t) functions, generators, and classic/reverse/text variants.",
        builder=_build_number_thumb,
    ),
    GalleryEntry(
        slug="gauge",
        title="Gauge — fig.gauge() & fig.bar_gauge()",
        family="Indicator",
        category="8. Indicators & KPIs",
        accent_class="fx-emerald",
        summary="Unified radial arc/needle gauge (mode='radial') and horizontal/vertical basic, gradient, or segmented LCD bar gauge (mode='bar') with threshold coloring & fx.Icon.",
        builder=_build_gauge_thumb,
    ),
    GalleryEntry(
        slug="state_timeline",
        title="StateTimeline — fig.state_timeline()",
        family="Axis2D",
        category="9. Temporal States & Finance",
        accent_class="fx-amber",
        summary="Continuous state-transition timelines with semantic state colors, fx.Icon, Grafana legend filtering, and translucent prediction= forecast blocks.",
        builder=_build_state_timeline_thumb,
    ),
    GalleryEntry(
        slug="status_history",
        title="StatusHistory — fig.status_history()",
        family="Axis2D",
        category="9. Temporal States & Finance",
        accent_class="fx-amber",
        summary="Periodic discrete health/status history grid with rounded colored cells, fx.Icon, legend filtering, and translucent prediction= forecast columns.",
        builder=_build_status_history_thumb,
    ),
    GalleryEntry(
        slug="candlestick",
        title="Candlestick — fig.candlestick()",
        family="Axis2D",
        category="9. Temporal States & Finance",
        accent_class="fx-amber",
        summary="Japanese OHLC financial candlesticks with volume bars, moving averages, crosshair tooltips, and translucent prediction= forecast candles.",
        builder=_build_candlestick_thumb,
    ),
    GalleryEntry(
        slug="node_graph",
        title="NodeGraph — fig.node_graph()",
        family="Scene",
        category="10. Topology, Profiling & Cartography",
        accent_class="fx-purple",
        summary="Network topology & architecture graphs ('layered', 'force', 'circular') with VLAN/DMZ zones, 'card'/'circle' nodes, fx.Icon, animated packets, and live drag.",
        builder=_build_node_graph_thumb,
    ),
    GalleryEntry(
        slug="traces",
        title="Traces & Waterfall — fig.traces() / fig.waterfall()",
        family="Scene",
        category="10. Topology, Profiling & Cartography",
        accent_class="fx-cyan",
        summary="Hierarchical span waterfall with collapsible tree, descriptions, clickable external links, critical-path highlighting, service legend filter, and with tr.record() profiling.",
        builder=_build_traces_thumb,
    ),
    GalleryEntry(
        slug="flame_graph",
        title="FlameGraph — fig.flame_graph()",
        family="Scene",
        category="10. Topology, Profiling & Cartography",
        accent_class="fx-amber",
        summary="Interactive Flame & Icicle call-stack profiler with click-to-zoom, module/diff palettes, Ctrl+Click vscode:// source links, and built-in with fg.profile() cProfile capture.",
        builder=_build_flame_graph_thumb,
    ),
    GalleryEntry(
        slug="model",
        title="Model3D — fig.model()",
        family="Space3D",
        category="5. 3D Visualizations (Space3D)",
        accent_class="fx-purple",
        summary="3D mesh & procedural model viewer (.obj/.stl/.ply, NumPy arrays, primitives) with wireframe/solid/xray modes, isometric projection, rainbow textures, and static/fix/rotate exposition.",
        builder=_build_model_thumb,
    ),
    GalleryEntry(
        slug="pavage",
        title="Pavage — fig.pavage()",
        family="Scene",
        category="10. Topology, Profiling & Cartography",
        accent_class="fx-amber",
        summary="Escher-style 2D plane tessellations with constructive fx.Tile builder (.add/.subtract/.sculpt_edge), vector lattice gluing, mathematical auto-checker, and live handle sculpting.",
        builder=_build_pavage_thumb,
    ),
    GalleryEntry(
        slug="geomap",
        title="Geomap — fig.geomap()",
        family="Scene",
        category="10. Topology, Profiling & Cartography",
        accent_class="fx-cyan",
        summary="Global ('lowpoly' / 'realistic') & local ('streets' / 2.5D 'buildings') maps with country choropleths, teardrop fx.Icon pins, enriched bubbles, and A* routing.",
        builder=_build_geomap_thumb,
    ),
    GalleryEntry(
        slug="tex",
        title="Tex — fig.tex()",
        family="Scene",
        category="10. Topology, Profiling & Cartography",
        accent_class="fx-purple",
        summary="Zero-dependency LaTeX mathematical equation, matrix, and multi-line step-by-step proof renderer across Canvas, PNG, SVG, and Terminal.",
        builder=_build_tex_thumb,
    ),
    GalleryEntry(
        slug="tex_calculator",
        title="TexCalculator — fig.tex_calculator()",
        family="Scene",
        category="10. Topology, Profiling & Cartography",
        accent_class="fx-blue",
        summary="Interactive LaTeX formula editor & live calculator (default, edited, calculated, add=True) with 60 FPS reactive linking to Plot.",
        builder=_build_tex_calculator_thumb,
    ),
)


def generate_gallery_markdown() -> str:
    """Generate `docs/charts/index.md` displaying visual thumbnail cards grouped by category."""
    by_cat: dict[str, list[GalleryEntry]] = {}
    for entry in GALLERY_ENTRIES:
        by_cat.setdefault(entry.category, []).append(entry)

    lines: list[str] = [
        "# Visualizations Gallery",
        "",
        "Every preview below is **auto-generated directly by Python** (`uv run python -m fluxio.ai_docs`). Click any card to view its full signature, parameters, and copy-pasteable examples.",
        "",
    ]

    for cat, items in by_cat.items():
        lines.append(f"## {cat}")
        lines.append("")
        lines.append('<div class="fx-gallery">')
        for item in items:
            lines.append(
                f'  <a class="fx-gallery-card {item.accent_class}" href="{item.slug}/">\n'
                f'    <img class="fx-gallery-thumb" src="../assets/charts/{item.slug}.png" alt="{item.title}" />\n'
                f'    <div class="fx-gallery-body">\n'
                f'      <span class="fx-gallery-badge">{item.family}</span>\n'
                f'      <h3 class="fx-gallery-title">{item.title}</h3>\n'
                f'      <p class="fx-gallery-desc">{item.summary}</p>\n'
                f"    </div>\n"
                f"  </a>"
            )
        lines.append("</div>")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _build_visual_assets(
    only: Sequence[str] | None = None,
    skip_existing_media: bool = False,
) -> list[Path]:
    """Render chart thumbnails and web-optimized docs banner into `docs/assets/`."""
    charts_assets_dir = _DOCS_DIR / "assets" / "charts"
    charts_assets_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    only_set = (
        {s.strip().removesuffix(".md") for s in only if s.strip()} if only else None
    )

    # Copy/downscale `.github/assets/banner.webp` to `docs/assets/banner.webp` for instant page load
    src_banner = _REPO_ROOT / ".github" / "assets" / "banner.webp"
    dst_banner = _DOCS_DIR / "assets" / "banner.webp"
    if only_set is None and src_banner.exists() and not dst_banner.exists():
        with Image.open(src_banner) as im:
            target_w = min(1600, im.width)
            target_h = int(round(im.height * (target_w / im.width)))
            im.resize((target_w, target_h), resample=Image.Resampling.LANCZOS).save(
                dst_banner, format="WEBP", quality=86
            )
        written.append(dst_banner)

    for entry in GALLERY_ENTRIES:
        if only_set is not None and entry.slug not in only_set:
            continue
        out_png = charts_assets_dir / f"{entry.slug}.png"
        if skip_existing_media and out_png.exists() and only_set is None:
            continue
        vis = entry.builder()
        vis.save(out_png, scale=1.5)
        written.append(out_png)

    # Extra tutorial static & seamless-loop animated GIF assets
    if only_set is None and not skip_existing_media:
        _build_tutorial_and_animated_assets(charts_assets_dir, written)

    gallery_md_path = _DOCS_DIR / "charts" / "index.md"
    gallery_md_path.parent.mkdir(parents=True, exist_ok=True)
    gallery_md_path.write_text(generate_gallery_markdown(), encoding="utf-8")
    written.append(gallery_md_path)
    return written


def _build_tutorial_and_animated_assets(
    charts_assets_dir: Path,
    written: list[Path],
) -> None:
    import itertools
    import fluxio as fx

    # 1. Minimal 2-line examples
    min_plot = fx.Plot([12, 28, 19, 37, 31, 46], size=(720, 340))
    p_min_plot = charts_assets_dir / "tutorial_minimal_plot.png"
    min_plot.save(p_min_plot, scale=1.5)
    written.append(p_min_plot)

    min_num = fx.Number(42.5, unit="°C", label="Core Temp", size=(680, 280))
    p_min_num = charts_assets_dir / "tutorial_minimal_number.png"
    min_num.save(p_min_num, scale=1.5)
    written.append(p_min_num)

    # 2. Graphical `text` TUI variant preview
    tui_fig = fx.Figure(rows=1, cols=2, title="Variant 'text' — Graphical TUI", size=(760, 340))
    tui_fig.style(variant="text", accent="#38bdf8", accent_side="left")
    tui_fig[0, 0].number(43.8, unit="°C", precision=1, label="SoC RasPi", description="Nominal sensor")
    tui_fig[0, 1].style(accent="#34d399", accent_side="right").number(
        1280, unit="req/s", precision=0, label="API Rate", description="10s rolling mean"
    )
    p_tui = charts_assets_dir / "tutorial_text_variant.png"
    tui_fig.save(p_tui, scale=1.5)
    written.append(p_tui)

    # 3. Seamless 2-second animated GIF for `Number`
    num_anim = fx.Figure(rows=1, cols=2, title="Live KPI Stream", size=(720, 300), fps=14)
    num_anim.style(background=fx.Gradient(["#090d16", "#1e1b4b"], angle=135), radius=18)
    num_anim[0, 0].style(accent="#f97316", accent_side="left").number(
        lambda t: 850.0 + 110.0 * math.sin(2.0 * math.pi * t / 2.0),
        unit="°C",
        precision=1,
        label="Magma Temp",
    )
    num_anim[0, 1].style(variant="reverse", accent="#2563eb", accent_side="right").number(
        (i * 15 for i in itertools.count(1)),
        unit="pkt",
        precision=0,
        label="Network Packets",
    )
    p_num_gif = charts_assets_dir / "number_anim.gif"
    num_anim.save(p_num_gif, duration=2.0, fps=14, scale=0.85)
    written.append(p_num_gif)

    # 4. Seamless 2-second animated GIF for `Plot`
    w_xs = [i * 0.16 for i in range(42)]
    plot_anim = fx.Plot(
        lambda t: (
            w_xs,
            [math.sin(x - 2.0 * math.pi * t / 2.0) * math.cos(x * 0.28) for x in w_xs],
        ),
        label="Wave Mode",
        xlabel="Position (m)",
        ylabel="Displacement",
        ylim=(-1.15, 1.15),
        title="Travelling Wave Packet",
        size=(720, 340),
        fps=14,
    )
    plot_anim.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=18)
    plot_anim.plot(
        lambda t: (
            w_xs,
            [0.55 * math.cos(x * 1.3 + 2.0 * math.pi * t / 2.0) for x in w_xs],
        ),
        label="Counter-Wave",
        color="#f97316",
        linestyle="dashed",
        fill_alpha=0.04,
    )
    p_plot_gif = charts_assets_dir / "plot_anim.gif"
    plot_anim.save(p_plot_gif, duration=2.0, fps=14, scale=0.85)
    written.append(p_plot_gif)

    # 5. Seamless 2-second combined tutorial GIF (also copied to .github/assets/ for README.md!)
    tut_anim = fx.Figure(
        rows=1,
        cols=2,
        title="Live Sensor & Travelling Wave",
        size=(780, 330),
        fps=14,
    )
    tut_anim.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=18)
    tut_anim[0, 0].style(variant="reverse", accent="#059669", accent_side="left").number(
        lambda t: 850.0 + 95.0 * math.sin(2.0 * math.pi * t / 2.0),
        unit="°C",
        precision=1,
        label="Magma Chamber",
    )
    t_xs = [i * 0.18 for i in range(36)]
    tut_anim[0, 1].style(accent="#38bdf8", accent_side="right").plot(
        lambda t: (
            t_xs,
            [math.sin(x - 2.0 * math.pi * t / 2.0) * math.cos(x * 0.3) for x in t_xs],
        ),
        label="Seismic Wave",
        xlabel="Distance (km)",
        ylim=(-1.15, 1.15),
    )
    p_tut_gif = charts_assets_dir / "tutorial_live.gif"
    tut_anim.save(p_tut_gif, duration=2.0, fps=14, scale=0.85)
    written.append(p_tut_gif)

    gh_assets = _REPO_ROOT / ".github" / "assets"
    if gh_assets.exists():
        (gh_assets / "demo_04_live_plot.gif").write_bytes(p_tut_gif.read_bytes())

    # 6. Pixel-locked ANSI TrueColor Terminal SVGs (zero font misalignment in docs & README!)
    from .text_render import render_ansi_to_svg

    term_plot_xs = [i * 0.25 for i in range(28)]
    term_plot = fx.Plot(term_plot_xs, [math.sin(x) for x in term_plot_xs], label="sin(x)", xlabel="x")
    term_plot.plot(
        term_plot_xs,
        [math.cos(x) for x in term_plot_xs],
        label="cos(x)",
        linestyle="dashed",
        color="#f97316",
    )
    p_plot_term = charts_assets_dir / "plot_terminal.svg"
    p_plot_term.write_text(
        render_ansi_to_svg(term_plot.to_text(ansi=True, width=74), title="python3 — print(p)"),
        encoding="utf-8",
    )
    written.append(p_plot_term)

    term_num = fx.Number(
        99.95, unit="%", precision=2, label="Availability", description="SLA > 99.9%"
    ).style(accent="#34d399", accent_side="left")
    p_num_term = charts_assets_dir / "number_terminal.svg"
    p_num_term.write_text(
        render_ansi_to_svg(term_num.to_text(ansi=True, width=72), title="python3 — print(n)"),
        encoding="utf-8",
    )
    written.append(p_num_term)

    term_tut = fx.Plot([12, 28, 19, 37, 31, 46], label="Requests")
    p_tut_term = charts_assets_dir / "tutorial_terminal.svg"
    p_tut_term.write_text(
        render_ansi_to_svg(term_tut.to_text(ansi=True, width=74), title="python3 — print(p)"),
        encoding="utf-8",
    )
    written.append(p_tut_term)

    # Scatter animated GIF & terminal SVG
    scat_anim = fx.Scatter(
        lambda t: (
            [
                math.cos(2 * math.pi * k / 6 + 2 * math.pi * t / 2.0)
                * abs(math.cos(math.pi * t / 2.0))
                * 1.8
                for k in range(6)
            ],
            [
                math.sin(2 * math.pi * k / 6 + 2 * math.pi * t / 2.0)
                * abs(math.cos(math.pi * t / 2.0))
                * 1.8
                for k in range(6)
            ],
        ),
        s=15,
        color=["#38bdf8", "#06b6d4", "#d946ef", "#eab308", "#22c55e", "#ef4444"],
        marker=["circle", "diamond", "plus", "cross", "triangle", "square"],
        label="Converging Shapes",
        xlim=(-2.4, 2.4, 1.2),
        ylim=(-2.4, 2.4, 1.2),
        title="Orbiting & Fusing Multi-Shape Particles",
        size=(720, 350),
        fps=14,
    )
    scat_anim.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        accent="#a855f7",
        radius=18,
    )
    p_scat_gif = charts_assets_dir / "scatter_anim.gif"
    scat_anim.save(p_scat_gif, duration=2.0, fps=14, scale=0.85)
    written.append(p_scat_gif)

    scat_term = _build_scatter_thumb()
    p_scat_term = charts_assets_dir / "scatter_terminal.svg"
    p_scat_term.write_text(
        render_ansi_to_svg(scat_term.to_text(ansi=True, width=74), title="python3 — print(sc)"),
        encoding="utf-8",
    )
    written.append(p_scat_term)

    # Bar animated GIF & terminal SVG
    bar_anim = fx.barh(
        lambda t: (
            ["Core 0", "Core 1", "Core 2", "Core 3"],
            [52.0 + 38.0 * math.sin(2.0 * math.pi * t / 2.0 + k * 0.9) for k in range(4)],
        ),
        color=["#38bdf8", "#34d399", "#f97316", "#a855f7"],
        show_values=True,
        unit="%",
        precision=0,
        xlim=(0, 105, 25),
        title="Live Per-Core CPU Load (barh)",
        size=(720, 320),
        fps=14,
    )
    bar_anim.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        accent="#38bdf8",
        radius=18,
    )
    p_bar_gif = charts_assets_dir / "bar_anim.gif"
    bar_anim.save(p_bar_gif, duration=2.0, fps=14, scale=0.85)
    written.append(p_bar_gif)

    bar_term = fx.barh(
        {"Gemini": 92.6, "Claude": 89.4, "GPT": 88.1, "Mistral": 84.5},
        color=["#38bdf8", "#f97316", "#22c55e", "#a855f7"],
        unit="%",
        precision=1,
        card_title="AI Benchmark (barh)",
    )
    p_bar_term = charts_assets_dir / "bar_terminal.svg"
    p_bar_term.write_text(
        render_ansi_to_svg(bar_term.to_text(ansi=True, width=74), title="python3 — print(b)"),
        encoding="utf-8",
    )
    written.append(p_bar_term)

    # Stem animated GIF & terminal SVG
    stem_anim = fx.Stem(
        lambda t: (
            list(range(12)),
            [math.sin(k * 0.65 - 2.0 * math.pi * t / 2.0) * math.exp(-0.06 * k) for k in range(12)],
        ),
        color="signed",
        s=7,
        ylim=(-1.2, 1.2, 0.5),
        title="Live Modulated Impulse Train",
        size=(720, 320),
        fps=14,
    )
    stem_anim.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        accent="#38bdf8",
        radius=18,
    )
    p_stem_gif = charts_assets_dir / "stem_anim.gif"
    stem_anim.save(p_stem_gif, duration=2.0, fps=14, scale=0.85)
    written.append(p_stem_gif)

    stem_term = fx.Stem(
        {"ctx_len": 0.46, "top_p": 0.28, "dropout": -0.19, "temp": -0.37},
        orientation="h",
        color="signed",
        sort="desc",
        precision=2,
        card_title="SHAP Feature Attribution",
    )
    p_stem_term = charts_assets_dir / "stem_terminal.svg"
    p_stem_term.write_text(
        render_ansi_to_svg(stem_term.to_text(ansi=True, width=74), title="python3 — print(st)"),
        encoding="utf-8",
    )
    written.append(p_stem_term)

    # Step & stairs animated GIF & terminal SVG
    step_anim = fx.stairs(
        lambda t: [22.0 + 16.0 * math.sin(2.0 * math.pi * t / 2.0 + k * 0.85) for k in range(6)],
        edges=[0.0, 10.0, 25.0, 45.0, 70.0, 100.0, 140.0],
        fill=True,
        fill_alpha=0.26,
        color="#38bdf8",
        label="Active Requests",
        xlabel="Latency (ms)",
        ylim=(0, 44, 10),
        title="Live Streaming Latency Histogram (stairs)",
        size=(720, 320),
        fps=14,
    ).stairs(
        lambda t: [14.0 + 10.0 * math.cos(2.0 * math.pi * t / 2.0 + k * 0.7) for k in range(6)],
        edges=[0.0, 10.0, 25.0, 45.0, 70.0, 100.0, 140.0],
        fill=False,
        linestyle="dashed",
        color="#f97316",
        label="Baseline Canary",
    )
    step_anim.style(
        background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135),
        accent="#38bdf8",
        radius=18,
    )
    p_step_gif = charts_assets_dir / "step_anim.gif"
    step_anim.save(p_step_gif, duration=2.0, fps=14, scale=0.85)
    written.append(p_step_gif)

    step_term = fx.step(
        [0, 10, 20, 30, 40, 50],
        [1.0, 0.5, 0.25, 0.12, 0.06, 0.03],
        where="post",
        label="StepLR",
        xlabel="Epoch",
        card_title="Learning-Rate Step Schedule",
    )
    p_step_term = charts_assets_dir / "step_terminal.svg"
    p_step_term.write_text(
        render_ansi_to_svg(step_term.to_text(ansi=True, width=74), title="python3 — print(step)"),
        encoding="utf-8",
    )
    written.append(p_step_term)

    if gh_assets.exists():
        readme_tui = fx.Figure(
            rows=1,
            cols=2,
            title="Variante Texte (TUI / Console)",
            subtitle="Rendu identique dans une fenêtre graphique, Jupyter ou le terminal via print(fig)",
        )
        readme_tui.style(variant="text", accent="#38bdf8", accent_side="left")
        readme_tui[0, 0].number(
            43.8, unit="°C", precision=1, label="SoC RasPi", description="Capteur thermique nominal"
        )
        readme_tui[0, 1].style(accent="#34d399", accent_side="right").number(
            1280, unit="req/s", precision=0, label="Débit API", description="Moyenne glissante 10s"
        )
        (gh_assets / "demo_03_terminal.svg").write_text(
            render_ansi_to_svg(readme_tui.to_text(ansi=True, width=78), title="zsh — print(fig)"),
            encoding="utf-8",
        )


def _one_line_doc(obj: Any) -> str:
    doc = inspect.getdoc(obj) or ""
    return doc.strip().splitlines()[0].strip() if doc.strip() else ""


def _clean_type_str(ann: Any) -> str:
    text = ann if isinstance(ann, str) else getattr(ann, "__name__", repr(ann))
    text = text.replace("fluxio.protocol.NumberCell", "Number")
    text = re.sub(r"\bfluxio\.(?:[A-Za-z0-9_]+\.)*", "", text)
    text = text.replace("pathlib._local.Path", "Path").replace("pathlib.Path", "Path")
    text = text.replace(
        "int | float | collections.abc.Callable[[float], int | float] | collections.abc.Iterator[int | float]",
        "NumberSource",
    )
    text = re.sub(r"\bcollections\.abc\.", "", text)
    text = re.sub(r"\btyping\.", "", text)
    return text


def _clean_sig_str(sig: inspect.Signature) -> str:
    params_out: list[str] = []
    inserted_kw_star = False
    for p in sig.parameters.values():
        if p.name != "self" and p.name.startswith("_"):
            continue
        if p.kind == inspect.Parameter.KEYWORD_ONLY and not inserted_kw_star:
            params_out.append("*")
            inserted_kw_star = True
        if p.kind == inspect.Parameter.VAR_POSITIONAL:
            prefix = "*"
            inserted_kw_star = True
        elif p.kind == inspect.Parameter.VAR_KEYWORD:
            prefix = "**"
        else:
            prefix = ""

        piece = f"{prefix}{p.name}"
        if p.annotation is not inspect.Parameter.empty:
            piece += f": {_clean_type_str(p.annotation)}"
        if p.default is not inspect.Parameter.empty:
            d_repr = repr(p.default)
            if d_repr.startswith("<") and d_repr.endswith(">"):
                d_repr = "..."
            piece += f" = {d_repr}"
        params_out.append(piece)

    ret = ""
    if sig.return_annotation is not inspect.Signature.empty:
        ret = f" -> {_clean_type_str(sig.return_annotation)}"
    return f"({', '.join(params_out)}){ret}"


def _format_func_stub(name: str, fn: Any, indent: str = "") -> list[str]:
    sig = _clean_sig_str(inspect.signature(fn))
    doc = _one_line_doc(fn)
    lines: list[str] = []
    if doc:
        lines.append(f"{indent}def {name}{sig}:")
        lines.append(f'{indent}    """{doc}"""')
        lines.append(f"{indent}    ...")
    else:
        lines.append(f"{indent}def {name}{sig}: ...")
    return lines


def _format_class_stub(cls: type[Any]) -> list[str]:
    bases = [
        b.__name__
        for b in cls.__bases__
        if b is not object and not b.__name__.startswith("MutableMapping")
    ]
    base_str = f"({', '.join(bases)})" if bases else ""
    lines: list[str] = [f"class {cls.__name__}{base_str}:"]
    cls_doc = _one_line_doc(cls)
    if cls_doc:
        lines.append(f'    """{cls_doc}"""')

    if "__init__" in cls.__dict__:
        lines.extend(_format_func_stub("__init__", cls.__dict__["__init__"], indent="    "))
    if "__call__" in cls.__dict__:
        lines.extend(_format_func_stub("__call__", cls.__dict__["__call__"], indent="    "))
    if "__getitem__" in cls.__dict__:
        lines.extend(_format_func_stub("__getitem__", cls.__dict__["__getitem__"], indent="    "))
    if "__setitem__" in cls.__dict__:
        lines.extend(_format_func_stub("__setitem__", cls.__dict__["__setitem__"], indent="    "))

    for attr_name, attr_val in cls.__dict__.items():
        if attr_name.startswith("_"):
            continue
        if isinstance(attr_val, property) and attr_val.fget is not None:
            sig = _clean_sig_str(inspect.signature(attr_val.fget))
            ret = sig.split("->")[1].strip() if "->" in sig else "Any"
            lines.append("    @property")
            lines.append(f"    def {attr_name}(self) -> {ret}: ...")
        elif isinstance(attr_val, classmethod):
            if attr_name != "from_dict":
                lines.append("    @classmethod")
                lines.extend(_format_func_stub(attr_name, attr_val.__func__, indent="    "))
        elif inspect.isfunction(attr_val):
            lines.extend(_format_func_stub(attr_name, attr_val, indent="    "))

    if len(lines) == 1:
        lines.append("    ...")
    return lines


_INTERNAL_STUB_FUNCS = frozenset(
    {"render_spec_to_terminal", "resolve_cell_style", "resolve_theme"}
)


def generate_stub_pyi() -> str:
    """Introspect Fluxio's live public Python objects and emit a condensed, valid `.pyi` stub."""
    import fluxio as fx

    blocks: list[str] = [_STUB_HEADER.rstrip()]
    core_classes: list[type[Any]] = [
        fx.AudioStream,
        fx.Gradient,
        fx.BackgroundImage,
        fx.Icon,
        fx.MorphItem,
        fx.MatrixSparseAccessor,
        fx.TableColumnRef,
        fx.Node,
        fx.Edge,
        fx.Graph,
        fx.DAG,
        fx.Tree,
        fx.WalkStep,
        fx.GraphWalk,
        fx.Tile,
        fx.TilingCheck,
        fx.Segment,
        fx.Quad,
        fx.Triangle,
        fx.Circle,
        fx.Threshold,
        fx.ToolbarConfig,
        fx.Visual,
        fx.Indicator,
        fx.Axis2D,
        fx.Field2D,
        fx.Polar2D,
        fx.Space3D,
        fx.Scene,
    ]
    seen_cls = set(core_classes) | {fx.FigureStyle, fx.SubplotSlot, fx.Figure}
    level3_classes: list[type[Any]] = []
    for export_name in fx.__all__:
        obj = getattr(fx, export_name, None)
        if isinstance(obj, type) and issubclass(obj, fx.Visual) and obj not in seen_cls:
            seen_cls.add(obj)
            level3_classes.append(obj)
    classes = [*core_classes, *level3_classes, fx.FigureStyle, fx.SubplotSlot, fx.Figure]
    for cls in classes:
        blocks.append("\n".join(_format_class_stub(cls)))

    fn_lines: list[str] = []
    for export_name in fx.__all__:
        if export_name in _INTERNAL_STUB_FUNCS:
            continue
        fn_obj = getattr(fx, export_name, None)
        if inspect.isfunction(fn_obj):
            fn_lines.extend(_format_func_stub(export_name, fn_obj))
    blocks.append("\n".join(fn_lines))

    return "\n\n".join(blocks).rstrip() + "\n"


def _strip_visual_html_for_llm(md_text: str) -> str:
    """Strip YAML frontmatter, decorative HTML wrappers, and image tags to save LLM tokens."""
    # Strip YAML frontmatter
    if md_text.startswith("---\n"):
        end_fm = md_text.find("\n---\n", 4)
        if end_fm != -1:
            md_text = md_text[end_fm + 5 :]
    # Strip decorative <div class="fx-..."> ... </div> blocks
    md_text = re.sub(r'<div class="fx-[^"]*">.*?</div>\s*(?:</div>)?', "", md_text, flags=re.DOTALL)
    # Strip Markdown image embeds `![...](...){ ... }`
    md_text = re.sub(r"!\[[^\]]*\]\([^)]+\)(?:\{[^}]*\})?\n*", "", md_text)
    return md_text.strip()


def generate_llms_txt() -> str:
    """Generate the compact `llms.txt` index + rules + condensed `.pyi` signatures."""
    stub = generate_stub_pyi().strip()
    chart_pages = (
        [p for p in sorted((_DOCS_DIR / "charts").glob("*.md")) if p.name != "index.md"]
        if (_DOCS_DIR / "charts").exists()
        else []
    )
    chart_bullets = []
    for p in chart_pages:
        first_heading = next(
            (ln.lstrip("# ").strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.startswith("# ")),
            p.stem,
        )
        chart_bullets.append(f"- [{first_heading}](charts/{p.name})")
    charts_section = "\n".join(chart_bullets) if chart_bullets else "- [number()](charts/number.md)"

    return f"""# Fluxio

> Fluxio (`import fluxio as fx`) is a modern, lightweight, real-time Python + TypeScript `<canvas>` visualization library supporting desktop windows (`fx.show`), persistent Jupyter notebooks, ANSI TrueColor terminals (`print(fig)` / `fig.print()`), and headless exports (`.png`, `.svg`, `.gif`, `.mp4`, `.html`, `.txt`).

## Golden Rules for AI Code Generation

1. Create a standalone chart (`fx.Plot(...)`, `fx.Number(...)`) or a multi-cell grid (`fig = fx.Figure(rows=R, cols=C, title="...", theme="dark" | "light" | "presentation")`).
2. Customize global aesthetics with `fig.style(variant="classic" | "reverse" | "text", background=..., accent="#...", accent_side="left" | "right" | "top" | "bottom" | "none", radius=...)`.
3. Customize a single grid cell via `fig[row, col].style(...).plot(...)` or `fig[row, col].number(...)`.
4. Pass a static float/sequence, a time function `lambda t: ...`, or a Python generator `(x for x in ...)` to dynamic-capable widgets.
5. Display or export with `fx.show(fig)`, `fig` (last line in Jupyter), `print(fig)` / `fig.print()` (terminal), or `fig.save("out.png" | "out.svg" | "out.gif" | "out.mp4" | "out.html" | "out.txt")`.

## Documentation Index

- [Overview & Quickstart](index.md)
- [Step-by-Step Tutorial](tutorial.md)
- [Styling, Themes, Gradients & Variants](styling.md)
- [Architecture & 3-Level OOP Hierarchy](developer.md)
- [Outputs: Window, Jupyter, Terminal & Exports](outputs.md)
- [Visualizations Gallery](charts/index.md)
- [AI & Chatbot Integration](ai-integration.md)
- [Complete Documentation Bundle](llms-full.txt)

## Available Charts & Widgets

{charts_section}

## Condensed Python API Signatures (`fluxio.pyi`)

```python
{stub}
```
"""


def generate_llms_full_txt() -> str:
    """Generate `llms-full.txt` concatenating clean Markdown pages + condensed `.pyi` stub."""
    ordered_files: list[Path] = []
    for rel in ("index.md", "tutorial.md", "styling.md", "developer.md", "outputs.md"):
        p = _DOCS_DIR / rel
        if p.exists():
            ordered_files.append(p)
    if (_DOCS_DIR / "charts").exists():
        ordered_files.extend(
            p for p in sorted((_DOCS_DIR / "charts").glob("*.md")) if p.name != "index.md"
        )
    ai_p = _DOCS_DIR / "ai-integration.md"
    if ai_p.exists():
        ordered_files.append(ai_p)

    sections: list[str] = [
        "# Fluxio — Complete LLM Reference (`llms-full.txt`)",
        "## Condensed API Type Stub (`fluxio.pyi`)\n\n```python\n"
        + generate_stub_pyi().strip()
        + "\n```",
    ]
    for md_path in ordered_files:
        rel_name = md_path.relative_to(_DOCS_DIR).as_posix()
        body = _strip_visual_html_for_llm(md_path.read_text(encoding="utf-8"))
        if body:
            sections.append(f"---\n\n<!-- source: docs/{rel_name} -->\n\n{body}")

    return "\n\n".join(sections).rstrip() + "\n"


def build_all_ai_docs(
    *,
    only: Sequence[str] | None = None,
    skip_existing_media: bool = False,
) -> dict[str, Path]:
    """Render gallery thumbnails + write `charts/index.md`, `fluxio.pyi`, `llms.txt`, and `llms-full.txt`."""
    _ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    _DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (_DOCS_DIR / "charts").mkdir(parents=True, exist_ok=True)

    _build_visual_assets(only=only, skip_existing_media=skip_existing_media)

    stub = generate_stub_pyi()
    llms = generate_llms_txt()
    llms_full = generate_llms_full_txt()

    written: dict[str, Path] = {}
    targets = {
        "root_llms": (_REPO_ROOT / "llms.txt", llms),
        "root_llms_full": (_REPO_ROOT / "llms-full.txt", llms_full),
        "docs_llms": (_DOCS_DIR / "llms.txt", llms),
        "docs_llms_full": (_DOCS_DIR / "llms-full.txt", llms_full),
        "docs_pyi": (_DOCS_DIR / "fluxio.pyi", stub),
        "asset_llms": (_ASSETS_DIR / "llms.txt", llms),
        "asset_llms_full": (_ASSETS_DIR / "llms-full.txt", llms_full),
        "asset_pyi": (_ASSETS_DIR / "fluxio.pyi", stub),
    }
    for key, (path, content) in targets.items():
        path.write_text(content, encoding="utf-8")
        written[key] = path

    asset_charts = _ASSETS_DIR / "charts"
    asset_charts.mkdir(parents=True, exist_ok=True)
    for chart_md in sorted((_DOCS_DIR / "charts").glob("*.md")):
        if chart_md.name != "index.md":
            (asset_charts / chart_md.name).write_text(
                _strip_visual_html_for_llm(chart_md.read_text(encoding="utf-8")) + "\n",
                encoding="utf-8",
            )

    return written


def llm_context(
    mode: str = "compact",
    *,
    chart: str | None = None,
) -> str:
    """Return AI-optimized Fluxio documentation at runtime (`'compact'`, `'full'`, `'stub'`, or `chart='...'`)."""
    if chart is not None:
        clean = chart.strip().removesuffix(".md")
        asset_candidate = _ASSETS_DIR / "charts" / f"{clean}.md"
        if asset_candidate.exists():
            return asset_candidate.read_text(encoding="utf-8")
        doc_candidate = _DOCS_DIR / "charts" / f"{clean}.md"
        if doc_candidate.exists():
            return _strip_visual_html_for_llm(doc_candidate.read_text(encoding="utf-8")) + "\n"
        raise ValueError(f"Unknown Fluxio chart documentation: '{chart}'")

    if mode == "stub":
        p = _ASSETS_DIR / "fluxio.pyi"
        return p.read_text(encoding="utf-8") if p.exists() else generate_stub_pyi()
    if mode == "compact":
        p = _ASSETS_DIR / "llms.txt"
        return p.read_text(encoding="utf-8") if p.exists() else generate_llms_txt()
    if mode == "full":
        p = _ASSETS_DIR / "llms-full.txt"
        return p.read_text(encoding="utf-8") if p.exists() else generate_llms_full_txt()

    raise ValueError("Invalid mode. Expected 'compact', 'full', or 'stub'.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build Fluxio AI docs, .pyi stub, and gallery thumbnails.")
    parser.add_argument(
        "--only",
        nargs="*",
        default=None,
        help="Only regenerate gallery thumbnails for the given chart slugs (skips tutorial GIFs).",
    )
    parser.add_argument(
        "--skip-existing-media",
        action="store_true",
        help="Skip regenerating existing gallery PNGs and tutorial/animated media.",
    )
    args = parser.parse_args()
    paths = build_all_ai_docs(only=args.only, skip_existing_media=args.skip_existing_media)
    for label, p in paths.items():
        if label.startswith("root_") or label == "docs_pyi":
            size_kb = p.stat().st_size / 1024
            print(f"Generated {p.relative_to(_REPO_ROOT)} ({size_kb:.1f} KB)")
    print("Generated docs/charts/index.md & docs/assets/charts/*.png thumbnails")
