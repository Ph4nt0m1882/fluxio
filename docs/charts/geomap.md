# `Geomap` — Global & Local Layered Geospatial Maps (`fx.Geomap` / `fx.geomap` / `fig.geomap()`)

**OOP Hierarchy**: `Visual` → `Scene` → **`Geomap`**

Self-contained vector geospatial map engine spanning **world/continental country analytics** and **street-level 2.5D urban routing**, adapting live to Dark & Light themes (including inside Slidev presentations) with zero external JS dependencies:

- **Two Map Scopes & Four Styles (`scope` × `map_style`)**
  - `scope="global"`: bundled Natural Earth 50m vector countries (`0` network calls required) in **`map_style="lowpoly"`** (faceted geometric polygons ideal for country statistics & choropleths) or **`map_style="realistic"`** (detailed coastlines, coastal glow, and long-distance road routing).
  - `scope="local"`: OpenStreetMap vector streets, parks, waterways, and building footprints (cached persistently in `~/.cache/fluxio/geo/` with an automatic deterministic offline urban fallback) in **`map_style="streets"`** (cased road hierarchy) or **`map_style="buildings"`** (Google-Maps-style **2.5D oblique building extrusion** with directional wall shading and drop shadows).
- **Country Choropleths & Categorical Fills (`countries=...`)** — accepts ISO-2 (`"FR"`), ISO-3 (`"FRA"`), or country names (`"France"`, `"Germany"`); numeric values map automatically onto `cmap` with a vertical colorbar, while hex strings apply direct categorical colors.
- **Teardrop `fx.Icon` Pins & Opt-In Enriched Info Bubbles (`.pin(...)`)** — accepts `(lat, lon)` coordinates or plain-text addresses (cached Nominatim geocoding + built-in offline gazetteer), renders a $C^1$-tangent teardrop marker with an inner medallion housing any `fx.Icon`, optional coverage halos (`radius_m` / `radius_km`), `bubble="hover" | "click" | "always" | "none"`, and opt-in `enrich=True` (Google Places API v1 when `GOOGLE_MAPS_API_KEY` is set, or OpenStreetMap + Wikipedia summary fallback).
- **Shortest-Path Road Routing (`.route(...)`) & Geodesic Arcs (`.arc(...)`)** — `.route(...)` computes exact **A\*** shortest/fastest paths on local OSM road graphs (respecting `mode="driving" | "walking" | "cycling"`, one-way streets, and `optimize_order=True`) or cached OSRM corridors on `"realistic"` global maps, with optional progressive `animate=True` playback.

![Geomap Preview](../assets/charts/geomap.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Geomap
fx.Geomap(
    countries: Mapping[str, float | str] | Callable | Iterator | None = None,
    *,
    scope: str = "global",                   # "global" | "local"
    map_style: str | None = None,            # global: "lowpoly" | "realistic" ; local: "streets" | "buildings"
    region: str = "world",                   # "world" | "europe" | "north_america" | "south_america" | "asia" | "africa" | "oceania"
    focus: Sequence[str] | None = None,      # Auto-frame specific countries, e.g. ["FR", "DE", "IT"]
    center: tuple[float, float] | str | None = None,  # (lat, lon) or address string
    radius_m: float = 700.0,                 # Local street/building fetch radius in meters
    bbox: tuple[float, float, float, float] | None = None,  # Explicit (south, west, north, east)
    osm_data: Mapping[str, Any] | None = None,
    cmap: str = "viridis",
    colorbar: bool = True,
    colorbar_label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    unit: str = "",
    precision: int | None = None,
    scale_bar: bool = True,
    graticule: bool = True,
    enrich: bool = False,                    # Opt-in Google Places / OSM+Wikipedia pin enrichment
    google_api_key: str | None = None,
    offline: bool = False,
    card_title: str = "",
    size: tuple[int, int] = (920, 540),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.geomap(countries=None, *, scope="global", map_style=None, ...) -> Geomap
fig.geomap(countries=None, *, scope="global", map_style=None, row=None, col=None, ...) -> Geomap
```

## Layer Methods

| Method | Supported Styles | Description |
| :--- | :--- | :--- |
| `.pin(location, *, label="", description="", icon=None, color=None, size=1.0, radius_m=None, radius_km=None, bubble="hover", enrich=None)` | All 4 styles | Add a teardrop marker at `(lat, lon)` or address string with inner `fx.Icon`, coverage halo, and rich info bubble. |
| `.route(stops, *, mode="driving", weight="shortest", optimize_order=False, label="", color=None, linewidth=3.2, animate=False)` | `"streets"`, `"buildings"`, `"realistic"` | Compute and draw shortest A* / OSRM road itinerary across 2+ stops (raises `ValueError` on `"lowpoly"`). |
| `.arc(source, target, *, label="", color=None, linewidth=2.2, curvature=0.24, dashed=True)` | All 4 styles | Draw a curved geodesic / network link between two locations. |
| `.set_countries(countries)` | `"lowpoly"`, `"realistic"` | Update country choropleth numeric values or hardcoded hex colors. |

## Examples

### 1. Global Low-Poly Choropleth with Pins & Network Arcs

```python
import fluxio as fx

m = fx.geomap(
    {"FR": 94.0, "DE": 89.5, "GB": 84.0, "ES": 77.5, "IT": 73.0, "SE": 91.0},
    scope="global",
    map_style="lowpoly",
    region="europe",
    cmap="viridis",
    unit="%",
    title="European Edge Availability",
)
m.pin("Paris, France", label="Paris Core", icon=fx.Icon.lucide("server"), color="#38bdf8")
m.pin("Berlin, Germany", label="Berlin POP", icon=fx.Icon.lucide("cpu"), color="#10b981")
m.arc("Paris, France", "Berlin, Germany", label="400G Backbone", color="#f59e0b")
m.show()
```

### 2. Local 2.5D Buildings, Address Pins & Shortest-Path Routing

```python
import fluxio as fx

city = fx.geomap(
    scope="local",
    map_style="buildings",
    center="Place de la Comédie, Montpellier",
    radius_m=650,
    enrich=True,  # Uses GOOGLE_MAPS_API_KEY if set, else free OSM + Wikipedia summary
    title="Autonomous Last-Mile Delivery",
)
city.pin("Gare Saint-Roch, Montpellier", label="Hub", icon=fx.Icon.lucide("package"), color="#10b981", bubble="always")
city.pin("Corum, Montpellier", label="Dropoff", icon=fx.Icon.lucide("flag"), color="#ef4444")
city.route(
    ["Gare Saint-Roch, Montpellier", "Place de la Comédie, Montpellier", "Corum, Montpellier"],
    mode="driving",
    weight="shortest",
    animate=True,
)
city.save("delivery_route.html")
```
