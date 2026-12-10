# StatusHistory — `fx.StatusHistory` / `fig.status_history()`

![StatusHistory preview](../assets/charts/status_history.png)

`StatusHistory` (`Axis2D` family) renders periodic discrete health/status buckets in a clean rounded-cell grid with semantic state colors, per-row `fx.Icon`, Grafana-style legend filtering, and translucent **`prediction=`** forecast columns.

## Quick Start

```python
import fluxio as fx

fig = fx.Figure(1, 1, title="Periodic Uptime & Forecast", size=(880, 400))
fig.status_history(
    {
        "Gateway": ["OK", "OK", "OK", "WARN", "OK", "OK"],
        "Auth": ["OK", "OK", "ERR", "WARN", "OK", "OK"],
        "Billing": ["OK", "OK", "OK", "OK", "OK", "OK"],
    },
    prediction={
        "Gateway": ["OK", "OK"],
        "Auth": ["OK", "WARN"],
        "Billing": ["OK", "OK"],
    },
    x=["10:00", "11:00", "12:00", "13:00", "14:00", "15:00"],
    prediction_x=["16:00", "17:00"],
    show_values=True,
    label="Service Health",
)
fig.show()
```
