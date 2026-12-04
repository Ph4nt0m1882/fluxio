"""Tests for Slidev integration (`fx.setup_slidev`, `.json` export, and dual themes)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import fluxio as fx


def test_save_json_static_and_dynamic_with_style_overrides(tmp_path: Path) -> None:
    fig = fx.Figure(title="Slidev Benchmark")
    fig.style(accent="#10b981", font_scale=1.12)
    fig.bar(["Python", "Rust", "C++"], [14.2, 92.5, 98.1], unit=" req/s")

    out_static = fig.save(tmp_path / "charts" / "bench.json")
    assert out_static.exists()
    raw = out_static.read_text(encoding="utf-8")
    # Pure data spec: should be tiny (< 15 KB), never embedding the 220 KB JS bundle
    assert len(raw) < 15_000
    spec = json.loads(raw)
    assert spec["title"] == "Slidev Benchmark"
    assert spec["style_overrides"]["accent"] == "#10b981"
    assert spec["style_overrides"]["font_scale"] == 1.12
    assert spec["cells"][0]["kind"] == "bar"

    # Dynamic visual exported to .json bakes offline frames for standalone playback
    dyn = fx.Number(lambda t: round(10.0 + t * 5.0, 2), label="Throughput")
    out_dyn = dyn.save(tmp_path / "charts" / "live_num.json", duration=1.0, fps=10)
    dyn_spec = json.loads(out_dyn.read_text(encoding="utf-8"))
    assert dyn_spec["dynamic"] is True
    assert len(dyn_spec["cells"][0]["frames"]) >= 10


def test_setup_slidev_creates_component_dual_themes_and_preserves_edits(tmp_path: Path) -> None:
    deck_dir = tmp_path / "my-slidev-talk"
    paths = fx.setup_slidev(deck_dir)

    assert set(paths.keys()) == {"component", "viewer", "themes", "charts_dir"}
    comp = paths["component"]
    viewer = paths["viewer"]
    themes = paths["themes"]
    charts_dir = paths["charts_dir"]

    assert comp.exists() and comp.name == "Fluxio.vue"
    assert viewer.exists() and viewer.name == "fluxio-viewer.js"
    assert (deck_dir / "components" / "fluxio-viewer.d.ts").exists()
    assert themes.exists() and themes.name == "fluxio-themes.ts"
    assert charts_dir.is_dir() and charts_dir.name == "charts"

    viewer_src = viewer.read_text(encoding="utf-8")
    assert "export { Fluxio }" in viewer_src
    assert "export default Fluxio" in viewer_src

    themes_src = themes.read_text(encoding="utf-8")
    assert '"dark"' in themes_src or "dark:" in themes_src
    assert '"light"' in themes_src or "light:" in themes_src
    assert fx.SLIDEV_DARK_THEME["accent"] in themes_src
    assert fx.SLIDEV_LIGHT_THEME["accent"] in themes_src

    comp_src = comp.read_text(encoding="utf-8")
    assert "import.meta.glob" in comp_src
    assert "fluxioSlidevThemes" in comp_src
    assert "MutationObserver" in comp_src
    assert "IntersectionObserver" in comp_src

    # User edits fluxio-themes.ts manually: re-running setup_slidev() without overwrite preserves it
    custom_marker = "// USER CUSTOM PALETTE\n" + themes_src.replace("#38bdf8", "#f43f5e")
    themes.write_text(custom_marker, encoding="utf-8")

    fx.setup_slidev(deck_dir)
    assert "#f43f5e" in themes.read_text(encoding="utf-8")

    # Passing explicit dark_theme / light_theme updates fluxio-themes.ts cleanly
    fx.setup_slidev(
        deck_dir,
        dark_theme={"accent": "#a855f7", "padding": 16},
        light_theme={"accent": "#7c3aed", "padding": 16},
    )
    updated_themes = themes.read_text(encoding="utf-8")
    assert "#a855f7" in updated_themes
    assert "#7c3aed" in updated_themes

    # Saving a .json into deck_dir/charts/ auto-syncs components/fluxio-viewer.js without touching fluxio-themes.ts!
    viewer.write_text("/* stale bundle */", encoding="utf-8")
    fx.Bar({"A": 10, "B": 20}).save(deck_dir / "charts" / "auto_sync.json")
    assert "export { Fluxio }" in viewer.read_text(encoding="utf-8")
    assert "#a855f7" in themes.read_text(encoding="utf-8")


def test_slidev_cli_entrypoint(tmp_path: Path) -> None:
    deck_dir = tmp_path / "cli-talk"
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "fluxio.slidev",
            str(deck_dir),
            "--dark-accent",
            "#22d3ee",
            "--light-accent",
            "#0284c7",
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"CLI failed:\n{res.stderr}\n{res.stdout}"
    themes_src = (deck_dir / "components" / "fluxio-themes.ts").read_text(encoding="utf-8")
    assert "#22d3ee" in themes_src
    assert "#0284c7" in themes_src


def test_slidev_default_no_bg_and_save_json_no_bg(tmp_path: Path) -> None:
    assert fx.SLIDEV_DARK_THEME["no_bg"] is True
    assert fx.SLIDEV_LIGHT_THEME["no_bg"] is True

    deck_dir = tmp_path / "nobg-talk"
    paths = fx.setup_slidev(deck_dir)
    comp_src = paths["component"].read_text(encoding="utf-8")
    assert "noBg: true" in comp_src
    assert "frameless: false" in comp_src
    assert "background: transparent !important" in comp_src

    fig = fx.Figure(title="Deck Chart")
    fig.bar({"A": 3, "B": 7})
    out_json = fig.save(deck_dir / "charts" / "nobg.json", no_bg=True)
    spec = json.loads(out_json.read_text(encoding="utf-8"))
    assert spec["theme"]["no_bg"] is True
    assert spec["theme"]["transparent"] is True
    assert spec["theme"]["surface_opacity"] == 0.0
    # Non-mutating: subsequent normal spec still has default background
    assert fig.to_spec()["theme"]["no_bg"] is False

