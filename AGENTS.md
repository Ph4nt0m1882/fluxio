# AGENTS.md — Contributor & Coding Agent Guide for Fluxio

Fluxio (`import fluxio as fx`) is a lightweight, modern, real-time visualization engine in **Python + zero-dependency TypeScript `<canvas>`**, designed to run smoothly everywhere: desktop windows, Jupyter notebooks, SSH terminals, Raspberry Pi, static/animated exports, and embedded AI chatbots (Flutter / Web).

> **Note**: If you are an AI agent **using** Fluxio to generate charts for a user (rather than editing Fluxio's source code), read [`llms.txt`](llms.txt) or call `fx.llm_context("compact")` instead.

---

## 1. Architecture Overview

Every visualization in Fluxio flows through a **single declarative JSON Scene Protocol** (`Figure.to_spec()`) consumed by **three synchronized renderers**:

1. **Interactive HTML5 `<canvas>` Viewer (`web/src/`)**
   - Pure TypeScript, **0 runtime dependencies** (minified IIFE bundle at `src/fluxio/_assets/viewer.bundle.js`).
   - Powers `fx.show(fig)` (`pywebview` native window or `--app` browser fallback connected via live WebSocket), Jupyter Notebook inline cells (`_repr_html_()`), and standalone `.html` exports.
   - Features Material SVG toolbar icons, pointer/wheel zoom & pan, play/pause/reset, PNG capture, fullscreen, and 60 FPS `smoothstep` hover transitions (0% idle CPU when settled).
2. **Headless 2D & Vector Exporter (`src/fluxio/render_2d.py`)**
   - Pure Python (`Pillow` + vector `SVG` + `ffmpeg` rawvideo pipe) — **never require Playwright or headless Chromium** so exports run in milliseconds on Raspberry Pi and mobile backends.
   - Outputs `.png` (2x supersampled), `.svg`, animated `.gif`, and `.mp4` / `.webm`.
3. **Terminal ANSI TrueColor Renderer (`src/fluxio/text_render.py`)**
   - Powers `print(fig)` (in-place stateful updates in manual loops), `fig.print()` / `fx.print(fig)` (live `btop`-style loop with keyboard controls), and `.txt` / `.ans` exports.

---

## 2. Key Commands

```bash
# 1. TypeScript viewer: typecheck, run Vitest unit tests, and rebuild bundle
COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm typecheck
COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm test
COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm build

# 2. Rebuild AI documentation artifacts (llms.txt, llms-full.txt, fluxio.pyi, gallery PNGs)
uv run python -m fluxio.ai_docs

# 3. Verify MkDocs site in strict mode
uv run mkdocs build --strict

# 4. Run full Python test suite (unit, exports, Jupyter kernel, WebSocket, AI docs sync)
uv run pytest -v
```

---

## 3. Language, Communication & Commit Discipline

- **User Replies vs. Code/Docs Language**:
  - Always reply to the user concisely in **French** with clickable `[basename](file:///absolute/path)` links.
  - Keep **all source code, docstrings, `docs/*.md`, `llms*.txt`, `fluxio.pyi`, and `.ipynb` notebooks strictly in English**.
- **TDD & Visual Inspection Workflow**:
  - Follow `discuss API -> write TDD tests -> implement -> visually inspect docs/assets/charts/<slug>.png via read_file -> present to user -> wait for explicit user approval to commit`.
  - **Never run `git commit` unprompted** while iterating on a chart; always show the rendered preview and test results first and wait for the user's go-ahead.
  - Note: `TODO.md` is a local untracked roadmap file in `/home/phantom/Workspaces/fluxio/TODO.md` (not committed in Git, and often open in the user's IDE). Update `[v]` in `/home/phantom/Workspaces/fluxio/TODO.md` when a chart is validated.

---

## 4. 3-Level OOP Class Hierarchy (`src/fluxio/charts/` & `web/src/charts/`)

All visualizations strictly follow a **maximum 3-level inheritance hierarchy** (1 concrete class = 1 dedicated file):

- **Level 1 (Root)**: `Visual` (`src/fluxio/charts/base.py`) — provides standalone `.show()`, `.save()`, `.print()`, `print(v)`, `_repr_html_()`, `.style(...)`, and attaches into multi-cell `fx.Figure(rows, cols)` via `fig.<chart>(...)` or `fig[r, c] = fx.<Chart>(...)`.
- **Level 2 (6 Geometric Families in `src/fluxio/charts/families.py`)**:
  - `Indicator(Visual)` (`Number`, `Stat`, `Gauge`, `BarGauge`)
  - `Axis2D(Visual)` (`Plot`, `Scatter`, `Bar`, `Stem`, `Step`, `Hist`, `Boxplot`, `Violinplot`, `Errorbar`, `Eventplot`, `Ecdf`...)
  - `Field2D(Visual)` (`Hist2D`, `Hexbin`, `Imshow`, `Pcolormesh`, `Pcolor`, `Matshow`, `Spy`, `Contour`, `Quiver`, `Streamplot`, `Barbs`...)
  - `Polar2D(Visual)` (`Pie`, `Polar`...)
  - `Space3D(Visual)` (`Plot3D`, `Scatter3D`, `Surface3D`, `Wireframe3D`, `Trisurf3D`, `Bar3D`, `Quiver3D`, `Voxels`...)
  - `Scene(Visual)` (`NodeGraph`, `FlameGraph`, `TileMap`, `Interactive`, `Simulation`...)
- **Level 3 (Concrete Charts)**: `src/fluxio/charts/<chart>.py` + matching TypeScript renderer in `web/src/charts/<chart>.ts`.

---

## 5. Transverse Subsystems & Critical Implementation Gotchas

Every new chart MUST integrate cleanly with Fluxio's transverse capabilities where geometrically relevant:

1. **Cascading `.style(...)` & Card Variants (`src/fluxio/theme.py`, `web/src/themes.ts`)**
   - Must respect `fig.style(...)`, `fig[r, c].style(...)`, and `visual.style(...)` across all 3 variants: `"classic"` (adaptive translucent veil), `"reverse"` (card filled with accent color + auto-contrasting `cs["reverse_ink"]`), and `"text"` (monospace font + terminal aesthetic), plus `fx.Gradient` and `fx.BackgroundImage`.
2. **Custom Vector & Brand Icons (`src/fluxio/icon.py`, `web/src/icons.ts`)**
   - Supports `fx.Icon.brand("python", badge="#ffffff")`, `.lucide(...)`, `.iconify(...)`, `.svg(...)`, and raster icons, deduplicated in `spec["icons"]`.
   - **CRITICAL SIZING GOTCHA**: The `size` argument passed to `draw_icon_on_pillow(...)`, `render_icon_svg_markup(...)`, and `drawIconCanvas(...)` is the **base radius** (NOT diameter!). When `icon.badge` is set, the outer badge circle radius is `size * icon.scale * 1.25 * 1.18 ≈ 1.475 * size` (`diameter ≈ 2.95 * size`). Pass `~8.0–9.5 * fscale * s` for a clean `~24–28px` badge, reserve sufficient axis padding so badges never clip against the axis spine, and **always inspect `docs/assets/charts/<slug>.png` with `read_file`**!
3. **Declarative Thresholds & Analytic Zones (`src/fluxio/threshold.py`)**
   - Every `Axis2D` chart inherits `.threshold(...)` (horizontal/vertical lines, spans, `where="y > 2*x"` expressions, radial point zones, and `fill()` organic polygons; marching-squares helpers `_marching_squares_region` and `_stitch_segments` already live in `src/fluxio/threshold.py`!).
   - In `to_dict()`, compute `(bx0, bx1, by0, by1)` and compile `[th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]`. Render threshold fills *behind* data and threshold overlays *above* data in Canvas, Pillow, and SVG.
4. **Slot-Gliding Morphose: `.get_data()` + `.switch(...)` (`src/fluxio/morph.py`)**
   - Implemented on discrete/categorical/lane/slice charts (`Bar`, `Hist`, `Stem`, `Scatter`, `Boxplot`, `Violinplot`, `Errorbar`, `Eventplot`, and upcoming `Pie`, `BarGauge`, etc. — **not** on continuous `Plot`, which raises a clear error).
   - `.get_data()` returns `list[MorphItem]` (`MorphItem` sorts naturally by `.value`, so `v.switch(sorted(v.get_data(), reverse=True))` works out of the box).
   - `.switch(...)` records keyframes in `MorphTimeline` so items glide across fractional `slot` coordinates without height/size deformation.
   - **Static vs. Animated Evaluation Gotcha**: `save_gif` and `save_video` pass `t = 1e-7` at frame `0`, so checking `if animated or float(t) > 0.0:` triggers `self._morph.interpolate_at(t)` (`keyframes[0] -> ... -> keyframes[-1]`), whereas static `to_spec()` / `save_png` / `save_svg` (`t == 0.0, bake_duration=None`) render the settled final order `keyframes[-1]`.
5. **Sticky Hover Tooltips (`resolveStickyHoverTarget` in `web/src/charts/axis2d.ts`)**
   - Always route Canvas hover hit-testing through `resolveStickyHoverTarget(cell.id, pointerWorld, hitAt, byId)` (and call `clearStickyHoverTarget(cell.id)` when `!pointerWorld`) so tooltips stay locked onto moving items while the cursor is stationary (`< 1.5px` optical jitter) and release immediately when the cursor moves.
6. **2D ↔ 3D Orthographic Continuity (`web/src/charts/field2d.ts`)**
   - For `Field2D` charts (`Hist2D`, `Hexbin`, and Section 3 grids), top-down `view="2d"` corresponds to orthographic `(elev=90°, azim=-90°)` in `projectFieldPoint3D(...)`, guaranteeing zero visual jump when clicking the interactive `2D / 3D` canvas pill or orbiting with pointer drag.

---

## 6. Guardrails for Refactoring & Shared Scaffolds

When factoring shared infrastructure (e.g. `_axis2d_render.py`, `_field2d_render.py`, extended `axis2d.ts`, `CHART_REGISTRY`, `figure.py`, `ai_docs.py`):

1. **Do NOT Add a 4th Inheritance Level**: Shared Python renderers (`src/fluxio/charts/_axis2d_render.py`, `_field2d_render.py`, `_common.py`) MUST be **internal helper modules/functions** called via composition — `issubclass(ConcreteChart, Family)` and the 3-level hierarchy (`Visual -> Family -> ConcreteChart`) must remain intact.
2. **Do NOT Break Explicit `.pyi` & `llms.txt` Signatures (`tests/test_ai_docs.py`)**:
   - `generate_stub_pyi()` in `src/fluxio/ai_docs.py` introspects `fx.Figure`, `fx.SubplotSlot`, and chart classes via `inspect.signature()`.
   - **TRAP**: Replacing explicit parameters on `Figure.<chart>` / `SubplotSlot.<chart>` with `**kwargs: Unpack[Axis2DKwargs]` causes `inspect.signature()` to emit `(**kwargs)` instead of explicit named parameters + defaults, degrading IDE autocomplete and LLM code generation! If you introduce `TypedDict` + `Unpack` (or a decorator copying signatures), **teach `_clean_sig_str()` in `ai_docs.py` to expand `Unpack[TypedDict]` with exact defaults** and verify `uv run pytest tests/test_ai_docs.py -v`!
3. **MkDocs & Showcase Notebook Invariants (`tests/test_ai_docs.py`)**:
   - Every public chart method on `Figure` (excluding `NON_CHART_FIGURE_METHODS`, or aliases mapped in `CHART_METHOD_ALIASES` such as `barh -> bar`, `stairs -> step`, `stackplot/fill/fill_between/fill_betweenx -> plot`) MUST have:
     - `docs/charts/<slug>.md` + nav entry in `mkdocs.yml`,
     - `docs/assets/charts/<slug>.png` + card in `docs/charts/index.md`,
     - pre-executed `examples/all_examples/<slug>.ipynb` (executed via `nbclient` with 0 errors).

---

## 7. Multi-Agent Parallel Development Protocol (2+ Agents Working Concurrently)

When two or more agents implement charts in parallel, **central hotspot files and generated artifacts will collide** if both agents edit `/home/phantom/Workspaces/fluxio` at the same time:
- **Central code hotspots**: `src/fluxio/figure.py`, `src/fluxio/charts/__init__.py`, `src/fluxio/__init__.py`, `src/fluxio/ai_docs.py`, `tests/test_ai_docs.py`, `mkdocs.yml`, `web/src/protocol.ts`, `web/src/renderer.ts`, `web/src/viewer.ts`, `web/tests/viewer.test.ts`.
- **Generated artifacts**: `src/fluxio/_assets/viewer.bundle.js`, `llms.txt`, `llms-full.txt`, `docs/fluxio.pyi`, `src/fluxio/_assets/{llms*,fluxio.pyi}`, `docs/charts/index.md`.

### Mandatory Rules for Parallel Agents
1. **Land Transverse / Registry Refactors on `main` First**: Never run an infrastructure refactor concurrently with chart feature work in the same repo. Land the refactor on `main` first so subsequent parallel charts touch minimal shared lines.
2. **Isolate Concurrent Chart Agents via `git worktree`** (never share a single working directory simultaneously!):
   ```bash
   # Agent A works in /home/phantom/Workspaces/fluxio (or branch feat/chart-a)
   # Agent B works in a sibling git worktree sharing the repo object store:
   git worktree add ../fluxio-wt-<slug> -b feat/<slug>
   ```
   *(Note: symlink or install `node_modules` / `.venv` in the worktree, or run `COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm install --offline`.)*
3. **Clean Rebase & Artifact Regeneration on Merge**:
   - Merge Chart A into `main` first.
   - Rebase Chart B onto `main`, resolve additive list entries (`__init__.py`, `mkdocs.yml`, `ai_docs.py`), then **always regenerate all shared bundles/docs once** before the final commit:
     ```bash
     COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm typecheck
     COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm test
     COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm build
     uv run python -m fluxio.ai_docs
     uv run mkdocs build --strict
     uv run pytest -v
     ```
   - Finally, update `/home/phantom/Workspaces/fluxio/TODO.md` (untracked local file in the main workspace) to mark `[v]` for both validated charts.

---

## 8. Checklist for Implementing a New Chart from `TODO.md`

1. **Class & Figure API (`src/fluxio/charts/<chart>.py`, `src/fluxio/figure.py`, `web/src/protocol.ts`)**
   - Subclass the appropriate Level-2 family (`Indicator`, `Axis2D`, `Field2D`, `Polar2D`, `Space3D`, or `Scene`).
     - *Upcoming family reminders*: Section 3 grids (`imshow`, `pcolormesh`, `contour`, `quiver`, ...) -> **`Field2D`**.
   - Reuse shared helpers instead of duplicating boilerplate:
     - Shared Python utils (`_common.py`: `mix_hex`, `lighten_hex`, `normalize_orientation`, `normalize_sort_order`, `expand_icon_refs`, `expand_palette_colors`, `DynamicSourceBuffer`) and base serialization (`to_axis2d_base_dict`, `to_field2d_base_dict`, `to_polar2d_base_dict` in `families.py`).
     - In `src/fluxio/figure.py`, wire single-class charts with a 1-line `_make_figure_chart_method(MyChart, "<chart>", superpose_attr="...")` call; `SubplotSlot.<chart>` forwarders are auto-bound by `_bind_subplot_slot_chart_methods(...)` (never duplicate signatures across `Figure` and `SubplotSlot`).
     - In `web/src/protocol.ts`, spread `...parseAxis2DBaseFields(...)` / `...parseField2DBaseFields(...)` / `...parseBaseCellFields(...)`.
   - Support standalone usage (`fx.<Chart>(...).show()`), functional alias (`fx.<chart>(...)`), AND grid placement (`fig.<chart>(...)`, `fig[r, c].<chart>(...)`, `fig[r, c] = fx.<Chart>(...)`).
   - Support cascading `.style(...)`, static data, `f(t)` callables, and Python generators (`yield`), plus `fx.Icon`, `.threshold(...)`, and `.get_data()`/`.switch(...)` where applicable.
2. **All 3 Synchronized Renderers**
   - TypeScript `<canvas>` module (`web/src/charts/<chart>.ts`): reuse `renderOrientedAxis2DScaffold`, `renderKeyValueTooltip`, `lightenHex` (`web/src/charts/axis2d.ts`), or `field2d.ts` helpers; register the new `kind` once in `CHART_REGISTRY` (`web/src/charts/registry.ts`) -> `corepack pnpm build`.
   - Headless Pillow + SVG + Terminal renderers: reuse `render_axis2d_pillow_scaffold` / `render_axis2d_svg_scaffold` (`_axis2d_render.py`) or `render_field2d_pillow_scaffold` / `render_field2d_svg_scaffold` / `render_field2d_halfblock_tui` (`_field2d_render.py`) and register via `register_chart_renderers`.
3. **Documentation, Showcase Notebook & Verification**
   - Create `docs/charts/<chart>.md` + `mkdocs.yml` entry + pre-executed `examples/all_examples/<chart>.ipynb`.
   - Iterate fast with `uv run python -m fluxio.ai_docs --only <chart>`, **visually inspect `docs/assets/charts/<chart>.png` via `read_file`**, then run a full `uv run python -m fluxio.ai_docs` and ensure `uv run mkdocs build --strict`, `uv run pytest -v`, and `corepack pnpm test` pass 100%, and wait for user approval before committing.
