# Tex — `fx.tex()` & `fig.tex()`

Render crisp mathematical equations, multi-line LaTeX blocks, matrices, and step-by-step mathematical proofs with **zero external dependencies** across HTML5 `<canvas>`, headless PNG/SVG, and Unicode Terminal ANSI.

![Tex Preview](../assets/charts/tex.png)

## Quick Start

```python
import fluxio as fx

fig = fx.Figure(rows=1, cols=2, title="LaTeX Equations & Step-by-Step Proofs")

fig[0, 0].tex(
    [
        r"\int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}",
        r"\sum_{k=1}^{n} k = \frac{n(n+1)}{2}",
        r"\begin{pmatrix} 1 & 0 \\ 0 & 1 \end{pmatrix} \vec{v} = \vec{v}",
    ],
    label="Classic Identities",
    align="center",
    colors=["#38bdf8", "#10b981", "#f59e0b"],
)

fig[0, 1].tex(
    [
        r"f(x) = 5x + 2",
        r"f(0) = 2",
        r"f(5) = 27",
        r"\forall\, x \in \mathbb{R},\; f'(x) = 5",
    ],
    label="Function & Proof Steps",
    align="left",
    numbered=True,
    notes=["Definition", "Origin", "Sample", "Derivative"],
    highlight=2,
)

fig.show()
```

## Supported LaTeX Subset

- **Structures**: `\frac{a}{b}`, `\binom{n}{k}`, `\sqrt{x}`, `\sqrt[n]{x}`, superscripts `^` & subscripts `_`, display-style big operators (`\sum`, `\prod`, `\int`, `\iint`, `\oint`, `\lim`, `\max`, `\min`).
- **Delimiters & Matrices**: stretchy `\left( ... \right)`, `\left[ ... \right]`, `\left\{ ... \right\}`, `\left| ... \right|`, plus `\begin{pmatrix}`, `\begin{bmatrix}`, `\begin{vmatrix}`, `\begin{cases}`.
- **Symbols & Styling**: full Greek alphabet (`\alpha`..`\Omega`), blackboard bold (`\mathbb{R}`, `\mathbb{N}`, `\mathbb{Z}`, `\mathbb{C}`, `\mathbb{E}`), logic & calculus (`\forall`, `\exists`, `\in`, `\subset`, `\implies`, `\iff`, `\infty`, `\partial`, `\nabla`), accents (`\vec`, `\hat`, `\bar`, `\overline`, `\underline`, `\dot`, `\ddot`, `\tilde`), `\text{...}`, `\mathbf{...}`, and `\color{#hex}{...}`.
- **Input Forms**: single `str` (auto-strips `$...$` / `$$...$$` and splits on `\n` or `\\`), `list[str]` (discrete lines with per-line `notes`, `colors`, and `highlight`), or dynamic `f(t)` / generator `yield` for animated step-by-step proofs.

## Auto-Completion & Live `Tex ↔ Plot` Linking

Define one or more functions (`f(x) = 5x + 2`) followed by sample lines ending with `=` (`$f(5) =$`). Fluxio automatically computes the right-hand side (`27`), and passing the `Tex` cell to `fig.plot(tex_cell)` creates a live interactive link:

- **Hovering `f(x) = ...`** highlights the linked curve with a neon halo (dimming sibling curves).
- **Hovering `f(5) = 27`** points the crosshair & tooltip directly onto `(5, 27)` on the curve — and **smoothly auto-scrolls** the plot viewport if the point is outside the current `xlim`/`ylim`!

```python
fig = fx.Figure(rows=1, cols=2, title="Linked Tex <-> Plot")
eq = fig[0, 0].tex(
    [
        r"f(x) = 5x + 2",
        r"$f(-3) =$",
        r"$f(0) =$",
        r"$f(5) =$",
        r"$f(12) =$",
    ],
    label="Function & Auto-Completed Values",
    align="left",
)
fig[0, 1].plot(eq, xlim=(-2, 6), card_title="Live Linked Curve", xlabel="x", ylabel="f(x)")
fig.show()
```

