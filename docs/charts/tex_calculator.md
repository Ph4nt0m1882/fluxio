# TexCalculator — `fx.tex_calculator()` & `fig.tex_calculator()`

Interactive LaTeX formula editor & live calculator with a 3-state model (`default`, `edited`, `calculated`), optional line-addition (`add=True`), muted live preview while typing, solid ink on commit, and **60 FPS reactive linking to `Plot`**.

![TexCalculator Preview](../assets/charts/tex_calculator.png)

## Quick Start

```python
import fluxio as fx

fig = fx.Figure(rows=1, cols=2, title="Live TexCalculator <-> Plot", size=(940, 440))

calc = fig[0, 0].tex_calculator(
    [
        (r"f(x) = ", True, "0.5x^2 - 2"),  # locked prefix `f(x) = `, user edits RHS
        (r"f(0) = ", False),                # auto-calculated live from f(x)
        (r"f(3) = ", False),                # auto-calculated live from f(x)
        (r"\int_0^3 f(x)\,dx = ", False),   # live definite integral!
    ],
    add=True,                               # allow user to add/remove custom lines
    label="Click f(x) to Edit Live",
)

fig[0, 1].plot(calc, xlim=(-4.5, 4.5), color="#38bdf8", card_title="Live Linked Curve", xlabel="x", ylabel="f(x)")
fig.show()
```

## 3-State Line Model

- **`default`**: developer-imposed minimum TeX prefix (cannot be erased by the user).
- **`edited`**: user-typed suffix after `default`.
- **`calculated`**: live-evaluated result (`f(5) =` → `27`, `5 + 2 =` → `7`, `\int_0^3 f(x)\,dx =` → `...`), shown in **muted gray** while actively typing and committed to **full solid ink** on `Enter` / validation.
- **`add=True | False`**: controls whether the `+ Add line` button is displayed so users can append/delete their own lines.
