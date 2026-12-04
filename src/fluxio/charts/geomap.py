"""Geospatial layered map (`Geomap(Scene)`): global (`lowpoly` / `realistic`) & local (`streets` / 2.5D `buildings`),
country choropleths, teardrop `fx.Icon` pins with rich/enriched bubbles, and A* shortest-path road routing."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from PIL import Image, ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import (
    MONOSPACE_STACK,
    contrast_ink_for_accent,
    hex_luminance,
    hex_to_rgb,
    resolve_cell_style,
)
from ._common import DynamicSourceBuffer, is_scalar_number, lighten_hex, mix_hex
from ._field2d_render import ansi_fg as _ansi_fg
from ._geo_engine import (
    REGION_BBOXES,
    _astar_on_road_network,
    compute_global_road_route,
    compute_lowpoly_facets,
    enrich_place_info,
    fetch_local_osm_vectors,
    fit_aspect_bbox,
    geocode_location,
    haversine_km,
    load_world_countries,
    project_lon_lat,
    resolve_country_entry,
)
from .base import register_chart_renderers
from .braille import BrailleCanvas
from .families import Scene, sample_field_colormap_hex

VALID_GEOMAP_SCOPES = ("global", "local")
VALID_GLOBAL_STYLES = ("lowpoly", "realistic")
VALID_LOCAL_STYLES = ("streets", "buildings")
VALID_ROUTE_MODES = ("driving", "walking", "cycling")
VALID_ROUTE_WEIGHTS = ("shortest", "fastest")
VALID_BUBBLE_MODES = ("hover", "click", "always", "none")

DEFAULT_ROUTE_PALETTE = (
    "#38bdf8",
    "#10b981",
    "#f59e0b",
    "#a855f7",
    "#f43f5e",
    "#06b6d4",
)


def _teardrop_polygon_points(
    px: float,
    py: float,
    r_head: float,
    n_arc: int = 26,
) -> tuple[list[tuple[float, float]], float, float]:
    """Exact C1-tangent teardrop pin outline with sharp tip at `(px, py)` and head center `(cx, cy)`."""
    h = 2.35 * r_head
    cx, cy = px, py - h
    alpha = math.acos(max(-1.0, min(1.0, 1.0 / 2.35)))  # ~64.8 deg from +Y
    a_start = math.pi * 0.5 + alpha
    a_end = math.pi * 2.5 - alpha
    pts: list[tuple[float, float]] = [(px, py)]
    for i in range(n_arc + 1):
        ang = a_start + (a_end - a_start) * (i / n_arc)
        pts.append((cx + r_head * math.cos(ang), cy + r_head * math.sin(ang)))
    pts.append((px, py))
    return (pts, cx, cy)


def _slice_polyline_by_progress(
    coords: Sequence[Sequence[float]],
    progress: float,
) -> list[list[float]]:
    """Trim a `[lon, lat]` polyline to `progress` in `[0.0, 1.0]` along cumulative Euclidean/geodesic arc length."""
    n = len(coords)
    if n == 0:
        return []
    if n == 1 or progress <= 0.0:
        return [[float(coords[0][0]), float(coords[0][1])]]
    if progress >= 0.9999:
        return [[float(c[0]), float(c[1])] for c in coords]

    seg_lens: list[float] = []
    tot = 0.0
    for i in range(n - 1):
        d = math.hypot(float(coords[i + 1][0]) - float(coords[i][0]), float(coords[i + 1][1]) - float(coords[i][1]))
        seg_lens.append(d)
        tot += d
    if tot <= 1e-12:
        return [[float(coords[0][0]), float(coords[0][1])]]

    target = progress * tot
    out: list[list[float]] = [[float(coords[0][0]), float(coords[0][1])]]
    acc = 0.0
    for i, sl in enumerate(seg_lens):
        if acc + sl >= target and sl > 1e-12:
            f = (target - acc) / sl
            ix = float(coords[i][0]) + f * (float(coords[i + 1][0]) - float(coords[i][0]))
            iy = float(coords[i][1]) + f * (float(coords[i + 1][1]) - float(coords[i][1]))
            out.append([round(ix, 6), round(iy, 6)])
            break
        out.append([float(coords[i + 1][0]), float(coords[i + 1][1])])
        acc += sl
    return out


def _nice_scale_distance_km(span_km: float) -> tuple[float, str]:
    """Choose a clean human-readable scale bar length (`100 m`, `500 m`, `2 km`, `500 km`, ...)."""
    target = max(0.02, span_km * 0.22)
    exp = math.floor(math.log10(target))
    base = 10.0**exp
    frac = target / base
    nice_m = 1.0 if frac < 1.5 else (2.0 if frac < 3.5 else (5.0 if frac < 7.5 else 10.0))
    val_km = nice_m * base
    if val_km < 1.0:
        return (val_km, f"{int(round(val_km * 1000.0))} m")
    if val_km < 10.0 and abs(val_km - round(val_km)) > 1e-3:
        return (val_km, f"{val_km:.1f} km")
    return (val_km, f"{int(round(val_km))} km")


class Geomap(Scene):
    """Layered geospatial map supporting global (`'lowpoly'` / `'realistic'`) and local (`'streets'` / `'buildings'` 2.5D) styles,
    choropleth/hardcoded country fills, teardrop `fx.Icon` pins with rich bubbles, and A* shortest-path road routing."""

    kind = "geomap"

    def __init__(
        self,
        countries: (
            Mapping[str, float | str]
            | Callable[[float], Mapping[str, float | str]]
            | Iterator[Mapping[str, float | str]]
            | None
        ) = None,
        *,
        scope: str = "global",
        map_style: str | None = None,
        region: str = "world",
        focus: Sequence[str] | None = None,
        center: tuple[float, float] | Sequence[float] | str | None = None,
        radius_m: float = 700.0,
        bbox: tuple[float, float, float, float] | Sequence[float] | None = None,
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
        enrich: bool = False,
        google_api_key: str | None = None,
        offline: bool = False,
        card_title: str = "",
        description: str = "",
        color: str | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
        size: tuple[int, int] = (920, 540),
        title: str = "",
        subtitle: str = "",
        theme: str = "dark",
        fps: int = 30,
        toolbar: bool | Mapping[str, bool] = True,
        style: Mapping[str, Any] | None = None,
    ) -> None:
        sc = str(scope).strip().lower()
        if sc not in VALID_GEOMAP_SCOPES:
            raise ValueError(f"Invalid Geomap scope={scope!r}. Expected one of {VALID_GEOMAP_SCOPES}.")
        if map_style is None:
            ms = "lowpoly" if sc == "global" else "streets"
        else:
            ms = str(map_style).strip().lower()
        valid_styles = VALID_GLOBAL_STYLES if sc == "global" else VALID_LOCAL_STYLES
        if ms not in valid_styles:
            raise ValueError(
                f"Invalid map_style={map_style!r} for scope={sc!r}. Expected one of {valid_styles}."
            )

        reg = str(region).strip().lower()
        if sc == "global" and reg not in REGION_BBOXES:
            raise ValueError(
                f"Unknown Geomap region={region!r}. Expected one of {tuple(REGION_BBOXES.keys())}."
            )

        super().__init__(
            label=card_title,
            description=description,
            color=color,
            row=row if row is not None else 0,
            col=col if col is not None else 0,
            row_span=row_span,
            col_span=col_span,
            size=size,
            title=title,
            subtitle=subtitle,
            theme=theme,
            fps=fps,
            toolbar=toolbar,
            style=style,
        )

        self.scope = sc
        self.map_style = ms
        self.region = reg
        self.focus = [str(f) for f in focus] if focus else None
        self.center_spec = center
        self.radius_m = max(80.0, float(radius_m))
        self.explicit_bbox = (
            (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
            if bbox is not None and len(bbox) == 4
            else None
        )
        self.osm_data = dict(osm_data) if osm_data is not None else None
        self.cmap = str(cmap).strip().lower() or "viridis"
        self.colorbar = bool(colorbar)
        self.colorbar_label = str(colorbar_label)
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None
        self.unit = str(unit)
        self.precision = int(precision) if precision is not None else None
        self.scale_bar = bool(scale_bar)
        self.graticule = bool(graticule)
        self.enrich = bool(enrich)
        self.google_api_key = google_api_key
        self.offline = bool(offline)

        self._static_countries: dict[str, float | str] = {}
        self._countries_buf = DynamicSourceBuffer()
        self._bind_countries_source(countries)
        self._pins: list[dict[str, Any]] = []
        self._routes: list[dict[str, Any]] = []
        self._arcs: list[dict[str, Any]] = []
        self._cached_local_vectors: dict[str, Any] | None = None

    def _bind_countries_source(
        self,
        src: (
            Mapping[str, float | str]
            | Callable[[float], Mapping[str, float | str]]
            | Iterator[Mapping[str, float | str]]
            | None
        ),
    ) -> None:
        self._countries_buf = DynamicSourceBuffer()
        self._static_countries = {}
        if src is None:
            return
        if callable(src):
            self._countries_buf.bind_callable(src)
        elif isinstance(src, Mapping):
            self._static_countries = dict(src)
        elif isinstance(src, Iterator):
            self._countries_buf.bind_iterator(src)
        else:
            self._static_countries = dict(src)

    @property
    def is_dynamic(self) -> bool:
        return self._countries_buf.is_active or any(bool(r.get("animate")) for r in self._routes)

    def reset_cursor(self) -> None:
        self._countries_buf.reset()

    def geomap(
        self,
        countries: (
            Mapping[str, float | str]
            | Callable[[float], Mapping[str, float | str]]
            | Iterator[Mapping[str, float | str]]
            | None
        ) = None,
        **_kwargs: Any,
    ) -> Geomap:
        """Update country choropleth/color mapping when superposing on an existing slot."""
        if countries is not None:
            self._bind_countries_source(countries)
        return self

    def set_countries(
        self,
        countries: Mapping[str, float | str],
    ) -> Geomap:
        """Replace the country heatmap / hardcoded color dictionary."""
        self._bind_countries_source(countries)
        return self

    def pin(
        self,
        location: tuple[float, float] | Sequence[float] | str,
        *,
        label: str = "",
        description: str = "",
        icon: Icon | str | None = None,
        color: str | None = None,
        size: float = 1.0,
        radius_m: float | None = None,
        radius_km: float | None = None,
        bubble: str = "hover",
        details: Mapping[str, Any] | None = None,
        enrich: bool | None = None,
    ) -> Geomap:
        """Add a teardrop marker pin (accepting `(lat, lon)` or an address string) with optional `fx.Icon`,
        coverage halo, and rich/enriched info bubble (`bubble='hover' | 'click' | 'always' | 'none'`)."""
        b_mode = str(bubble).strip().lower()
        if b_mode not in VALID_BUBBLE_MODES:
            raise ValueError(f"Invalid bubble={bubble!r}. Expected one of {VALID_BUBBLE_MODES}.")

        lat, lon, disp_name, extratags = geocode_location(location, offline=self.offline)
        ic_obj: Icon | None = None
        if isinstance(icon, Icon):
            ic_obj = icon
        elif isinstance(icon, str) and icon.strip():
            ic_obj = Icon.lucide(icon.strip()) if ":" not in icon and "/" not in icon and "<svg" not in icon else Icon(icon)

        do_enrich = self.enrich if enrich is None else bool(enrich)
        enriched: dict[str, Any] = {}
        if do_enrich:
            q_str = location if isinstance(location, str) else (label or f"{lat},{lon}")
            enriched = enrich_place_info(
                str(q_str),
                lat,
                lon,
                google_api_key=self.google_api_key,
                offline=self.offline,
            )

        det = dict(details) if details else {}
        eff_label = label or str(det.get("label") or enriched.get("label") or (disp_name.split(",")[0] if isinstance(location, str) else ""))
        eff_desc = description or str(det.get("description") or enriched.get("description") or "")
        eff_rad_m: float | None = None
        if radius_m is not None:
            eff_rad_m = max(1.0, float(radius_m))
        elif radius_km is not None:
            eff_rad_m = max(1.0, float(radius_km) * 1000.0)

        self._pins.append(
            {
                "uid": f"pin_{len(self._pins)}",
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "label": eff_label,
                "description": eff_desc,
                "category": str(det.get("category") or enriched.get("category") or ""),
                "address": str(det.get("address") or enriched.get("address") or (disp_name if isinstance(location, str) else "")),
                "rating": float(det["rating"]) if "rating" in det else enriched.get("rating"),
                "review_count": int(det["review_count"]) if "review_count" in det else enriched.get("review_count"),
                "hours": str(det.get("hours") or enriched.get("hours") or extratags.get("opening_hours") or ""),
                "website": str(det.get("website") or enriched.get("website") or extratags.get("website") or ""),
                "phone": str(det.get("phone") or enriched.get("phone") or extratags.get("phone") or ""),
                "color": color,
                "size": max(0.4, min(3.0, float(size))),
                "icon": ic_obj,
                "radius_m": eff_rad_m,
                "bubble": b_mode,
            }
        )
        return self

    def route(
        self,
        stops: Sequence[tuple[float, float] | Sequence[float] | str],
        *,
        mode: str = "driving",
        weight: str = "shortest",
        optimize_order: bool = False,
        label: str = "",
        color: str | None = None,
        linewidth: float = 3.2,
        animate: bool = False,
    ) -> Geomap:
        """Compute and draw the shortest road path across 2+ stops (restricted to road map styles: `'streets'`, `'buildings'`, `'realistic'`)."""
        if self.map_style == "lowpoly":
            raise ValueError(
                "Routes are only supported on road map styles ('streets', 'buildings', or 'realistic'), "
                "not 'lowpoly'. Use .arc(...) for aerial links on 'lowpoly' maps."
            )
        if len(stops) < 2:
            raise ValueError("Geomap.route(...) requires at least 2 stops.")
        m_norm = str(mode).strip().lower()
        if m_norm not in VALID_ROUTE_MODES:
            raise ValueError(f"Invalid route mode={mode!r}. Expected one of {VALID_ROUTE_MODES}.")
        w_norm = str(weight).strip().lower()
        if w_norm not in VALID_ROUTE_WEIGHTS:
            raise ValueError(f"Invalid route weight={weight!r}. Expected one of {VALID_ROUTE_WEIGHTS}.")

        resolved_stops = [geocode_location(st, offline=self.offline)[:2] for st in stops]
        col = color or DEFAULT_ROUTE_PALETTE[len(self._routes) % len(DEFAULT_ROUTE_PALETTE)]

        self._routes.append(
            {
                "uid": f"rt_{len(self._routes)}",
                "stops": resolved_stops,
                "mode": m_norm,
                "weight": w_norm,
                "optimize_order": bool(optimize_order),
                "label": label or f"Route {len(self._routes) + 1}",
                "color": col,
                "linewidth": max(1.0, float(linewidth)),
                "animate": bool(animate),
            }
        )
        return self

    def arc(
        self,
        source: tuple[float, float] | Sequence[float] | str,
        target: tuple[float, float] | Sequence[float] | str,
        *,
        label: str = "",
        color: str | None = None,
        linewidth: float = 2.2,
        curvature: float = 0.24,
        dashed: bool = True,
    ) -> Geomap:
        """Add a curved geodesic / network arc between two locations (supported on all map styles)."""
        s_lat, s_lon, s_name, _ = geocode_location(source, offline=self.offline)
        t_lat, t_lon, t_name, _ = geocode_location(target, offline=self.offline)
        col = color or DEFAULT_ROUTE_PALETTE[(len(self._arcs) + 2) % len(DEFAULT_ROUTE_PALETTE)]
        dkm = round(haversine_km(s_lat, s_lon, t_lat, t_lon), 1)
        self._arcs.append(
            {
                "uid": f"arc_{len(self._arcs)}",
                "src": [round(s_lon, 5), round(s_lat, 5)],
                "dst": [round(t_lon, 5), round(t_lat, 5)],
                "label": label or f"{s_name.split(',')[0]} → {t_name.split(',')[0]}",
                "distance_km": dkm,
                "color": col,
                "linewidth": max(1.0, float(linewidth)),
                "curvature": float(curvature),
                "dashed": bool(dashed),
            }
        )
        return self

    def _resolve_local_vectors_and_center(self) -> tuple[dict[str, Any], tuple[float, float]]:
        if self.osm_data is not None:
            roads = self.osm_data.get("roads") or []
            lats: list[float] = []
            lons: list[float] = []
            for r in roads:
                for pt in r.get("coords") or ():
                    lats.append(float(pt[0]))
                    lons.append(float(pt[1]))
            for p in self._pins:
                lats.append(float(p["lat"]))
                lons.append(float(p["lon"]))
            clat = sum(lats) / len(lats) if lats else 48.8566
            clon = sum(lons) / len(lons) if lons else 2.3522
            return (self.osm_data, (clat, clon))

        if self.center_spec is not None:
            clat, clon, _, _ = geocode_location(self.center_spec, offline=self.offline)
        elif self._pins:
            clat = sum(float(p["lat"]) for p in self._pins) / len(self._pins)
            clon = sum(float(p["lon"]) for p in self._pins) / len(self._pins)
        elif self._routes:
            all_st = [st for r in self._routes for st in r["stops"]]
            clat = sum(st[0] for st in all_st) / len(all_st)
            clon = sum(st[1] for st in all_st) / len(all_st)
        else:
            clat, clon = (48.8566, 2.3522)

        # Auto-expand fetch radius if pins/stops span wider than radius_m
        eff_rad = self.radius_m
        for p in self._pins:
            d_m = haversine_km(clat, clon, float(p["lat"]), float(p["lon"])) * 1000.0
            eff_rad = max(eff_rad, d_m * 1.35)
        for r in self._routes:
            for slat, slon in r["stops"]:
                d_m = haversine_km(clat, clon, slat, slon) * 1000.0
                eff_rad = max(eff_rad, d_m * 1.35)

        if self._cached_local_vectors is None:
            self._cached_local_vectors = fetch_local_osm_vectors(
                clat, clon, eff_rad, offline=self.offline
            )
        return (self._cached_local_vectors, (clat, clon))

    def _compile_state_at(
        self,
        *,
        t: float,
        step_index: int | None,
        total_budget: float,
        animated: bool,
    ) -> dict[str, Any]:
        raw_countries = (
            self._countries_buf.evaluate(t, step_index)
            if self._countries_buf.is_active
            else self._static_countries
        )
        country_map = dict(raw_countries) if isinstance(raw_countries, Mapping) else {}

        icons_out: dict[str, Any] = {}
        pins_out: list[dict[str, Any]] = []
        for p in self._pins:
            ic_obj: Icon | None = p["icon"]
            ic_id: str | None = None
            if ic_obj is not None:
                ic_id = ic_obj.id
                icons_out[ic_id] = ic_obj.to_dict()
            pins_out.append(
                {
                    "uid": p["uid"],
                    "lat": p["lat"],
                    "lon": p["lon"],
                    "label": p["label"],
                    "description": p["description"],
                    "category": p["category"],
                    "address": p["address"],
                    "rating": p["rating"],
                    "review_count": p["review_count"],
                    "hours": p["hours"],
                    "website": p["website"],
                    "phone": p["phone"],
                    "color": p["color"],
                    "size": p["size"],
                    "icon_id": ic_id,
                    "radius_m": p["radius_m"],
                    "bubble": p["bubble"],
                }
            )

        routes_out: list[dict[str, Any]] = []
        countries_out: list[dict[str, Any]] = []
        roads_out: list[dict[str, Any]] = []
        buildings_out: list[dict[str, Any]] = []
        parks_out: list[list[list[float]]] = []
        water_out: list[list[list[float]]] = []
        value_mode = "none"
        v_lo, v_hi = (0.0, 1.0)

        if self.scope == "global":
            # Resolve country values (numeric heatmap vs hardcoded hex colors)
            num_vals: dict[str, float] = {}
            cat_cols: dict[str, str] = {}
            for k_raw, val in country_map.items():
                entry = resolve_country_entry(k_raw)
                if entry is None:
                    continue
                iso2 = str(entry["iso2"])
                if is_scalar_number(val):
                    num_vals[iso2] = float(val)  # type: ignore[arg-type]
                elif isinstance(val, str) and val.strip():
                    cat_cols[iso2] = val.strip()

            if num_vals:
                value_mode = "heatmap"
                v_lo = self.vmin if self.vmin is not None else min(num_vals.values())
                v_hi = self.vmax if self.vmax is not None else max(num_vals.values())
                if abs(v_hi - v_lo) < 1e-12:
                    v_hi = v_lo + 1.0
            elif cat_cols:
                value_mode = "categorical"

            # Determine initial bounding box
            if self.explicit_bbox is not None:
                s_b, w_b, n_b, e_b = self.explicit_bbox
            elif self.focus:
                f_lats: list[float] = []
                f_lons: list[float] = []
                for fq in self.focus:
                    ce = resolve_country_entry(fq)
                    if ce:
                        for ring in ce["rings"]:
                            for lon_p, lat_p in ring:
                                f_lons.append(float(lon_p))
                                f_lats.append(float(lat_p))
                if f_lats:
                    s_b, w_b, n_b, e_b = (min(f_lats), min(f_lons), max(f_lats), max(f_lons))
                else:
                    s_b, w_b, n_b, e_b = REGION_BBOXES[self.region]
            elif self.center_spec is not None:
                clat, clon, _, _ = geocode_location(self.center_spec, offline=self.offline)
                s_b, w_b, n_b, e_b = (clat - 12.0, clon - 18.0, clat + 12.0, clon + 18.0)
            else:
                s_b, w_b, n_b, e_b = REGION_BBOXES[self.region]

            # Filter visible countries & clip distant overseas rings when focused on a region
            margin_lat = 90.0 if self.region == "world" and not self.focus else 14.0
            margin_lon = 180.0 if self.region == "world" and not self.focus else 22.0
            for ce in load_world_countries():
                iso2 = str(ce["iso2"])
                rings_source = (
                    ce.get("rings_lowpoly") or ce["rings"]
                    if self.map_style == "lowpoly"
                    else ce["rings"]
                )
                kept_rings = []
                for rg in rings_source:
                    if any(
                        (s_b - margin_lat <= lat_p <= n_b + margin_lat)
                        and (w_b - margin_lon <= lon_p <= e_b + margin_lon)
                        for lon_p, lat_p in rg
                    ):
                        kept_rings.append(rg)
                if not kept_rings:
                    if iso2 in num_vals or iso2 in cat_cols:
                        kept_rings = rings_source[:1]
                    else:
                        continue

                rings_use = kept_rings

                fill_col: str | None = None
                c_val: float | None = None
                if iso2 in num_vals:
                    c_val = num_vals[iso2]
                    norm_t = max(0.0, min(1.0, (c_val - v_lo) / max(1e-9, v_hi - v_lo)))
                    fill_col = sample_field_colormap_hex(norm_t, self.cmap)
                elif iso2 in cat_cols:
                    fill_col = cat_cols[iso2]

                countries_out.append(
                    {
                        "iso2": iso2,
                        "iso3": ce["iso3"],
                        "name": ce["name"],
                        "centroid": ce["centroid"],
                        "value": c_val,
                        "fill": fill_col,
                        "rings": rings_use,
                    }
                )

            # Compile routes (realistic global road routes)
            for rt in self._routes:
                poly_latlon, dkm, dmin = compute_global_road_route(
                    rt["stops"],
                    mode=rt["mode"],
                    optimize_order=rt["optimize_order"],
                    offline=self.offline,
                )
                prog = (
                    min(1.0, max(0.04, float(t) / max(0.25, total_budget * 0.85)))
                    if (animated and rt["animate"])
                    else 1.0
                )
                routes_out.append(
                    {
                        "uid": rt["uid"],
                        "label": rt["label"],
                        "mode": rt["mode"],
                        "distance_km": dkm,
                        "duration_min": dmin,
                        "color": rt["color"],
                        "linewidth": rt["linewidth"],
                        "animate": rt["animate"],
                        "progress": round(prog, 4),
                        "coords": [[round(lon, 5), round(lat, 5)] for lat, lon in poly_latlon],
                        "frames": None,
                    }
                )
        else:
            # Local scope: OSM streets + optional 2.5D buildings + A* shortest-path routing
            vec, (clat, clon) = self._resolve_local_vectors_and_center()
            raw_roads = vec.get("roads") or []
            raw_bldgs = vec.get("buildings") or []
            raw_parks = vec.get("parks") or []
            raw_water = vec.get("water") or []

            all_lats: list[float] = []
            all_lons: list[float] = []
            for rd in raw_roads:
                pts_lonlat = [[round(float(p[1]), 6), round(float(p[0]), 6)] for p in (rd.get("coords") or ())]
                for lon_p, lat_p in pts_lonlat:
                    all_lats.append(lat_p)
                    all_lons.append(lon_p)
                if len(pts_lonlat) >= 2:
                    roads_out.append(
                        {
                            "name": str(rd.get("name") or ""),
                            "tier": str(rd.get("highway") or "residential"),
                            "coords": pts_lonlat,
                        }
                    )

            for bl in raw_bldgs:
                pts_lonlat = [[round(float(p[1]), 6), round(float(p[0]), 6)] for p in (bl.get("coords") or ())]
                if len(pts_lonlat) >= 3:
                    buildings_out.append(
                        {
                            "name": str(bl.get("name") or ""),
                            "height": float(bl.get("height") or 12.0),
                            "coords": pts_lonlat,
                        }
                    )

            for pk in raw_parks:
                pts_lonlat = [[round(float(p[1]), 6), round(float(p[0]), 6)] for p in pk]
                if len(pts_lonlat) >= 3:
                    parks_out.append(pts_lonlat)

            for wt in raw_water:
                pts_lonlat = [[round(float(p[1]), 6), round(float(p[0]), 6)] for p in wt]
                if len(pts_lonlat) >= 2:
                    water_out.append(pts_lonlat)

            for p in pins_out:
                all_lats.append(float(p["lat"]))
                all_lons.append(float(p["lon"]))

            for rt in self._routes:
                poly_latlon, dkm, dmin = _astar_on_road_network(
                    raw_roads,
                    rt["stops"],
                    mode=rt["mode"],
                    weight=rt["weight"],
                    optimize_order=rt["optimize_order"],
                )
                for lat_p, lon_p in poly_latlon:
                    all_lats.append(lat_p)
                    all_lons.append(lon_p)
                prog = (
                    min(1.0, max(0.04, float(t) / max(0.25, total_budget * 0.85)))
                    if (animated and rt["animate"])
                    else 1.0
                )
                routes_out.append(
                    {
                        "uid": rt["uid"],
                        "label": rt["label"],
                        "mode": rt["mode"],
                        "distance_km": dkm,
                        "duration_min": dmin,
                        "color": rt["color"],
                        "linewidth": rt["linewidth"],
                        "animate": rt["animate"],
                        "progress": round(prog, 4),
                        "coords": [[round(lon, 6), round(lat, 6)] for lat, lon in poly_latlon],
                        "frames": None,
                    }
                )

            if self.explicit_bbox is not None:
                s_b, w_b, n_b, e_b = self.explicit_bbox
            elif all_lats and all_lons:
                s_b, w_b, n_b, e_b = (min(all_lats), min(all_lons), max(all_lats), max(all_lons))
            else:
                d_lat = self.radius_m / 111_320.0
                d_lon = self.radius_m / (111_320.0 * max(0.2, math.cos(math.radians(clat))))
                s_b, w_b, n_b, e_b = (clat - d_lat, clon - d_lon, clat + d_lat, clon + d_lon)

        return {
            "bbox": [round(s_b, 6), round(w_b, 6), round(n_b, 6), round(e_b, 6)],
            "value_mode": value_mode,
            "vmin": round(v_lo, 6),
            "vmax": round(v_hi, 6),
            "countries": countries_out,
            "roads": roads_out,
            "buildings": buildings_out,
            "parks": parks_out,
            "water": water_out,
            "pins": pins_out,
            "routes": routes_out,
            "arcs": list(self._arcs),
            "icons": icons_out,
        }

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        st = self._compile_state_at(
            t=t,
            step_index=step_index,
            total_budget=3.0,
            animated=True,
        )
        return {
            "id": self.id,
            "route_progress": [r["progress"] for r in st["routes"]],
            "country_fills": {c["iso2"]: c["fill"] for c in st["countries"] if c["fill"]},
        }

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        resolved = resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        is_anim = (bake_duration is not None and bake_duration > 0 and self.is_dynamic) or float(t) > 0.0
        budget = float(bake_duration) if bake_duration is not None and bake_duration > 0 else 3.0

        st = self._compile_state_at(
            t=t,
            step_index=step_index,
            total_budget=budget,
            animated=is_anim,
        )

        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, round(bake_duration * fps))
            for rt in st["routes"]:
                if rt["animate"]:
                    rt["frames"] = [
                        round(min(1.0, max(0.04, (fi / max(1, n_frames - 1)) / 0.85)), 4)
                        for fi in range(n_frames)
                    ]
                    rt["progress"] = rt["frames"][0]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "scope": self.scope,
            "map_style": self.map_style,
            "region": self.region,
            "bbox": st["bbox"],
            "value_mode": st["value_mode"],
            "cmap": self.cmap,
            "colorbar": self.colorbar and st["value_mode"] == "heatmap",
            "colorbar_label": self.colorbar_label,
            "vmin": st["vmin"],
            "vmax": st["vmax"],
            "unit": self.unit,
            "precision": self.precision,
            "scale_bar": self.scale_bar,
            "graticule": self.graticule,
            "label": self.label,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": st["icons"],
            "countries": st["countries"],
            "roads": st["roads"],
            "buildings": st["buildings"],
            "parks": st["parks"],
            "water": st["water"],
            "pins": st["pins"],
            "routes": st["routes"],
            "arcs": st["arcs"],
        }


def geomap(
    countries: (
        Mapping[str, float | str]
        | Callable[[float], Mapping[str, float | str]]
        | Iterator[Mapping[str, float | str]]
        | None
    ) = None,
    *,
    scope: str = "global",
    map_style: str | None = None,
    region: str = "world",
    focus: Sequence[str] | None = None,
    center: tuple[float, float] | Sequence[float] | str | None = None,
    radius_m: float = 700.0,
    bbox: tuple[float, float, float, float] | Sequence[float] | None = None,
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
    enrich: bool = False,
    google_api_key: str | None = None,
    offline: bool = False,
    card_title: str = "",
    description: str = "",
    color: str | None = None,
    size: tuple[int, int] = (920, 540),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    fps: int = 30,
    toolbar: bool | Mapping[str, bool] = True,
    style: Mapping[str, Any] | None = None,
) -> Geomap:
    """Create a standalone `Geomap` visual (`scope='global' | 'local'`, `map_style='lowpoly' | 'realistic' | 'streets' | 'buildings'`)."""
    return Geomap(
        countries=countries,
        scope=scope,
        map_style=map_style,
        region=region,
        focus=focus,
        center=center,
        radius_m=radius_m,
        bbox=bbox,
        osm_data=osm_data,
        cmap=cmap,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        vmin=vmin,
        vmax=vmax,
        unit=unit,
        precision=precision,
        scale_bar=scale_bar,
        graticule=graticule,
        enrich=enrich,
        google_api_key=google_api_key,
        offline=offline,
        card_title=card_title,
        description=description,
        color=color,
        size=size,
        title=title,
        subtitle=subtitle,
        theme=theme,
        fps=fps,
        toolbar=toolbar,
        style=style,
    )


def _resolve_map_palette(cs: Mapping[str, Any], scope: str, map_style: str) -> dict[str, str]:
    is_rev = cs["variant"] == "reverse"
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    is_dark = hex_luminance(txt_hex) > 0.5  # light text implies dark card background!
    if scope == "global":
        if map_style == "realistic":
            return {
                "bg": "#081829" if is_dark else "#dbeafe",
                "coast_glow": "#0ea5e9" if is_dark else "#93c5fd",
                "land": "#1e332a" if is_dark else "#e7efe2",
                "land_alt": "#294236" if is_dark else "#dce7d4",
                "border": "#64748b" if is_dark else "#94a3b8",
                "grid": "#38bdf8" if is_dark else "#64748b",
            }
        return {
            "bg": "#0b1526" if is_dark else "#eff6ff",
            "coast_glow": "#1e293b" if is_dark else "#cbd5e1",
            "land": "#1e293b" if is_dark else "#cbd5e1",
            "land_alt": "#263449" if is_dark else "#dbe3ee",
            "border": "#475569" if is_dark else "#94a3b8",
            "grid": "#64748b" if is_dark else "#94a3b8",
        }
    # Local streets / buildings
    return {
        "bg": "#0f172a" if is_dark else "#f1f5f9",
        "park": "#132f26" if is_dark else "#dcfce7",
        "water": "#0c2d48" if is_dark else "#bae6fd",
        "road_casing": "#090d16" if is_dark else "#cbd5e1",
        "road_major": "#475569" if is_dark else "#ffffff",
        "road_minor": "#334155" if is_dark else "#f8fafc",
        "bldg_roof": "#334155" if is_dark else "#e2e8f0",
        "bldg_wall": "#1e293b" if is_dark else "#cbd5e1",
        "bldg_edge": "#64748b" if is_dark else "#94a3b8",
    }


def _arc_bezier_points(
    src_xy: tuple[float, float],
    dst_xy: tuple[float, float],
    curvature: float,
    steps: int = 28,
) -> list[tuple[float, float]]:
    x0, y0 = src_xy
    x1, y1 = dst_xy
    mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 1e-4:
        return [src_xy, dst_xy]
    # Lift control point upward/perpendicular
    nx, ny = -dy / dist, dx / dist
    if ny > 0:
        nx, ny = -nx, -ny
    cx = mx + nx * dist * abs(curvature)
    cy = my + ny * dist * abs(curvature)
    out: list[tuple[float, float]] = []
    for i in range(steps + 1):
        u = i / steps
        om = 1.0 - u
        px = om * om * x0 + 2.0 * om * u * cx + u * u * x1
        py = om * om * y0 + 2.0 * om * u * cy + u * u * y1
        out.append((px, py))
    return out


def _format_cbar_val(v: float, prec: int | None, unit: str) -> str:
    if prec is not None:
        return f"{v:.{prec}f}{unit}"
    if abs(v - round(v)) < 1e-4:
        return f"{int(round(v))}{unit}"
    return f"{v:.1f}{unit}"


def _point_in_poly_2d(px: float, py: float, pts: Sequence[tuple[float, float]]) -> bool:
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _draw_star_pillow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r_out: float,
    fill_col: Any,
) -> None:
    r_in = r_out * 0.44
    pts: list[tuple[float, float]] = []
    for k in range(10):
        ang = -math.pi * 0.5 + k * (math.pi / 5.0)
        rad = r_out if k % 2 == 0 else r_in
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    draw.polygon(pts, fill=fill_col)


def _render_geomap_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: dict[str, Any],
    cs: dict[str, Any],
    cw: int,
    ch: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    icons_map: dict[str, Any] = helpers.get("icons") or cell.get("icons") or {}
    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    muted_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    label = str(cell.get("label") or "").strip()
    pad_x = 16.0 * s
    top_y = 13.0 * s
    if label:
        f_hdr = load_font(max(10, round(13.5 * fscale * s)), bold=True, mono=is_mono)
        tdraw.text((pad_x, top_y), label, fill=rgba(txt_hex, 0.96), font=f_hdr, anchor="lt")
        top_y += 24.0 * fscale * s

    show_cbar = bool(cell.get("colorbar")) and cell.get("value_mode") == "heatmap"
    cbar_reserve = 58.0 * fscale * s if show_cbar else 0.0

    mx0 = pad_x
    my0 = top_y
    mw = max(60.0 * s, float(cw) - 2.0 * pad_x - cbar_reserve)
    mh = max(60.0 * s, float(ch) - my0 - 14.0 * s)

    raw_bbox = cell.get("bbox") or [34.8, -11.5, 70.5, 35.0]
    bbox = fit_aspect_bbox(
        float(raw_bbox[0]),
        float(raw_bbox[1]),
        float(raw_bbox[2]),
        float(raw_bbox[3]),
        mw / max(1.0, mh),
        pad_frac=0.06,
    )

    scope = str(cell.get("scope", "global"))
    map_style = str(cell.get("map_style", "lowpoly"))
    pal = _resolve_map_palette(cs, scope, map_style)

    layer = Image.new("RGBA", (max(4, int(round(mw))), max(4, int(round(mh)))), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)
    lw_i, lh_i = layer.size

    is_no_bg = bool(cs.get("no_bg"))
    # Rounded map background (omitted in no_bg mode so map polygons float directly over slide/page!)
    if not is_no_bg:
        ldraw.rounded_rectangle([0, 0, lw_i - 1, lh_i - 1], radius=max(4, round(9.0 * s)), fill=rgba(pal["bg"], 0.94))

    def _proj(lon: float, lat: float) -> tuple[float, float]:
        return project_lon_lat(lon, lat, bbox, 0.0, 0.0, float(lw_i), float(lh_i))

    span_km_horiz = max(0.05, haversine_km(0.5 * (bbox[0] + bbox[2]), bbox[1], 0.5 * (bbox[0] + bbox[2]), bbox[3]))
    px_per_meter = float(lw_i) / (span_km_horiz * 1000.0)

    if scope == "global":
        # Graticule lines
        if cell.get("graticule", True):
            for glat in range(-60, 81, 20):
                if bbox[0] <= glat <= bbox[2]:
                    _, gy = _proj(bbox[1], float(glat))
                    ldraw.line([(0, gy), (lw_i, gy)], fill=rgba(pal["grid"], 0.16), width=max(1, round(1.0 * s)))
            for glon in range(-180, 181, 30):
                if bbox[1] <= glon <= bbox[3]:
                    gx, _ = _proj(float(glon), bbox[0])
                    ldraw.line([(gx, 0), (gx, lh_i)], fill=rgba(pal["grid"], 0.16), width=max(1, round(1.0 * s)))

        countries = cell.get("countries") or []
        f_clip_box = (bbox[0] - 4.0, bbox[1] - 6.0, bbox[2] + 4.0, bbox[3] + 6.0)
        # Pass 1: base land polygons + crystalline low-poly facets
        for idx_c, c in enumerate(countries):
            is_colored = c.get("fill") is not None
            base_fill = str(c.get("fill") or (pal["land"] if idx_c % 2 == 0 else pal["land_alt"]))
            for _r_idx, ring in enumerate(c.get("rings") or ()):
                pts = [_proj(float(p[0]), float(p[1])) for p in ring]
                if len(pts) < 3:
                    continue
                if map_style == "realistic" and not is_colored:
                    ldraw.line(pts, fill=rgba(pal["coast_glow"], 0.22), width=max(2, round(3.0 * s)))
                # Watertight solid base fill (prevents subpixel cracks between facets)
                ldraw.polygon(
                    pts,
                    fill=rgba(base_fill, 0.96 if is_colored else 0.88),
                )
                ring_facets = (
                    compute_lowpoly_facets(tuple((float(p[0]), float(p[1])) for p in ring), f_clip_box)
                    if map_style == "lowpoly"
                    else []
                )
                if ring_facets:
                    rx_vals = [p[0] for p in pts]
                    ry_vals = [p[1] for p in pts]
                    bx0 = max(0, int(math.floor(min(rx_vals))) - 2)
                    by0 = max(0, int(math.floor(min(ry_vals))) - 2)
                    bx1 = min(lw_i, int(math.ceil(max(rx_vals))) + 2)
                    by1 = min(lh_i, int(math.ceil(max(ry_vals))) + 2)
                    bw_r, bh_r = bx1 - bx0, by1 - by0
                    if bw_r > 2 and bh_r > 2:
                        f_img = Image.new("RGBA", (bw_r, bh_r), rgba(base_fill, 0.96 if is_colored else 0.88))
                        f_dr = ImageDraw.Draw(f_img)
                        for fc in ring_facets:
                            fp1 = _proj(float(fc[0][0]), float(fc[0][1]))
                            fp2 = _proj(float(fc[1][0]), float(fc[1][1]))
                            fp3 = _proj(float(fc[2][0]), float(fc[2][1]))
                            sh = float(fc[3]) * (1.0 if is_colored else 0.65)
                            f_col = (
                                lighten_hex(base_fill, min(0.32, sh * 1.45))
                                if sh >= 0.0
                                else mix_hex(base_fill, "#020617", min(0.36, -sh * 1.65))
                            )
                            loc_tri = [(fp1[0] - bx0, fp1[1] - by0), (fp2[0] - bx0, fp2[1] - by0), (fp3[0] - bx0, fp3[1] - by0)]
                            f_dr.polygon(
                                loc_tri,
                                fill=rgba(f_col, 0.96 if is_colored else 0.90),
                                outline=rgba("#ffffff" if is_colored else pal["border"], 0.15 if is_colored else 0.09),
                            )
                        mask_img = Image.new("L", (bw_r, bh_r), 0)
                        ImageDraw.Draw(mask_img).polygon([(p[0] - bx0, p[1] - by0) for p in pts], fill=255)
                        layer.paste(f_img, (bx0, by0), mask_img)
                        ldraw = ImageDraw.Draw(layer)

        # Pass 2: crisp shared topological borders (colored countries drawn on top for clean highlight)
        for pass_colored in (False, True):
            for c in countries:
                is_colored = c.get("fill") is not None
                if is_colored != pass_colored:
                    continue
                b_col = "#e2e8f0" if is_colored else pal["border"]
                b_op = 0.72 if is_colored else 0.55
                b_w = max(1, round((1.35 if is_colored else 1.0) * s))
                for ring in c.get("rings") or ():
                    pts = [_proj(float(p[0]), float(p[1])) for p in ring]
                    if len(pts) >= 3:
                        ldraw.line(pts, fill=rgba(b_col, b_op), width=b_w, joint="curve")
    else:
        # Local parks & water
        for pk in cell.get("parks") or ():
            pts = [_proj(float(p[0]), float(p[1])) for p in pk]
            if len(pts) >= 3:
                ldraw.polygon(pts, fill=rgba(pal["park"], 0.85))
        for wt in cell.get("water") or ():
            pts = [_proj(float(p[0]), float(p[1])) for p in wt]
            if len(pts) >= 2:
                ldraw.line(pts, fill=rgba(pal["water"], 0.92), width=max(3, round(6.5 * s)))

        # Flat building footprints first when in 'streets' mode
        buildings = cell.get("buildings") or []
        if map_style == "streets":
            for bl in buildings:
                pts = [_proj(float(p[0]), float(p[1])) for p in (bl.get("coords") or ())]
                if len(pts) >= 3:
                    ldraw.polygon(pts, fill=rgba(pal["bldg_roof"], 0.28), outline=rgba(pal["bldg_edge"], 0.22))

        # Cased road network (two passes: casing then inner lane)
        roads = cell.get("roads") or []
        tier_w = {
            "motorway": 6.2,
            "primary": 5.0,
            "secondary": 3.8,
            "tertiary": 2.9,
            "residential": 2.1,
            "pedestrian": 1.5,
        }
        for rd in roads:
            pts = [_proj(float(p[0]), float(p[1])) for p in (rd.get("coords") or ())]
            if len(pts) < 2:
                continue
            w_base = tier_w.get(str(rd.get("tier", "residential")), 2.1) * s
            ldraw.line(pts, fill=rgba(pal["road_casing"], 0.85), width=max(2, round(w_base + 2.0 * s)))
        for rd in roads:
            pts = [_proj(float(p[0]), float(p[1])) for p in (rd.get("coords") or ())]
            if len(pts) < 2:
                continue
            tier = str(rd.get("tier", "residential"))
            w_base = tier_w.get(tier, 2.1) * s
            col_r = pal["road_major"] if tier in ("motorway", "primary", "secondary") else pal["road_minor"]
            ldraw.line(pts, fill=rgba(col_r, 0.96), width=max(1, round(w_base)))

        # 2.5D extruded buildings (sorted back-to-front by screen Y)
        if map_style == "buildings" and buildings:
            projected_bldgs: list[tuple[float, float, list[tuple[float, float]]]] = []
            for bl in buildings:
                pts = [_proj(float(p[0]), float(p[1])) for p in (bl.get("coords") or ())]
                if len(pts) >= 3:
                    max_gy = max(p[1] for p in pts)
                    projected_bldgs.append((max_gy, float(bl.get("height") or 12.0), pts))
            projected_bldgs.sort(key=lambda item: item[0])

            for _mgy, bh_m, g_pts in projected_bldgs:
                h_px = min(24.0 * s, max(4.0 * s, bh_m * px_per_meter * 0.62))
                ox, oy = -0.32 * h_px, -0.86 * h_px
                # Ground drop shadow
                sh_pts = [(gx + 0.36 * h_px, gy + 0.28 * h_px) for gx, gy in g_pts]
                ldraw.polygon(sh_pts, fill=rgba("#000000", 0.22))
                r_pts = [(gx + ox, gy + oy) for gx, gy in g_pts]
                # Extruded walls
                for k in range(len(g_pts) - 1):
                    gx0, gy0 = g_pts[k]
                    gx1, gy1 = g_pts[k + 1]
                    rx0, ry0 = r_pts[k]
                    rx1, ry1 = r_pts[k + 1]
                    shade = mix_hex(pal["bldg_wall"], "#000000", 0.18 if gx1 < gx0 else 0.04)
                    ldraw.polygon(
                        [(gx0, gy0), (gx1, gy1), (rx1, ry1), (rx0, ry0)],
                        fill=rgba(shade, 0.95),
                        outline=rgba(pal["bldg_edge"], 0.35),
                    )
                # Sunlit roof
                roof_hex = lighten_hex(pal["bldg_roof"], 0.12)
                ldraw.polygon(r_pts, fill=rgba(roof_hex, 0.97), outline=rgba(pal["bldg_edge"], 0.65))

    # Geodesic / network arcs (sleek outer glow + fine crisp core + endpoint nodes)
    for arc in cell.get("arcs") or ():
        s_xy = _proj(float(arc["src"][0]), float(arc["src"][1]))
        d_xy = _proj(float(arc["dst"][0]), float(arc["dst"][1]))
        b_pts = _arc_bezier_points(s_xy, d_xy, float(arc.get("curvature", 0.24)), steps=36)
        col_a = str(arc.get("color") or cs["accent"])
        lw_a = max(1, round(float(arc.get("linewidth", 2.0)) * 0.85 * s))
        ldraw.line(b_pts, fill=rgba(col_a, 0.24), width=lw_a + max(2, round(3.2 * s)))
        if arc.get("dashed", True):
            for bi in range(0, len(b_pts) - 1, 2):
                ldraw.line([b_pts[bi], b_pts[bi + 1]], fill=rgba(lighten_hex(col_a, 0.22), 0.96), width=lw_a)
        else:
            ldraw.line(b_pts, fill=rgba(lighten_hex(col_a, 0.22), 0.96), width=lw_a)
        for ex, ey in (s_xy, d_xy):
            er = 2.6 * s
            ldraw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=rgba("#ffffff", 0.95), outline=rgba(col_a, 1.0))

    # Shortest-path routes (with halo + progressive animation slice)
    for rt in cell.get("routes") or ():
        prog = float(rt.get("progress", 1.0))
        sliced = _slice_polyline_by_progress(rt.get("coords") or (), prog)
        pts = [_proj(float(p[0]), float(p[1])) for p in sliced]
        if len(pts) >= 2:
            col_rt = str(rt.get("color") or cs["accent"])
            lw_rt = max(2, round(float(rt.get("linewidth", 3.2)) * s))
            ldraw.line(pts, fill=rgba("#090d16", 0.55), width=lw_rt + max(2, round(2.4 * s)))
            ldraw.line(pts, fill=rgba(col_rt, 0.98), width=lw_rt)
            if rt.get("animate") and prog < 0.999:
                hx, hy = pts[-1]
                hr = 4.5 * s
                ldraw.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=rgba("#ffffff", 1.0), outline=rgba(col_rt, 1.0), width=max(1, round(2.0 * s)))

    # Pin coverage halos, Teardrop pins + embedded fx.Icon, and 'always' info bubbles
    pins = cell.get("pins") or []
    for p in pins:
        px, py = _proj(float(p["lon"]), float(p["lat"]))
        p_col = str(p.get("color") or cs["accent"])
        if p.get("radius_m"):
            rad_px = max(6.0 * s, float(p["radius_m"]) * px_per_meter)
            ldraw.ellipse(
                [px - rad_px, py - rad_px, px + rad_px, py + rad_px],
                fill=rgba(p_col, 0.16),
                outline=rgba(p_col, 0.62),
                width=max(1, round(1.4 * s)),
            )

    bubbles_to_draw: list[tuple[float, float, float, dict[str, Any], str]] = []
    for p in pins:
        px, py = _proj(float(p["lon"]), float(p["lat"]))
        p_col = str(p.get("color") or cs["accent"])
        psize = float(p.get("size", 1.0))
        r_head = 12.0 * psize * fscale * s
        td_pts, hcx, hcy = _teardrop_polygon_points(px, py, r_head)

        # Ground ellipse shadow beneath tip
        ldraw.ellipse(
            [px - r_head * 0.52, py - r_head * 0.16, px + r_head * 0.52, py + r_head * 0.18],
            fill=rgba("#000000", 0.34),
        )
        # Teardrop body
        ldraw.polygon(td_pts, fill=rgba(p_col, 0.98), outline=rgba("#ffffff", 0.90))
        # Inner medallion replacing the classic teardrop hole
        med_hex = "#ffffff" if hex_luminance(p_col) < 0.58 else "#0f172a"
        r_med = r_head * 0.58
        ldraw.ellipse([hcx - r_med, hcy - r_med, hcx + r_med, hcy + r_med], fill=rgba(med_hex, 0.98))

        ic_id = p.get("icon_id")
        if ic_id and str(ic_id) in icons_map:
            ic_spec = icons_map[str(ic_id)]
            ic_base_r = (r_head * 0.36) if ic_spec.get("badge") else (r_head * 0.44)
            ic_tint = p_col if med_hex == "#ffffff" else "#f8fafc"
            draw_icon_on_pillow(layer, ic_spec, hcx, hcy, ic_base_r, ic_tint)
            ldraw = ImageDraw.Draw(layer)
        else:
            r_dot = r_head * 0.24
            ldraw.ellipse([hcx - r_dot, hcy - r_dot, hcx + r_dot, hcy + r_dot], fill=rgba(p_col, 0.95))

        if p.get("bubble") == "always" and (p.get("label") or p.get("description")):
            bubbles_to_draw.append((px, hcy - r_head, r_head, p, p_col))

    # Render pinned ('always') info bubbles above teardrop heads
    f_bub_t = load_font(max(9, round(10.5 * fscale * s)), bold=True, mono=is_mono)
    f_bub_s = load_font(max(8, round(9.2 * fscale * s)), bold=False, mono=is_mono)
    for bx_anchor, by_top, _rh_p, p_info, p_col in bubbles_to_draw:
        base_title = str(p_info.get("label") or "Pin")
        has_rat = p_info.get("rating") is not None
        rat_txt = f"{float(p_info['rating']):.1f}" if has_rat else ""
        sub_t = str(p_info.get("description") or p_info.get("category") or p_info.get("address") or "")
        if len(sub_t) > 42:
            sub_t = sub_t[:39] + "..."
        tw1 = ldraw.textlength(base_title, font=f_bub_t) + (
            (18.0 * fscale * s + ldraw.textlength(rat_txt, font=f_bub_t)) if has_rat else 0.0
        )
        tw2 = ldraw.textlength(sub_t, font=f_bub_s) if sub_t else 0.0
        bw = max(72.0 * s, max(tw1, tw2) + 18.0 * s)
        bh = (36.0 if sub_t else 22.0) * fscale * s
        bx0 = max(4.0 * s, min(float(lw_i) - bw - 4.0 * s, bx_anchor - bw * 0.5))
        by0 = max(4.0 * s, by_top - bh - 7.0 * s)
        ldraw.rounded_rectangle(
            [bx0, by0, bx0 + bw, by0 + bh],
            radius=max(4, round(6.5 * s)),
            fill=rgba("#0f172a", 0.92),
            outline=rgba(p_col, 0.85),
            width=max(1, round(1.3 * s)),
        )
        ldraw.text((bx0 + 9.0 * s, by0 + 5.0 * fscale * s), base_title, fill=rgba("#f8fafc", 0.98), font=f_bub_t, anchor="lt")
        if has_rat:
            title_w = ldraw.textlength(base_title, font=f_bub_t)
            st_cx = bx0 + 9.0 * s + title_w + 9.5 * fscale * s
            st_cy = by0 + 10.5 * fscale * s
            _draw_star_pillow(ldraw, st_cx, st_cy, 4.6 * fscale * s, rgba("#fbbf24", 1.0))
            ldraw.text((st_cx + 6.5 * fscale * s, by0 + 5.0 * fscale * s), rat_txt, fill=rgba("#fbbf24", 0.98), font=f_bub_t, anchor="lt")
        if sub_t:
            ldraw.text((bx0 + 9.0 * s, by0 + 20.0 * fscale * s), sub_t, fill=rgba("#cbd5e1", 0.92), font=f_bub_s, anchor="lt")

    # Metric scale bar in bottom-left corner
    if cell.get("scale_bar", True):
        sc_km, sc_lbl = _nice_scale_distance_km(span_km_horiz)
        bar_px = max(28.0 * s, min(float(lw_i) * 0.32, sc_km * 1000.0 * px_per_meter))
        sx0 = 12.0 * s
        sy0 = float(lh_i) - 12.0 * s
        f_sc = load_font(max(8, round(9.5 * fscale * s)), bold=True, mono=True)
        ldraw.rounded_rectangle(
            [sx0 - 5.0 * s, sy0 - 18.0 * fscale * s, sx0 + bar_px + 7.0 * s, sy0 + 4.0 * s],
            radius=max(3, round(4.0 * s)),
            fill=rgba("#0f172a", 0.72),
        )
        ldraw.line([(sx0, sy0), (sx0 + bar_px, sy0)], fill=rgba("#f8fafc", 0.92), width=max(2, round(2.0 * s)))
        ldraw.line([(sx0, sy0 - 4.0 * s), (sx0, sy0)], fill=rgba("#f8fafc", 0.92), width=max(1, round(1.6 * s)))
        ldraw.line([(sx0 + bar_px, sy0 - 4.0 * s), (sx0 + bar_px, sy0)], fill=rgba("#f8fafc", 0.92), width=max(1, round(1.6 * s)))
        ldraw.text((sx0 + bar_px * 0.5, sy0 - 5.0 * s), sc_lbl, fill=rgba("#f8fafc", 0.95), font=f_sc, anchor="mb")

    # Subtle outer frame border around map viewport (omitted in no_bg mode)
    if not is_no_bg:
        ldraw.rounded_rectangle(
            [0, 0, lw_i - 1, lh_i - 1],
            radius=max(4, round(9.0 * s)),
            outline=rgba(muted_hex, 0.32),
            width=max(1, round(1.2 * s)),
        )
    tdraw._image.alpha_composite(layer, dest=(int(round(mx0)), int(round(my0))))  # type: ignore[attr-defined]

    # Optional vertical colorbar for country heatmap
    if show_cbar:
        cb_x = mx0 + mw + 10.0 * s
        cb_w = 11.0 * fscale * s
        cb_y = my0 + 8.0 * s
        cb_h = max(40.0 * s, mh - 16.0 * s)
        n_steps = max(24, int(round(cb_h)))
        cmap_name = str(cell.get("cmap", "viridis"))
        for si in range(n_steps):
            frac = 1.0 - si / max(1, n_steps - 1)
            col_c = sample_field_colormap_hex(frac, cmap_name)
            y_a = cb_y + (si / n_steps) * cb_h
            y_b = cb_y + ((si + 1) / n_steps) * cb_h
            tdraw.rectangle([cb_x, y_a, cb_x + cb_w, y_b + 1], fill=rgba(col_c, 0.96))
        tdraw.rectangle([cb_x, cb_y, cb_x + cb_w, cb_y + cb_h], outline=rgba(muted_hex, 0.45), width=max(1, round(1.0 * s)))
        f_cb = load_font(max(8, round(9.5 * fscale * s)), bold=False, mono=True)
        unit = str(cell.get("unit", ""))
        prec = cell.get("precision")
        v_hi = float(cell.get("vmax", 1.0))
        v_lo = float(cell.get("vmin", 0.0))
        tdraw.text((cb_x + cb_w + 5.0 * s, cb_y), _format_cbar_val(v_hi, prec, unit), fill=rgba(muted_hex, 0.92), font=f_cb, anchor="lt")
        tdraw.text((cb_x + cb_w + 5.0 * s, cb_y + cb_h), _format_cbar_val(v_lo, prec, unit), fill=rgba(muted_hex, 0.92), font=f_cb, anchor="lb")


def _render_geomap_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    muted_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    fam_esc = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
    icons_map: dict[str, Any] = cell.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    out: list[str] = []
    label = str(cell.get("label") or "").strip()
    pad_x = 14.0
    top_y = ry + 12.0
    if label:
        out.append(
            f'<text x="{rx + pad_x:.1f}" y="{top_y + 11.0 * fscale:.1f}" fill="{txt_hex}" '
            f'font-family="{fam_esc}" font-size="{12.5 * fscale:.1f}" font-weight="700">'
            f"{html.escape(label)}</text>"
        )
        top_y += 22.0 * fscale

    show_cbar = bool(cell.get("colorbar")) and cell.get("value_mode") == "heatmap"
    cbar_reserve = 56.0 * fscale if show_cbar else 0.0
    mx0 = rx + pad_x
    my0 = top_y
    mw = max(60.0, rw - 2.0 * pad_x - cbar_reserve)
    mh = max(60.0, ry + rh - my0 - 12.0)

    raw_bbox = cell.get("bbox") or [34.8, -11.5, 70.5, 35.0]
    bbox = fit_aspect_bbox(
        float(raw_bbox[0]),
        float(raw_bbox[1]),
        float(raw_bbox[2]),
        float(raw_bbox[3]),
        mw / max(1.0, mh),
        pad_frac=0.06,
    )
    scope = str(cell.get("scope", "global"))
    map_style = str(cell.get("map_style", "lowpoly"))
    pal = _resolve_map_palette(cs, scope, map_style)

    is_no_bg = bool(cs.get("no_bg"))
    clip_id = f"geo_clip_{html.escape(str(cell.get('id', 'c')))}"
    out.append(
        f'<defs><clipPath id="{clip_id}">'
        f'<rect x="{mx0:.1f}" y="{my0:.1f}" width="{mw:.1f}" height="{mh:.1f}" rx="9" />'
        f"</clipPath></defs>"
    )
    out.append(f'<g clip-path="url(#{clip_id})">')
    if not is_no_bg:
        out.append(f'<rect x="{mx0:.1f}" y="{my0:.1f}" width="{mw:.1f}" height="{mh:.1f}" fill="{pal["bg"]}" fill-opacity="0.94" />')

    def _proj(lon: float, lat: float) -> tuple[float, float]:
        return project_lon_lat(lon, lat, bbox, mx0, my0, mw, mh)

    span_km_horiz = max(0.05, haversine_km(0.5 * (bbox[0] + bbox[2]), bbox[1], 0.5 * (bbox[0] + bbox[2]), bbox[3]))
    px_per_meter = mw / (span_km_horiz * 1000.0)

    if scope == "global":
        f_clip_svg = (bbox[0] - 4.0, bbox[1] - 6.0, bbox[2] + 4.0, bbox[3] + 6.0)
        for idx_c, c in enumerate(cell.get("countries") or ()):
            is_colored = c.get("fill") is not None
            base_fill = str(c.get("fill") or (pal["land"] if idx_c % 2 == 0 else pal["land_alt"]))
            op = "0.96" if is_colored else "0.88"
            for r_idx, ring in enumerate(c.get("rings") or ()):
                pts_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in (_proj(float(p[0]), float(p[1])) for p in ring))
                out.append(
                    f'<polygon points="{pts_str}" fill="{base_fill}" fill-opacity="{op}" />'
                )
                svg_facets = (
                    compute_lowpoly_facets(tuple((float(p[0]), float(p[1])) for p in ring), f_clip_svg)
                    if map_style == "lowpoly"
                    else []
                )
                if svg_facets:
                    rc_id = f"{clip_id}_{idx_c}_{r_idx}"
                    out.append(f'<defs><clipPath id="{rc_id}"><polygon points="{pts_str}" /></clipPath></defs>')
                    out.append(f'<g clip-path="url(#{rc_id})">')
                    for fc in svg_facets:
                        fp1 = _proj(float(fc[0][0]), float(fc[0][1]))
                        fp2 = _proj(float(fc[1][0]), float(fc[1][1]))
                        fp3 = _proj(float(fc[2][0]), float(fc[2][1]))
                        sh = float(fc[3]) * (1.0 if is_colored else 0.65)
                        f_col = (
                            lighten_hex(base_fill, min(0.32, sh * 1.45))
                            if sh >= 0.0
                            else mix_hex(base_fill, "#020617", min(0.36, -sh * 1.65))
                        )
                        bev_col = "#ffffff" if is_colored else pal["border"]
                        bev_op = "0.15" if is_colored else "0.09"
                        out.append(
                            f'<polygon points="{fp1[0]:.1f},{fp1[1]:.1f} {fp2[0]:.1f},{fp2[1]:.1f} {fp3[0]:.1f},{fp3[1]:.1f}" '
                            f'fill="{f_col}" fill-opacity="{op}" stroke="{bev_col}" stroke-opacity="{bev_op}" stroke-width="0.6" />'
                        )
                    out.append("</g>")
                b_col = "#e2e8f0" if is_colored else pal["border"]
                b_op = "0.72" if is_colored else "0.55"
                b_w = "1.25" if is_colored else "0.9"
                out.append(
                    f'<polygon points="{pts_str}" fill="none" stroke="{b_col}" stroke-opacity="{b_op}" stroke-width="{b_w}" stroke-linejoin="round" />'
                )
    else:
        for pk in cell.get("parks") or ():
            pts_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in (_proj(float(p[0]), float(p[1])) for p in pk))
            out.append(f'<polygon points="{pts_str}" fill="{pal["park"]}" fill-opacity="0.85" />')
        for wt in cell.get("water") or ():
            pts_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in (_proj(float(p[0]), float(p[1])) for p in wt))
            out.append(f'<polyline points="{pts_str}" fill="none" stroke="{pal["water"]}" stroke-width="6.5" stroke-linecap="round" />')
        tier_w = {"motorway": 6.2, "primary": 5.0, "secondary": 3.8, "tertiary": 2.9, "residential": 2.1, "pedestrian": 1.5}
        for rd in cell.get("roads") or ():
            pts_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in (_proj(float(p[0]), float(p[1])) for p in (rd.get("coords") or ())))
            tier = str(rd.get("tier", "residential"))
            wb = tier_w.get(tier, 2.1)
            col_r = pal["road_major"] if tier in ("motorway", "primary", "secondary") else pal["road_minor"]
            out.append(f'<polyline points="{pts_str}" fill="none" stroke="{pal["road_casing"]}" stroke-width="{wb + 1.8:.1f}" stroke-linecap="round" />')
            out.append(f'<polyline points="{pts_str}" fill="none" stroke="{col_r}" stroke-width="{wb:.1f}" stroke-linecap="round" />')
        if map_style == "buildings":
            for bl in cell.get("buildings") or ():
                g_pts = [_proj(float(p[0]), float(p[1])) for p in (bl.get("coords") or ())]
                if len(g_pts) < 3:
                    continue
                h_px = min(24.0, max(4.0, float(bl.get("height") or 12.0) * px_per_meter * 0.62))
                r_pts = [(gx - 0.32 * h_px, gy - 0.86 * h_px) for gx, gy in g_pts]
                for k in range(len(g_pts) - 1):
                    quad = f"{g_pts[k][0]:.1f},{g_pts[k][1]:.1f} {g_pts[k + 1][0]:.1f},{g_pts[k + 1][1]:.1f} {r_pts[k + 1][0]:.1f},{r_pts[k + 1][1]:.1f} {r_pts[k][0]:.1f},{r_pts[k][1]:.1f}"
                    out.append(f'<polygon points="{quad}" fill="{pal["bldg_wall"]}" stroke="{pal["bldg_edge"]}" stroke-opacity="0.35" stroke-width="0.6" />')
                roof_s = " ".join(f"{px:.1f},{py:.1f}" for px, py in r_pts)
                out.append(f'<polygon points="{roof_s}" fill="{lighten_hex(pal["bldg_roof"], 0.12)}" stroke="{pal["bldg_edge"]}" stroke-width="0.8" />')

    for arc in cell.get("arcs") or ():
        s_xy = _proj(float(arc["src"][0]), float(arc["src"][1]))
        d_xy = _proj(float(arc["dst"][0]), float(arc["dst"][1]))
        b_pts = _arc_bezier_points(s_xy, d_xy, float(arc.get("curvature", 0.24)))
        pts_s = " ".join(f"{px:.1f},{py:.1f}" for px, py in b_pts)
        dash = ' stroke-dasharray="5,4"' if arc.get("dashed", True) else ""
        out.append(
            f'<polyline points="{pts_s}" fill="none" stroke="{html.escape(str(arc.get("color") or cs["accent"]))}" '
            f'stroke-width="{float(arc.get("linewidth", 2.2)):.1f}"{dash} />'
        )

    for rt in cell.get("routes") or ():
        sliced = _slice_polyline_by_progress(rt.get("coords") or (), float(rt.get("progress", 1.0)))
        pts_s = " ".join(f"{px:.1f},{py:.1f}" for px, py in (_proj(float(p[0]), float(p[1])) for p in sliced))
        if pts_s:
            col_rt = html.escape(str(rt.get("color") or cs["accent"]))
            lw_rt = float(rt.get("linewidth", 3.2))
            out.append(f'<polyline points="{pts_s}" fill="none" stroke="#090d16" stroke-opacity="0.55" stroke-width="{lw_rt + 2.2:.1f}" stroke-linecap="round" stroke-linejoin="round" />')
            out.append(f'<polyline points="{pts_s}" fill="none" stroke="{col_rt}" stroke-width="{lw_rt:.1f}" stroke-linecap="round" stroke-linejoin="round" />')

    for p in cell.get("pins") or ():
        px, py = _proj(float(p["lon"]), float(p["lat"]))
        p_col = str(p.get("color") or cs["accent"])
        if p.get("radius_m"):
            rad_px = max(6.0, float(p["radius_m"]) * px_per_meter)
            out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{rad_px:.1f}" fill="{p_col}" fill-opacity="0.16" stroke="{p_col}" stroke-opacity="0.65" stroke-width="1.3" />')
        r_head = 12.0 * float(p.get("size", 1.0)) * fscale
        td_pts, hcx, hcy = _teardrop_polygon_points(px, py, r_head)
        td_str = " ".join(f"{qx:.1f},{qy:.1f}" for qx, qy in td_pts)
        med_hex = "#ffffff" if hex_luminance(p_col) < 0.58 else "#0f172a"
        out.append(f'<ellipse cx="{px:.1f}" cy="{py:.1f}" rx="{r_head * 0.5:.1f}" ry="{r_head * 0.17:.1f}" fill="#000000" fill-opacity="0.32" />')
        out.append(f'<polygon points="{td_str}" fill="{p_col}" stroke="#ffffff" stroke-width="1.2" />')
        out.append(f'<circle cx="{hcx:.1f}" cy="{hcy:.1f}" r="{r_head * 0.58:.1f}" fill="{med_hex}" />')
        ic_id = p.get("icon_id")
        if ic_id and str(ic_id) in icons_map:
            ic_spec = icons_map[str(ic_id)]
            ic_base_r = (r_head * 0.36) if ic_spec.get("badge") else (r_head * 0.44)
            ic_tint = p_col if med_hex == "#ffffff" else "#f8fafc"
            out.append(render_icon_svg_markup(ic_spec, hcx, hcy, ic_base_r, ic_tint))
        else:
            out.append(f'<circle cx="{hcx:.1f}" cy="{hcy:.1f}" r="{r_head * 0.24:.1f}" fill="{p_col}" />')

    out.append("</g>")
    if not is_no_bg:
        out.append(f'<rect x="{mx0:.1f}" y="{my0:.1f}" width="{mw:.1f}" height="{mh:.1f}" rx="9" fill="none" stroke="{muted_hex}" stroke-opacity="0.35" stroke-width="1.1" />')
    return out


def _render_geomap_tui(
    cell: dict[str, Any],
    inner_w: int,
    interior_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    accent_hex = str(helpers.get("accent_hex", "#38bdf8"))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    rst = "\x1b[0m" if ansi else ""

    map_h = max(3, interior_h - 1)
    canvas = BrailleCanvas(max(8, inner_w), map_h)
    pw, ph = canvas.px_w, canvas.px_h

    raw_bbox = cell.get("bbox") or [34.8, -11.5, 70.5, 35.0]
    bbox = fit_aspect_bbox(
        float(raw_bbox[0]),
        float(raw_bbox[1]),
        float(raw_bbox[2]),
        float(raw_bbox[3]),
        pw / max(1.0, ph),
        pad_frac=0.04,
    )

    def _proj(lon: float, lat: float) -> tuple[int, int]:
        fx_p, fy_p = project_lon_lat(lon, lat, bbox, 0.0, 0.0, float(pw - 1), float(ph - 1))
        return (int(round(fx_p)), int(round(fy_p)))

    if cell.get("scope") == "global":
        for c in cell.get("countries") or ():
            col = str(c.get("fill") or cs.get("muted", "#64748b"))
            for ring in c.get("rings") or ():
                for k in range(len(ring) - 1):
                    x0, y0 = _proj(float(ring[k][0]), float(ring[k][1]))
                    x1, y1 = _proj(float(ring[k + 1][0]), float(ring[k + 1][1]))
                    canvas.draw_line(x0, y0, x1, y1, col)
    else:
        for rd in cell.get("roads") or ():
            pts = rd.get("coords") or ()
            for k in range(len(pts) - 1):
                x0, y0 = _proj(float(pts[k][0]), float(pts[k][1]))
                x1, y1 = _proj(float(pts[k + 1][0]), float(pts[k + 1][1]))
                canvas.draw_line(x0, y0, x1, y1, str(cs.get("muted", "#64748b")))

    for rt in cell.get("routes") or ():
        pts = _slice_polyline_by_progress(rt.get("coords") or (), float(rt.get("progress", 1.0)))
        col_r = str(rt.get("color") or accent_hex)
        for k in range(len(pts) - 1):
            x0, y0 = _proj(float(pts[k][0]), float(pts[k][1]))
            x1, y1 = _proj(float(pts[k + 1][0]), float(pts[k + 1][1]))
            canvas.draw_line(x0, y0, x1, y1, col_r)

    for p in cell.get("pins") or ():
        px, py = _proj(float(p["lon"]), float(p["lat"]))
        col_p = str(p.get("color") or accent_hex)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                canvas.set_pixel(px + dx, py + dy, col_p)

    rows = canvas.render_rows(ansi=ansi, restore_seq=rst)
    n_pins = len(cell.get("pins") or ())
    n_rts = len(cell.get("routes") or ())
    footer_raw = f"scope={cell.get('scope')} · style={cell.get('map_style')} · pins={n_pins} · routes={n_rts}"
    footer_fit = footer_raw[:inner_w]
    if ansi:
        rows.append(f"{_ansi_fg(str(cs.get('muted', '#94a3b8')), True)}{footer_fit:<{inner_w}}{rst}")
    else:
        rows.append(f"{footer_fit:<{inner_w}}")
    return rows[:interior_h]


register_chart_renderers(
    "geomap",
    pillow=_render_geomap_pillow,
    svg=_render_geomap_svg,
    tui=_render_geomap_tui,
)
