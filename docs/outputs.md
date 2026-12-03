# Outputs & Exports

A single `fx.Figure` instance supports four output targets without rewriting your code.

## 1. Interactive Desktop Window (`fx.show`)

```python
fx.show(fig)                      # Auto: native pywebview (or GPU --app window on Linux Wayland+NVIDIA)
fx.show(fig, backend="browser")   # Force frameless GPU --app browser window
fx.show(fig, backend="pywebview") # Force pywebview OS WebView
fx.show(fig, backend="terminal")  # Force live in-place terminal mode
```

Interactive toolbar controls (Material SVG icons):

- **Play / Pause & Replay** (for dynamic callable/generator cells, synchronized over local WebSocket)
- **Zoom In / Out / Reset (`100%`)** (buttons, mouse wheel anchored at cursor, double-click reset, touch/mouse drag pan)
- **Capture Screenshot** (instant high-DPI PNG export)
- **Fullscreen**

## 2. Jupyter Notebook Persistence

Place `fig` on the last line of a notebook cell. Fluxio embeds a self-contained, sandboxed HTML viewer (~30 KB, zero CDN links) via `_repr_html_()`:

- Interactive outputs **persist across subsequent cell executions** and remain saved inside the `.ipynb` file offline.
- Mutating `fig` in a later cell (e.g. `fig[0, 1].number(...)`) and evaluating `fig` renders the updated grid cleanly.

## 3. Terminal Rendering (`print(fig)` & `fig.print()`)

No need to switch to `plotext` for console or SSH sessions:

- **Single snapshot or manual loop (`print(fig)`)**:
  ```python
  for _ in range(50):
      print(fig)  # Advances time/generators and overwrites previous lines in-place!
      time.sleep(0.1)
  ```
- **Automatic live TUI loop (`fig.print()` / `fx.print(fig)`)**:
  ```python
  fig.print(duration=5.0, fps=20)  # Omit duration to run until Q or Ctrl+C
  ```
  Supports live keyboard shortcuts in TTY terminals: **`Space`** (Pause/Play), **`R`** (Reset), **`Q` / `Ctrl+C`** (Quit). Also updates in-place inside Jupyter cells via `clear_output(wait=True)`.

## 4. Multi-Format File Exports (`fig.save`)

All exports run headlessly in milliseconds without Chromium:

| Extension | Format | Key Options |
| :--- | :--- | :--- |
| `.png` | High-DPI raster image (RGBA, supports `transparent=True`) | `scale=2.0` |
| `.svg` | Crisp infinite-resolution vector graphic (ideal for PowerPoint) | — |
| `.gif` | Animated GIF evaluated over time | `duration=3.0, fps=20, scale=1.0` |
| `.mp4` / `.webm` | Hardware-compatible H.264 / VP9 video (requires `ffmpeg`) | `duration=3.0, fps=30, scale=1.0` |
| `.html` | 100% self-contained interactive offline web page | `duration=3.0, fps=24` |
| `.json` | Compact declarative `FigureSpec` JSON (ideal for Slidev `<Fluxio />` & web apps) | `duration=3.0, fps=24` |
| `.txt` / `.ans` | Plain UTF-8 Unicode box-art (`.txt`) or ANSI TrueColor (`.ans`) | — |
| `.term.svg` | Pixel-locked ANSI TrueColor Terminal SVG (zero font misalignment for docs & READMEs) | — |

## 5. Interactive Slidev Presentations (`fx.setup_slidev`)

Embed live 60 FPS interactive charts (hover tooltips, zoom/pan, 2D/3D orbit, and `.switch()` animations) natively inside [Slidev](https://sli.dev/) decks — fully compatible with static NAS hosting (`slidev build`), single-file offline HTML bundles, and `slidev export` PDFs:

```python
import fluxio as fx

# 1. Install or update <Fluxio /> + dual Dark/Light themes in your Slidev folder
fx.setup_slidev(
    "my-talk",
    dark_theme={"accent": "#38bdf8"},   # optional Dark mode overrides
    light_theme={"accent": "#2563eb"},  # optional Light mode overrides
)

# 2. Export lightweight JSON specs (a few KB, instant Vite HMR!)
fig = fx.Bar({"Python": 14, "Rust": 92, "C++": 98}, unit="k req/s")
fig.save("my-talk/charts/bench.json")
```

Then drop `<Fluxio>` anywhere in `slides.md` (no `<script setup>` import needed):

```html
<!-- Automatically follows Slidev's live Dark / Light toggle & restarts animations on slide/v-click entry -->
<Fluxio name="bench" height="380px" />

<!-- Optional per-slide customization -->
<Fluxio
  name="bench"
  height="360px"
  theme="auto"
  accent="#10b981"
  :dark-theme="{ surface_opacity: 0.12 }"
  :light-theme="{ surface_opacity: 0.06 }"
  toolbar="hover"
/>
```

- **Editable Dual Themes**: `components/fluxio-themes.ts` defines the default `dark` and `light` themes (transparent slide background + adaptive ink and card veil) and preserves your manual edits across `fx.setup_slidev(...)` updates unless `overwrite_themes=True`.
- **Projector Scale & Input Isolation**: Automatically compensates Slidev's CSS `transform: scale(...)` for pixel-accurate hover/3D orbit while keeping `ArrowLeft` / `ArrowRight` / `Space` slide navigation untouched.
