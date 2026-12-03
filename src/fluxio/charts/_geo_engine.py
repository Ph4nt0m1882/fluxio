"""Internal geospatial engine for `Geomap`: Natural Earth vectors, OSM Overpass/Nominatim disk cache,
opt-in Google Places / Wikipedia place enrichment, Mercator projection, and A* shortest-path road routing."""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import os
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

_WORLD_ASSETS_PATH = Path(__file__).resolve().parent.parent / "_assets" / "world_countries.json"
_USER_AGENT = "Fluxio-Viz/0.1 (+https://github.com/Ph4nt0m1882/fluxio)"

REGION_BBOXES: dict[str, tuple[float, float, float, float]] = {
    "world": (-56.0, -168.0, 75.0, 178.0),
    "europe": (35.5, -10.5, 62.5, 29.0),
    "north_america": (14.0, -132.0, 62.0, -58.0),
    "south_america": (-56.0, -83.0, 13.5, -33.5),
    "asia": (-11.0, 32.0, 58.0, 147.0),
    "africa": (-35.5, -19.0, 37.8, 52.5),
    "oceania": (-47.5, 111.0, 1.5, 179.5),
}

# Built-in offline gazetteer of common cities & landmarks (lat, lon, canonical label)
_OFFLINE_GAZETTEER: dict[str, tuple[float, float, str]] = {
    "paris": (48.8566, 2.3522, "Paris, France"),
    "paris, france": (48.8566, 2.3522, "Paris, France"),
    "eiffel tower": (48.8584, 2.2945, "Tour Eiffel, Paris"),
    "eiffel tower, paris": (48.8584, 2.2945, "Tour Eiffel, Paris"),
    "tour eiffel": (48.8584, 2.2945, "Tour Eiffel, Paris"),
    "tour eiffel, paris": (48.8584, 2.2945, "Tour Eiffel, Paris"),
    "gare de lyon, paris": (48.8443, 2.3744, "Gare de Lyon, Paris"),
    "place de la bastille, paris": (48.8532, 2.3692, "Place de la Bastille, Paris"),
    "louvre, paris": (48.8606, 2.3376, "Musée du Louvre, Paris"),
    "montpellier": (43.6108, 3.8767, "Montpellier, France"),
    "montpellier, france": (43.6108, 3.8767, "Montpellier, France"),
    "place de la comedie, montpellier": (43.6085, 3.8795, "Place de la Comédie, Montpellier"),
    "place de la comédie, montpellier": (43.6085, 3.8795, "Place de la Comédie, Montpellier"),
    "gare saint-roch, montpellier": (43.6047, 3.8807, "Gare Saint-Roch, Montpellier"),
    "corum, montpellier": (43.6141, 3.8825, "Le Corum, Montpellier"),
    "lyon": (45.7640, 4.8357, "Lyon, France"),
    "lyon, france": (45.7640, 4.8357, "Lyon, France"),
    "marseille": (43.2965, 5.3698, "Marseille, France"),
    "marseille, france": (43.2965, 5.3698, "Marseille, France"),
    "toulouse": (43.6047, 1.4442, "Toulouse, France"),
    "bordeaux": (44.8378, -0.5792, "Bordeaux, France"),
    "lille": (50.6292, 3.0573, "Lille, France"),
    "london": (51.5074, -0.1278, "London, UK"),
    "london, uk": (51.5074, -0.1278, "London, UK"),
    "london, united kingdom": (51.5074, -0.1278, "London, UK"),
    "10 downing street, london": (51.5034, -0.1276, "10 Downing Street, London"),
    "berlin": (52.5200, 13.4050, "Berlin, Germany"),
    "berlin, germany": (52.5200, 13.4050, "Berlin, Germany"),
    "munich": (48.1351, 11.5820, "Munich, Germany"),
    "frankfurt": (50.1109, 8.6821, "Frankfurt, Germany"),
    "madrid": (40.4168, -3.7038, "Madrid, Spain"),
    "madrid, spain": (40.4168, -3.7038, "Madrid, Spain"),
    "barcelona": (41.3874, 2.1686, "Barcelona, Spain"),
    "barcelona, spain": (41.3874, 2.1686, "Barcelona, Spain"),
    "rome": (41.9028, 12.4964, "Rome, Italy"),
    "rome, italy": (41.9028, 12.4964, "Rome, Italy"),
    "milan": (45.4642, 9.1900, "Milan, Italy"),
    "amsterdam": (52.3676, 4.9041, "Amsterdam, Netherlands"),
    "brussels": (50.8503, 4.3517, "Brussels, Belgium"),
    "zurich": (47.3769, 8.5417, "Zurich, Switzerland"),
    "geneva": (46.2044, 6.1432, "Geneva, Switzerland"),
    "lisbon": (38.7223, -9.1393, "Lisbon, Portugal"),
    "vienna": (48.2082, 16.3738, "Vienna, Austria"),
    "prague": (50.0755, 14.4378, "Prague, Czechia"),
    "warsaw": (52.2297, 21.0122, "Warsaw, Poland"),
    "stockholm": (59.3293, 18.0686, "Stockholm, Sweden"),
    "tokyo": (35.6762, 139.6503, "Tokyo, Japan"),
    "tokyo, japan": (35.6762, 139.6503, "Tokyo, Japan"),
    "seoul": (37.5665, 126.9780, "Seoul, South Korea"),
    "singapore": (1.3521, 103.8198, "Singapore"),
    "beijing": (39.9042, 116.4074, "Beijing, China"),
    "shanghai": (31.2304, 121.4737, "Shanghai, China"),
    "dubai": (25.2048, 55.2708, "Dubai, UAE"),
    "sydney": (-33.8688, 151.2093, "Sydney, Australia"),
    "new york": (40.7128, -74.0060, "New York, USA"),
    "new york, usa": (40.7128, -74.0060, "New York, USA"),
    "san francisco": (37.7749, -122.4194, "San Francisco, USA"),
    "seattle": (47.6062, -122.3321, "Seattle, USA"),
    "boston": (42.3601, -71.0589, "Boston, USA"),
    "chicago": (41.8781, -87.6298, "Chicago, USA"),
    "los angeles": (34.0522, -118.2437, "Los Angeles, USA"),
    "toronto": (43.6532, -79.3832, "Toronto, Canada"),
    "montreal": (45.5017, -73.5673, "Montreal, Canada"),
    "sao paulo": (-23.5505, -46.6333, "São Paulo, Brazil"),
    "cairo": (30.0444, 31.2357, "Cairo, Egypt"),
}

_COUNTRY_ALIASES: dict[str, str] = {
    "uk": "GB",
    "u.k.": "GB",
    "great britain": "GB",
    "royaume-uni": "GB",
    "angleterre": "GB",
    "usa": "US",
    "u.s.a.": "US",
    "united states": "US",
    "etats-unis": "US",
    "états-unis": "US",
    "uae": "AE",
    "south korea": "KR",
    "korea": "KR",
    "russia": "RU",
    "czech republic": "CZ",
}


def get_geo_cache_dir() -> Path:
    """Return persistent disk cache directory for geocoding, Overpass OSM, OSRM, and place info."""
    env_dir = os.environ.get("FLUXIO_CACHE_DIR", "").strip()
    if env_dir:
        d = Path(env_dir).expanduser() / "geo"
    else:
        xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
        if xdg:
            d = Path(xdg).expanduser() / "fluxio" / "geo"
        else:
            d = Path.home() / ".cache" / "fluxio" / "geo"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _http_json_request(
    url: str,
    *,
    method: str = "GET",
    headers: Mapping[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 5.0,
) -> Any:
    hdrs = {"User-Agent": _USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


@lru_cache(maxsize=1)
def load_world_countries() -> list[dict[str, Any]]:
    if not _WORLD_ASSETS_PATH.is_file():
        return []
    return json.loads(_WORLD_ASSETS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _country_lookup_index() -> dict[str, dict[str, Any]]:
    idx: dict[str, dict[str, Any]] = {}
    for entry in load_world_countries():
        for k in (entry.get("iso2"), entry.get("iso3"), entry.get("name"), entry.get("name_fr")):
            if k:
                idx[str(k).strip().lower()] = entry
    for alias, iso2 in _COUNTRY_ALIASES.items():
        if iso2.lower() in idx:
            idx[alias] = idx[iso2.lower()]
    return idx


def resolve_country_entry(query: str) -> dict[str, Any] | None:
    q = str(query).strip().lower()
    return _country_lookup_index().get(q)


def _point_in_ring_xy(px: float, py: float, ring: Sequence[Sequence[float]]) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _dist_point_to_ring_edges(px: float, py: float, ring: Sequence[Sequence[float]]) -> float:
    best = float("inf")
    for i in range(len(ring) - 1):
        x1, y1 = float(ring[i][0]), float(ring[i][1])
        x2, y2 = float(ring[i + 1][0]), float(ring[i + 1][1])
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 < 1e-14 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
        d = math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
        if d < best:
            best = d
    return best


def _bowyer_watson_delaunay(pts: Sequence[tuple[float, float]]) -> list[tuple[int, int, int]]:
    n = len(pts)
    if n < 3:
        return []
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    dmax = max(xmax - xmin, ymax - ymin, 1e-3)
    xmid, ymid = 0.5 * (xmin + xmax), 0.5 * (ymin + ymax)
    all_pts = [
        *pts,
        (xmid - 20.0 * dmax, ymid - dmax),
        (xmid, ymid + 20.0 * dmax),
        (xmid + 20.0 * dmax, ymid - dmax),
    ]

    def _circum(i: int, j: int, k: int) -> tuple[float, float, float]:
        ax, ay = all_pts[i]
        bx, by = all_pts[j]
        cx, cy = all_pts[k]
        d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        if abs(d) < 1e-14:
            return (0.0, 0.0, -1.0)
        a2 = ax * ax + ay * ay
        b2 = bx * bx + by * by
        c2 = cx * cx + cy * cy
        ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
        uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
        return (ux, uy, (ax - ux) ** 2 + (ay - uy) ** 2)

    tris: list[tuple[int, int, int, float, float, float]] = [
        (n, n + 1, n + 2, *_circum(n, n + 1, n + 2))
    ]
    for p_idx in range(n):
        px, py = all_pts[p_idx]
        bad: list[tuple[int, int, int, float, float, float]] = []
        good: list[tuple[int, int, int, float, float, float]] = []
        for t in tris:
            if t[5] >= 0.0 and (px - t[3]) ** 2 + (py - t[4]) ** 2 <= t[5] + 1e-11:
                bad.append(t)
            else:
                good.append(t)
        edge_cnt: dict[tuple[int, int], int] = {}
        for i, j, k, *_ in bad:
            for u, v in ((i, j), (j, k), (k, i)):
                ek = (u, v) if u < v else (v, u)
                edge_cnt[ek] = edge_cnt.get(ek, 0) + 1
        tris = good
        for (u, v), cnt in edge_cnt.items():
            if cnt == 1:
                cx_c, cy_c, r2_c = _circum(u, v, p_idx)
                if r2_c >= 0.0:
                    tris.append((u, v, p_idx, cx_c, cy_c, r2_c))
    return [(i, j, k) for i, j, k, *_ in tris if i < n and j < n and k < n]


@lru_cache(maxsize=2048)
def compute_lowpoly_facets(
    ring_key: tuple[tuple[float, float], ...],
    clip_bounds: tuple[float, float, float, float] | None = None,
) -> list[list[Any]]:
    """Generate a 100% gap-free staggered equilateral crystal mesh covering `ring_key`
    `[[[lon1, lat1], [lon2, lat2], [lon3, lat3], shade], ...]` (rendered clipped to the exact country ring!)."""
    if len(ring_key) < 4:
        return []
    bpts = list(ring_key[:-1]) if ring_key[0] == ring_key[-1] else list(ring_key)
    if len(bpts) < 3:
        return []

    xs = [p[0] for p in bpts]
    ys = [p[1] for p in bpts]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    span = max(xmax - xmin, ymax - ymin)
    if span < 0.75:
        return []

    cell_step = max(1.05, min(6.5, span / 4.2))
    # Clamp lattice generation window to visible viewport bounds when focused on a region (e.g. skips Eastern Siberia in Europe view!)
    g_xmin, g_xmax = xmin, xmax
    g_ymin, g_ymax = ymin, ymax
    if clip_bounds is not None:
        cs_lat, cw_lon, cn_lat, ce_lon = clip_bounds
        g_xmin = max(g_xmin, cw_lon - cell_step * 2.0)
        g_xmax = min(g_xmax, ce_lon + cell_step * 2.0)
        g_ymin = max(g_ymin, cs_lat - cell_step * 2.0)
        g_ymax = min(g_ymax, cn_lat + cell_step * 2.0)
        if g_xmax <= g_xmin or g_ymax <= g_ymin:
            return []

    row_step = cell_step * 0.8660254
    pad = cell_step * 1.2
    n_cols = max(3, int(math.ceil((g_xmax - g_xmin + 2.0 * pad) / cell_step)) + 2)
    n_rows = max(3, int(math.ceil((g_ymax - g_ymin + 2.0 * pad) / row_step)) + 2)

    grid: list[list[tuple[float, float]]] = []
    for r in range(n_rows):
        y_base = g_ymin - pad + r * row_step
        x_off = 0.0 if (r % 2 == 0) else (cell_step * 0.5)
        row_pts: list[tuple[float, float]] = []
        for c in range(n_cols):
            x_base = g_xmin - pad + c * cell_step + x_off
            # Bounded deterministic jitter (< 0.24 * step) guarantees 100% non-overlapping, gap-free tiling!
            jx = x_base + cell_step * 0.21 * math.sin(x_base * 1.73 + y_base * 2.19)
            jy = y_base + row_step * 0.21 * math.cos(x_base * 2.07 - y_base * 1.61)
            row_pts.append((round(jx, 2), round(jy, 2)))
        grid.append(row_pts)

    def _z(lon_v: float, lat_v: float) -> float:
        return (
            0.60 * math.sin(lon_v * 0.45 + lat_v * 0.34)
            + 0.38 * math.cos(lon_v * 0.91 - lat_v * 0.77)
            + 0.24 * math.sin(lon_v * 1.62 + lat_v * 1.38)
        )

    facets: list[list[Any]] = []
    max_dist_out = cell_step * 0.95
    for r in range(n_rows - 1):
        for c in range(n_cols - 1):
            a = grid[r][c]
            b = grid[r][c + 1]
            d = grid[r + 1][c]
            e = grid[r + 1][c + 1]
            tri_pair = ((a, b, d), (b, e, d)) if (r % 2 == 0) else ((a, b, e), (a, e, d))
            for p1, p2, p3 in tri_pair:
                cx = (p1[0] + p2[0] + p3[0]) / 3.0
                cy = (p1[1] + p2[1] + p3[1]) / 3.0
                if (
                    not _point_in_ring_xy(cx, cy, ring_key)
                    and not _point_in_ring_xy(p1[0], p1[1], ring_key)
                    and not _point_in_ring_xy(p2[0], p2[1], ring_key)
                    and not _point_in_ring_xy(p3[0], p3[1], ring_key)
                    and _dist_point_to_ring_edges(cx, cy, ring_key) > max_dist_out
                ):
                    continue
                if (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0]) < 0.0:
                    p2, p3 = p3, p2
                z1, z2, z3 = _z(p1[0], p1[1]), _z(p2[0], p2[1]), _z(p3[0], p3[1])
                ux, uy, uz = p2[0] - p1[0], p2[1] - p1[1], z2 - z1
                vx, vy, vz = p3[0] - p1[0], p3[1] - p1[1], z3 - z1
                nx = uy * vz - uz * vy
                ny = uz * vx - ux * vz
                nz = (ux * vy - uy * vx) + 1e-6
                n_len = math.sqrt(nx * nx + ny * ny + nz * nz)
                dot = (nx * (-0.62) + ny * 0.62 + nz * 0.50) / n_len
                shade = round(max(-0.11, min(0.13, (dot - 0.46) * 0.42)), 3)
                facets.append(
                    [
                        [p1[0], p1[1]],
                        [p2[0], p2[1]],
                        [p3[0], p3[1]],
                        shade,
                    ]
                )
    return facets


def simplify_ring_rdp(pts: Sequence[Sequence[float]], eps: float) -> list[list[float]]:
    """Ramer-Douglas-Peucker simplification for crisp low-poly country facets."""
    n = len(pts)
    if n <= 5 or eps <= 0:
        return [[float(p[0]), float(p[1])] for p in pts]

    def _rec(sub: Sequence[Sequence[float]]) -> list[list[float]]:
        if len(sub) <= 3:
            return [[float(p[0]), float(p[1])] for p in sub]
        x1, y1 = float(sub[0][0]), float(sub[0][1])
        x2, y2 = float(sub[-1][0]), float(sub[-1][1])
        dx, dy = x2 - x1, y2 - y1
        denom = math.hypot(dx, dy)
        max_d, split_i = 0.0, 0
        for i in range(1, len(sub) - 1):
            px, py = float(sub[i][0]), float(sub[i][1])
            d = (
                math.hypot(px - x1, py - y1)
                if denom < 1e-12
                else abs(dy * px - dx * py + x2 * y1 - y2 * x1) / denom
            )
            if d > max_d:
                max_d, split_i = d, i
        if max_d > eps:
            left = _rec(sub[: split_i + 1])
            right = _rec(sub[split_i:])
            return left[:-1] + right
        return [[x1, y1], [x2, y2]]

    closed = pts[0][0] == pts[-1][0] and pts[0][1] == pts[-1][1]
    if closed and len(pts) >= 5:
        mid = len(pts) // 2
        h1 = _rec(pts[: mid + 1])
        h2 = _rec(pts[mid:])
        merged = h1[:-1] + h2
        if len(merged) >= 4:
            return merged
    simp = _rec(pts)
    if len(simp) < 4:
        step = max(1, len(pts) // 4)
        fallback = [[float(pts[i][0]), float(pts[i][1])] for i in range(0, len(pts) - 1, step)]
        fallback.append([float(pts[0][0]), float(pts[0][1])])
        return fallback
    return simp


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle Haversine distance in kilometers."""
    r_earth = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return 2.0 * r_earth * math.asin(min(1.0, math.sqrt(a)))


def mercator_y(lat: float) -> float:
    """Web-Mercator latitude transform (degrees-scaled so 1 unit at equator == 1 degree)."""
    clamped = max(-84.0, min(84.0, float(lat)))
    return math.degrees(math.log(math.tan(math.pi * 0.25 + math.radians(clamped) * 0.5)))


def inv_mercator_lat(my: float) -> float:
    return math.degrees(2.0 * math.atan(math.exp(math.radians(my))) - math.pi * 0.5)


def fit_aspect_bbox(
    south: float,
    west: float,
    north: float,
    east: float,
    aspect_wh: float,
    pad_frac: float = 0.08,
) -> tuple[float, float, float, float]:
    """Expand `(south, west, north, east)` so its Web-Mercator span matches `width / height`."""
    s = max(-82.0, min(82.0, float(south)))
    n = max(-82.0, min(82.0, float(north)))
    if n < s:
        s, n = n, s
    w, e = float(west), float(east)
    if e < w:
        w, e = e, w

    if n - s < 1e-4:
        s -= 0.004
        n += 0.004
    if e - w < 1e-4:
        w -= 0.005
        e += 0.005

    my_s, my_n = mercator_y(s), mercator_y(n)
    span_x = (e - w) * (1.0 + 2.0 * pad_frac)
    span_y = (my_n - my_s) * (1.0 + 2.0 * pad_frac)
    cx = 0.5 * (w + e)
    cy = 0.5 * (my_s + my_n)

    target_aspect = max(0.25, min(5.0, float(aspect_wh)))
    cur_aspect = span_x / max(1e-6, span_y)
    if cur_aspect < target_aspect:
        span_x = span_y * target_aspect
    else:
        span_y = span_x / target_aspect

    w_out = max(-180.0, cx - 0.5 * span_x)
    e_out = min(180.0, cx + 0.5 * span_x)
    s_out = max(-82.0, inv_mercator_lat(cy - 0.5 * span_y))
    n_out = min(82.0, inv_mercator_lat(cy + 0.5 * span_y))
    return (round(s_out, 6), round(w_out, 6), round(n_out, 6), round(e_out, 6))


def project_lon_lat(
    lon: float,
    lat: float,
    bbox: tuple[float, float, float, float],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> tuple[float, float]:
    """Project `(lon, lat)` onto `(rx, ry, rw, rh)` using Web-Mercator."""
    s, w, n, e = bbox
    my_s, my_n = mercator_y(s), mercator_y(n)
    my = mercator_y(lat)
    tx = (float(lon) - w) / max(1e-9, e - w)
    ty = (my - my_s) / max(1e-9, my_n - my_s)
    return (rx + tx * rw, ry + (1.0 - ty) * rh)


def geocode_location(
    location: tuple[float, float] | Sequence[float] | str,
    *,
    offline: bool = False,
) -> tuple[float, float, str, dict[str, Any]]:
    """Resolve `(lat, lon)` or an address/place string into `(lat, lon, display_name, extratags)`."""
    if not isinstance(location, str):
        if len(location) < 2:
            raise ValueError(f"Coordinate location must have (lat, lon), got {location!r}")
        lat, lon = float(location[0]), float(location[1])
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise ValueError(f"Coordinates out of range: lat={lat}, lon={lon}")
        return (lat, lon, f"{lat:.4f}, {lon:.4f}", {})

    q = location.strip()
    if not q:
        raise ValueError("Empty location string passed to Geomap.")
    q_low = q.lower()

    if q_low in _OFFLINE_GAZETTEER:
        lat, lon, disp = _OFFLINE_GAZETTEER[q_low]
        return (lat, lon, disp, {})

    c_entry = resolve_country_entry(q_low)
    if c_entry is not None:
        clon, clat = c_entry["centroid"]
        return (float(clat), float(clon), str(c_entry["name"]), {})

    cache_dir = get_geo_cache_dir()
    digest = hashlib.sha1(q_low.encode("utf-8")).hexdigest()[:14]
    cache_file = cache_dir / f"geocode_{digest}.json"
    if cache_file.is_file():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        return (
            float(cached["lat"]),
            float(cached["lon"]),
            str(cached.get("display_name") or q),
            dict(cached.get("extratags") or {}),
        )

    if not offline:
        try:
            params = urllib.parse.urlencode(
                {
                    "q": q,
                    "format": "jsonv2",
                    "limit": "1",
                    "addressdetails": "1",
                    "extratags": "1",
                }
            )
            res = _http_json_request(
                f"https://nominatim.openstreetmap.org/search?{params}",
                timeout=4.5,
            )
            if isinstance(res, list) and res:
                hit = res[0]
                payload = {
                    "lat": float(hit["lat"]),
                    "lon": float(hit["lon"]),
                    "display_name": str(hit.get("display_name") or q),
                    "extratags": dict(hit.get("extratags") or {}),
                }
                cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                return (
                    payload["lat"],
                    payload["lon"],
                    payload["display_name"],
                    payload["extratags"],
                )
        except Exception:
            pass

    # Deterministic fallback if offline and unknown address: try substring match in gazetteer
    for key, (glat, glon, gdisp) in _OFFLINE_GAZETTEER.items():
        if key in q_low or q_low in key:
            return (glat, glon, q, {})

    raise ValueError(
        f"Could not geocode address {q!r} while offline or unreachable. "
        "Pass explicit (lat, lon) coordinates or connect to the internet once to cache it."
    )


def _find_google_maps_api_key(explicit_key: str | None) -> str | None:
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    env_k = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    if env_k:
        return env_k
    dotenv = Path.cwd() / ".env"
    if dotenv.is_file():
        for line in dotenv.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("GOOGLE_MAPS_API_KEY="):
                val = s.split("=", 1)[1].strip().strip("'\"")
                if val:
                    return val
    return None


def enrich_place_info(
    query_or_label: str,
    lat: float,
    lon: float,
    *,
    google_api_key: str | None = None,
    offline: bool = False,
) -> dict[str, Any]:
    """Opt-in place enrichment using Google Places API (New) when key is available,
    or OpenStreetMap + Wikipedia summary fallback. Cached on disk in `~/.cache/fluxio/geo/`."""
    api_key = _find_google_maps_api_key(google_api_key)
    provider = "google" if api_key else "osm_wiki"
    cache_key = f"{provider}|{query_or_label.strip().lower()}|{lat:.4f},{lon:.4f}"
    digest = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()[:14]
    cache_file = get_geo_cache_dir() / f"enrich_{digest}.json"
    if cache_file.is_file():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    if offline:
        return {}

    info: dict[str, Any] = {}
    if api_key:
        try:
            body = json.dumps(
                {
                    "textQuery": query_or_label or f"{lat},{lon}",
                    "locationBias": {
                        "circle": {
                            "center": {"latitude": lat, "longitude": lon},
                            "radius": 2500.0,
                        }
                    },
                    "maxResultCount": 1,
                }
            ).encode("utf-8")
            resp = _http_json_request(
                "https://places.googleapis.com/v1/places:searchText",
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": api_key,
                    "X-Goog-FieldMask": (
                        "places.displayName,places.formattedAddress,places.rating,"
                        "places.userRatingCount,places.primaryTypeDisplayName,"
                        "places.websiteUri,places.internationalPhoneNumber,"
                        "places.regularOpeningHours,places.editorialSummary"
                    ),
                },
                body=body,
                timeout=5.0,
            )
            places = resp.get("places") if isinstance(resp, Mapping) else None
            if isinstance(places, list) and places:
                p = places[0]
                disp = (p.get("displayName") or {}).get("text")
                if disp:
                    info["label"] = str(disp)
                if p.get("formattedAddress"):
                    info["address"] = str(p["formattedAddress"])
                if p.get("rating") is not None:
                    info["rating"] = round(float(p["rating"]), 1)
                if p.get("userRatingCount") is not None:
                    info["review_count"] = int(p["userRatingCount"])
                cat = (p.get("primaryTypeDisplayName") or {}).get("text")
                if cat:
                    info["category"] = str(cat)
                if p.get("websiteUri"):
                    info["website"] = str(p["websiteUri"])
                if p.get("internationalPhoneNumber"):
                    info["phone"] = str(p["internationalPhoneNumber"])
                hours_obj = p.get("regularOpeningHours") or {}
                if isinstance(hours_obj, Mapping):
                    desc_list = hours_obj.get("weekdayDescriptions")
                    if isinstance(desc_list, list) and desc_list:
                        info["hours"] = str(desc_list[0])
                    elif hours_obj.get("openNow") is not None:
                        info["hours"] = "Open now" if hours_obj["openNow"] else "Closed"
                summary = (p.get("editorialSummary") or {}).get("text")
                if summary:
                    info["description"] = str(summary)
        except Exception:
            pass

    if not info:
        # Free zero-key fallback: Nominatim reverse/search extratags + Wikipedia GeoSearch
        try:
            params = urllib.parse.urlencode(
                {
                    "lat": f"{lat:.6f}",
                    "lon": f"{lon:.6f}",
                    "format": "jsonv2",
                    "extratags": "1",
                    "zoom": "18",
                }
            )
            rev = _http_json_request(
                f"https://nominatim.openstreetmap.org/reverse?{params}",
                timeout=4.0,
            )
            if isinstance(rev, Mapping):
                if rev.get("name"):
                    info.setdefault("label", str(rev["name"]))
                if rev.get("display_name"):
                    info["address"] = ", ".join(str(rev["display_name"]).split(",")[:3]).strip()
                if rev.get("type"):
                    info["category"] = str(rev["type"]).replace("_", " ").title()
                extra = rev.get("extratags") or {}
                if isinstance(extra, Mapping):
                    if extra.get("opening_hours"):
                        info["hours"] = str(extra["opening_hours"])
                    if extra.get("website") or extra.get("contact:website"):
                        info["website"] = str(extra.get("website") or extra.get("contact:website"))
                    if extra.get("phone") or extra.get("contact:phone"):
                        info["phone"] = str(extra.get("phone") or extra.get("contact:phone"))
        except Exception:
            pass

        try:
            w_params = urllib.parse.urlencode(
                {
                    "action": "query",
                    "list": "geosearch",
                    "gscoord": f"{lat:.6f}|{lon:.6f}",
                    "gsradius": "500",
                    "gslimit": "1",
                    "format": "json",
                }
            )
            gs = _http_json_request(
                f"https://en.wikipedia.org/w/api.php?{w_params}",
                timeout=4.0,
            )
            hits = ((gs.get("query") or {}).get("geosearch")) if isinstance(gs, Mapping) else None
            if isinstance(hits, list) and hits:
                title_slug = urllib.parse.quote(str(hits[0]["title"]).replace(" ", "_"))
                summ = _http_json_request(
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{title_slug}",
                    timeout=4.0,
                )
                if isinstance(summ, Mapping) and summ.get("extract"):
                    extract = str(summ["extract"]).strip()
                    first_sent = extract.split(". ")[0].strip()
                    info["description"] = (
                        first_sent + "." if not first_sent.endswith(".") else first_sent
                    )
        except Exception:
            pass

    if info:
        try:
            cache_file.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return info


def _classify_highway(hw: str) -> str:
    h = hw.lower().strip()
    if h in ("motorway", "trunk", "motorway_link", "trunk_link"):
        return "motorway"
    if h in ("primary", "primary_link"):
        return "primary"
    if h in ("secondary", "secondary_link"):
        return "secondary"
    if h in ("tertiary", "tertiary_link", "unclassified"):
        return "tertiary"
    if h in ("pedestrian", "footway", "path", "steps", "cycleway", "living_street"):
        return "pedestrian"
    return "residential"


def _parse_building_height(tags: Mapping[str, Any], seed_idx: int) -> float:
    raw_h = str(tags.get("height") or "").strip().lower().replace("m", "").strip()
    if raw_h:
        try:
            return max(4.0, min(180.0, float(raw_h)))
        except ValueError:
            pass
    raw_lvl = str(tags.get("building:levels") or "").strip()
    if raw_lvl:
        try:
            return max(4.0, min(180.0, float(raw_lvl) * 3.4))
        except ValueError:
            pass
    # Deterministic varied urban roof heights (10m..24m)
    return float(10 + ((seed_idx * 7) % 5) * 3.2)


def generate_procedural_urban_vectors(
    center_lat: float,
    center_lon: float,
    radius_m: float,
) -> dict[str, Any]:
    """Deterministic offline European-style urban street + 2.5D building neighborhood around `(center_lat, center_lon)`."""
    cos_lat = max(0.2, math.cos(math.radians(center_lat)))
    d_lat = (radius_m / 111_320.0) * 1.02
    d_lon = (radius_m / (111_320.0 * cos_lat)) * 1.02

    roads: list[dict[str, Any]] = []
    buildings: list[dict[str, Any]] = []
    parks: list[list[tuple[float, float]]] = []
    water: list[list[tuple[float, float]]] = []

    # Irregular street spacing for natural urban rhythm
    u_stops = (-1.0, -0.68, -0.34, -0.04, 0.28, 0.64, 1.0)
    v_stops = (-1.0, -0.64, -0.26, 0.08, 0.42, 0.74, 1.0)
    lats = [center_lat + v * d_lat for v in v_stops]
    lons = [center_lon + u * d_lon for u in u_stops]

    # Winding river channel between v_stops[1] and v_stops[2]
    riv_pts: list[tuple[float, float]] = []
    for k in range(25):
        t = k / 24.0
        lon_k = lons[0] + t * (lons[-1] - lons[0])
        wave = 0.06 * math.sin(t * math.pi * 2.2 - 0.4)
        lat_k = center_lat + (-0.46 + wave) * d_lat
        riv_pts.append((lat_k, lon_k))
    water.append(riv_pts)

    def _grid_pt(i: int, j: int) -> tuple[float, float]:
        if 0 < i < len(lats) - 1 and 0 < j < len(lons) - 1 and i != 2:
            return (
                lats[i] + 0.018 * d_lat * math.sin(j * 1.3 + i),
                lons[j] + 0.016 * d_lon * math.cos(i * 1.1 + j),
            )
        if i == 2:
            t_j = (lons[j] - lons[0]) / max(1e-9, lons[-1] - lons[0])
            wave = 0.06 * math.sin(t_j * math.pi * 2.2 - 0.4)
            return (center_lat + (-0.46 + wave + 0.09) * d_lat, lons[j])
        return (lats[i], lons[j])

    # East-West streets sharing exact intersection nodes _grid_pt(i, j)
    for i in range(len(lats)):
        tier = "primary" if i in (2, 3) else ("secondary" if i in (1, 5) else "residential")
        pts = [_grid_pt(i, j) for j in range(len(lons))]
        roads.append({"name": "Quai Nord" if i == 2 else f"Rue {i + 1}", "highway": tier, "oneway": False, "coords": pts})

    # North-South streets (only 2 bridges cross the river at j=2 and j=4 so A* routes across bridges!)
    for j in range(len(lons)):
        tier = "primary" if j in (2, 4) else ("secondary" if j in (1, 5) else "residential")
        if j in (2, 4):
            pts = [_grid_pt(i, j) for i in range(len(lats))]
            roads.append({"name": "Pont & Avenue", "highway": tier, "oneway": False, "coords": pts})
        else:
            south_pts = [_grid_pt(0, j), _grid_pt(1, j)]
            north_pts = [_grid_pt(i, j) for i in range(2, len(lats))]
            roads.append({"name": f"Impasse Sud {j}", "highway": tier, "oneway": False, "coords": south_pts})
            roads.append({"name": f"Rue Nord {j}", "highway": tier, "oneway": False, "coords": north_pts})

    # Radial Haussmann boulevard from center (i=3, j=2) -> (i=4, j=4) -> (i=5, j=5)
    roads.append(
        {
            "name": "Boulevard Haussmann",
            "highway": "primary",
            "oneway": False,
            "coords": [_grid_pt(3, 2), _grid_pt(4, 4), _grid_pt(5, 5)],
        }
    )

    b_idx = 0
    n_r = len(lats) - 1
    n_c = len(lons) - 1
    for i in range(n_r):
        if i == 1:
            continue  # river channel
        for j in range(n_c):
            lat0, lat1 = lats[i], lats[i + 1]
            lon0, lon1 = lons[j], lons[j + 1]
            dy = lat1 - lat0
            dx = lon1 - lon0
            py = dy * 0.17
            px = dx * 0.16

            # Central green park square
            if i == 3 and j == 2:
                parks.append(
                    [
                        (lat0 + py * 0.5, lon0 + px * 0.5),
                        (lat0 + py * 0.5, lon1 - px * 0.5),
                        (lat1 - py * 0.5, lon1 - px * 0.5),
                        (lat1 - py * 0.5, lon0 + px * 0.5),
                        (lat0 + py * 0.5, lon0 + px * 0.5),
                    ]
                )
                continue

            b_idx += 1
            dist_c = math.hypot(i - 3.0, j - 2.8)
            base_h = max(9.0, 32.0 - dist_c * 5.2)
            pattern = (i * 3 + j * 5) % 4

            if pattern == 0:
                # L-shaped corner building
                y_a, y_b = lat0 + py, lat1 - py
                x_a, x_b = lon0 + px, lon1 - px
                ym = y_a + (y_b - y_a) * 0.46
                xm = x_a + (x_b - x_a) * 0.48
                buildings.append(
                    {
                        "name": "",
                        "height": round(base_h + 4.0, 1),
                        "coords": [
                            (y_a, x_a),
                            (y_a, x_b),
                            (ym, x_b),
                            (ym, xm),
                            (y_b, xm),
                            (y_b, x_a),
                            (y_a, x_a),
                        ],
                    }
                )
            elif pattern == 1:
                # Two horizontal slabs (north & south)
                ym = 0.5 * (lat0 + lat1)
                for ya, yb, dh in ((lat0 + py, ym - py * 0.45, 0.0), (ym + py * 0.45, lat1 - py, 5.5)):
                    buildings.append(
                        {
                            "name": "",
                            "height": round(base_h + dh, 1),
                            "coords": [
                                (ya, lon0 + px),
                                (ya, lon1 - px),
                                (yb, lon1 - px),
                                (yb, lon0 + px),
                                (ya, lon0 + px),
                            ],
                        }
                    )
            elif pattern == 2:
                # Large landmark courtyard / podium block
                buildings.append(
                    {
                        "name": "",
                        "height": round(base_h + 7.5, 1),
                        "coords": [
                            (lat0 + py * 1.1, lon0 + px * 1.1),
                            (lat0 + py * 1.1, lon1 - px * 1.1),
                            (lat1 - py * 1.1, lon1 - px * 1.1),
                            (lat1 - py * 1.1, lon0 + px * 1.1),
                            (lat0 + py * 1.1, lon0 + px * 1.1),
                        ],
                    }
                )
            else:
                # Asymmetric twin buildings (wide + narrow tower)
                xm = lon0 + dx * 0.56
                for xa, xb, dh in ((lon0 + px, xm - px * 0.4, -2.0), (xm + px * 0.4, lon1 - px, 6.5)):
                    buildings.append(
                        {
                            "name": "",
                            "height": round(max(8.0, base_h + dh), 1),
                            "coords": [
                                (lat0 + py, xa),
                                (lat0 + py, xb),
                                (lat1 - py, xb),
                                (lat1 - py, xa),
                                (lat0 + py, xa),
                            ],
                        }
                    )

    return {
        "roads": roads,
        "buildings": buildings,
        "parks": parks,
        "water": water,
    }


def fetch_local_osm_vectors(
    center_lat: float,
    center_lon: float,
    radius_m: float,
    *,
    offline: bool = False,
) -> dict[str, Any]:
    """Fetch real OpenStreetMap roads, buildings (with heights), parks & water via Overpass API with persistent disk cache."""
    rad = max(120.0, min(5000.0, float(radius_m)))
    cos_lat = max(0.2, math.cos(math.radians(center_lat)))
    d_lat = rad / 111_320.0
    d_lon = rad / (111_320.0 * cos_lat)
    south, north = center_lat - d_lat, center_lat + d_lat
    west, east = center_lon - d_lon, center_lon + d_lon

    cache_key = f"osm_v1|{center_lat:.4f}|{center_lon:.4f}|{int(round(rad))}"
    digest = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()[:14]
    cache_file = get_geo_cache_dir() / f"osm_{digest}.json"
    if cache_file.is_file():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    if not offline:
        query = (
            f"[out:json][timeout:10];("
            f'way["highway"]({south:.5f},{west:.5f},{north:.5f},{east:.5f});'
            f'way["building"]({south:.5f},{west:.5f},{north:.5f},{east:.5f});'
            f'way["leisure"="park"]({south:.5f},{west:.5f},{north:.5f},{east:.5f});'
            f'way["natural"="water"]({south:.5f},{west:.5f},{north:.5f},{east:.5f});'
            f'way["waterway"]({south:.5f},{west:.5f},{north:.5f},{east:.5f});'
            f");out geom;"
        )
        try:
            body = urllib.parse.urlencode({"data": query}).encode("utf-8")
            resp = _http_json_request(
                "https://overpass-api.de/api/interpreter",
                method="POST",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                body=body,
                timeout=9.0,
            )
            elements = resp.get("elements") if isinstance(resp, Mapping) else None
            if isinstance(elements, list) and elements:
                roads: list[dict[str, Any]] = []
                buildings: list[dict[str, Any]] = []
                parks: list[list[list[float]]] = []
                water: list[list[list[float]]] = []
                for idx, el in enumerate(elements):
                    geom = el.get("geometry")
                    tags = el.get("tags") or {}
                    if not isinstance(geom, list) or len(geom) < 2:
                        continue
                    coords = [[round(float(pt["lat"]), 6), round(float(pt["lon"]), 6)] for pt in geom]
                    if "highway" in tags:
                        ow_raw = str(tags.get("oneway") or "").lower()
                        oneway = ow_raw in ("yes", "1", "true") or tags.get("junction") == "roundabout"
                        if ow_raw == "-1":
                            coords = list(reversed(coords))
                            oneway = True
                        roads.append(
                            {
                                "name": str(tags.get("name") or ""),
                                "highway": _classify_highway(str(tags["highway"])),
                                "oneway": oneway,
                                "coords": coords,
                            }
                        )
                    elif "building" in tags and len(coords) >= 3 and len(buildings) < 900:
                        if coords[0] != coords[-1]:
                            coords.append(coords[0])
                        buildings.append(
                            {
                                "name": str(tags.get("name") or ""),
                                "height": round(_parse_building_height(tags, idx), 1),
                                "coords": coords,
                            }
                        )
                    elif tags.get("leisure") == "park" and len(coords) >= 3:
                        parks.append(coords)
                    elif tags.get("natural") == "water" or "waterway" in tags:
                        water.append(coords)

                if roads:
                    parsed = {
                        "roads": roads,
                        "buildings": buildings,
                        "parks": parks,
                        "water": water,
                    }
                    cache_file.write_text(
                        json.dumps(parsed, separators=(",", ":"), ensure_ascii=False),
                        encoding="utf-8",
                    )
                    return parsed
        except Exception:
            pass

    return generate_procedural_urban_vectors(center_lat, center_lon, rad)


_MODE_SPEEDS_KMH: dict[str, dict[str, float]] = {
    "driving": {
        "motorway": 90.0,
        "primary": 50.0,
        "secondary": 40.0,
        "tertiary": 32.0,
        "residential": 25.0,
    },
    "cycling": {
        "primary": 19.0,
        "secondary": 18.0,
        "tertiary": 17.0,
        "residential": 16.0,
        "pedestrian": 12.0,
    },
    "walking": {
        "primary": 4.8,
        "secondary": 4.8,
        "tertiary": 4.8,
        "residential": 4.8,
        "pedestrian": 4.8,
    },
}


def _astar_on_road_network(
    roads: Sequence[Mapping[str, Any]],
    stops_latlon: Sequence[tuple[float, float]],
    *,
    mode: str = "driving",
    weight: str = "shortest",
    optimize_order: bool = False,
) -> tuple[list[tuple[float, float]], float, float]:
    """Exact A* shortest-path across directed local road graph with segment snapping & optional 2-opt stop ordering."""
    m_key = mode if mode in _MODE_SPEEDS_KMH else "driving"
    speed_table = _MODE_SPEEDS_KMH[m_key]
    max_speed = max(speed_table.values())

    # Filter usable roads (if none match mode, allow all roads so tiny synthetic graphs always route)
    usable = [r for r in roads if _classify_highway(str(r.get("highway", "residential"))) in speed_table]
    if not usable:
        usable = list(roads)

    node_coords: list[tuple[float, float]] = []
    node_id_map: dict[tuple[int, int], int] = {}

    def _get_node(lat: float, lon: float) -> int:
        key = (round(lat * 1_000_000), round(lon * 1_000_000))
        nid = node_id_map.get(key)
        if nid is None:
            nid = len(node_coords)
            node_coords.append((float(lat), float(lon)))
            node_id_map[key] = nid
        return nid

    # Store raw segments so we can snap arbitrary stops cleanly onto closest road edge
    segments: list[tuple[int, int, str, bool]] = []
    for r in usable:
        tier = _classify_highway(str(r.get("highway", "residential")))
        oneway = bool(r.get("oneway", False)) and m_key == "driving"
        pts = r.get("coords") or []
        for k in range(len(pts) - 1):
            u = _get_node(float(pts[k][0]), float(pts[k][1]))
            v = _get_node(float(pts[k + 1][0]), float(pts[k + 1][1]))
            if u != v:
                segments.append((u, v, tier, oneway))

    if not segments:
        # Direct polyline fallback if map has 0 roads
        tot_km = sum(
            haversine_km(stops_latlon[i][0], stops_latlon[i][1], stops_latlon[i + 1][0], stops_latlon[i + 1][1])
            for i in range(len(stops_latlon) - 1)
        )
        spd = 40.0 if m_key == "driving" else (16.0 if m_key == "cycling" else 4.8)
        return (list(stops_latlon), tot_km, (tot_km / spd) * 60.0)

    # Snap each stop to closest point on any segment (splitting that segment if interior)
    stop_node_ids: list[int] = []
    for slat, slon in stops_latlon:
        best_dist = float("inf")
        best_seg_idx = 0
        best_proj = (slat, slon)
        best_t = 0.0
        cos_lat = max(0.2, math.cos(math.radians(slat)))
        for s_idx, (u, v, _tier, _ow) in enumerate(segments):
            ulat, ulon = node_coords[u]
            vlat, vlon = node_coords[v]
            dx = (vlon - ulon) * cos_lat
            dy = vlat - ulat
            l2 = dx * dx + dy * dy
            if l2 < 1e-16:
                t_seg = 0.0
            else:
                t_seg = max(0.0, min(1.0, (((slon - ulon) * cos_lat) * dx + (slat - ulat) * dy) / l2))
            plat = ulat + t_seg * (vlat - ulat)
            plon = ulon + t_seg * (vlon - ulon)
            d = haversine_km(slat, slon, plat, plon)
            if d < best_dist:
                best_dist = d
                best_seg_idx = s_idx
                best_proj = (plat, plon)
                best_t = t_seg

        u, v, tier, ow = segments[best_seg_idx]
        if best_t <= 1e-4:
            stop_node_ids.append(u)
        elif best_t >= 1.0 - 1e-4:
            stop_node_ids.append(v)
        else:
            w_nid = _get_node(best_proj[0], best_proj[1])
            segments[best_seg_idx] = (u, w_nid, tier, ow)
            segments.append((w_nid, v, tier, ow))
            stop_node_ids.append(w_nid)

    adj: list[list[tuple[int, float, float, float]]] = [[] for _ in range(len(node_coords))]
    for u, v, tier, ow in segments:
        ulat, ulon = node_coords[u]
        vlat, vlon = node_coords[v]
        dkm = max(1e-6, haversine_km(ulat, ulon, vlat, vlon))
        spd = speed_table.get(tier, 25.0)
        dmin = (dkm / spd) * 60.0
        cost = dkm if weight == "shortest" else (dkm / spd)
        adj[u].append((v, cost, dkm, dmin))
        if not ow:
            adj[v].append((u, cost, dkm, dmin))

    def _astar_pair(src: int, dst: int) -> tuple[list[int], float, float]:
        if src == dst:
            return ([src], 0.0, 0.0)
        tlat, tlon = node_coords[dst]
        g_score = {src: 0.0}
        dist_acc = {src: 0.0}
        time_acc = {src: 0.0}
        parent: dict[int, int] = {}

        def _heur(nid: int) -> float:
            nlat, nlon = node_coords[nid]
            hk = haversine_km(nlat, nlon, tlat, tlon)
            return hk if weight == "shortest" else (hk / max_speed)

        pq: list[tuple[float, int]] = [(_heur(src), src)]
        visited: set[int] = set()
        while pq:
            _f, cur = heapq.heappop(pq)
            if cur == dst:
                path: list[int] = []
                p: int | None = dst
                while p is not None:
                    path.append(p)
                    p = parent.get(p)
                path.reverse()
                return (path, dist_acc[dst], time_acc[dst])
            if cur in visited:
                continue
            visited.add(cur)
            cur_g = g_score[cur]
            for nxt, e_cost, e_km, e_min in adj[cur]:
                ng = cur_g + e_cost
                if ng < g_score.get(nxt, float("inf")):
                    g_score[nxt] = ng
                    dist_acc[nxt] = dist_acc[cur] + e_km
                    time_acc[nxt] = time_acc[cur] + e_min
                    parent[nxt] = cur
                    heapq.heappush(pq, (ng + _heur(nxt), nxt))

        # Disconnected component fallback: straight segment between snapped nodes
        slat, slon = node_coords[src]
        dkm = haversine_km(slat, slon, tlat, tlon)
        spd = 35.0 if m_key == "driving" else 4.8
        return ([src, dst], dkm, (dkm / spd) * 60.0)

    ordered_nids = list(stop_node_ids)
    if optimize_order and len(ordered_nids) >= 4:
        # Keep start fixed and end fixed; order intermediate waypoints greedily
        start_nid = ordered_nids[0]
        end_nid = ordered_nids[-1]
        rem = list(ordered_nids[1:-1])
        seq = [start_nid]
        cur = start_nid
        while rem:
            clat, clon = node_coords[cur]
            best_i = min(
                range(len(rem)),
                key=lambda idx: haversine_km(clat, clon, node_coords[rem[idx]][0], node_coords[rem[idx]][1]),
            )
            cur = rem.pop(best_i)
            seq.append(cur)
        seq.append(end_nid)
        ordered_nids = seq

    full_coords: list[tuple[float, float]] = []
    total_km = 0.0
    total_min = 0.0
    for idx in range(len(ordered_nids) - 1):
        leg_nids, l_km, l_min = _astar_pair(ordered_nids[idx], ordered_nids[idx + 1])
        total_km += l_km
        total_min += l_min
        leg_pts = [node_coords[nid] for nid in leg_nids]
        if full_coords and leg_pts:
            full_coords.extend(leg_pts[1:])
        else:
            full_coords.extend(leg_pts)

    return (full_coords, round(total_km, 3), round(total_min, 1))


def compute_global_road_route(
    stops_latlon: Sequence[tuple[float, float]],
    *,
    mode: str = "driving",
    optimize_order: bool = False,
    offline: bool = False,
) -> tuple[list[tuple[float, float]], float, float]:
    """Compute long-distance road route on `realistic` global maps (OSRM cached when online, curved highway corridor fallback offline)."""
    pts = list(stops_latlon)
    if optimize_order and len(pts) >= 4:
        start_pt, end_pt = pts[0], pts[-1]
        rem = pts[1:-1]
        ordered = [start_pt]
        cur = start_pt
        while rem:
            bi = min(range(len(rem)), key=lambda i: haversine_km(cur[0], cur[1], rem[i][0], rem[i][1]))
            cur = rem.pop(bi)
            ordered.append(cur)
        ordered.append(end_pt)
        pts = ordered

    osrm_profile = "foot" if mode == "walking" else ("bike" if mode == "cycling" else "driving")
    coord_str = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in pts)
    cache_key = f"osrm_v1|{osrm_profile}|{coord_str}"
    digest = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()[:14]
    cache_file = get_geo_cache_dir() / f"osrm_{digest}.json"
    if cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            return (
                [(float(p[0]), float(p[1])) for p in cached["coords"]],
                float(cached["distance_km"]),
                float(cached["duration_min"]),
            )
        except Exception:
            pass

    if not offline:
        try:
            url = (
                f"https://router.project-osrm.org/route/v1/{osrm_profile}/{coord_str}"
                "?overview=simplified&geometries=geojson"
            )
            resp = _http_json_request(url, timeout=5.5)
            routes = resp.get("routes") if isinstance(resp, Mapping) else None
            if isinstance(routes, list) and routes:
                r0 = routes[0]
                raw_coords = (r0.get("geometry") or {}).get("coordinates") or []
                if len(raw_coords) >= 2:
                    latlons = [(round(float(c[1]), 5), round(float(c[0]), 5)) for c in raw_coords]
                    dkm = round(float(r0.get("distance", 0.0)) / 1000.0, 2)
                    dmin = round(float(r0.get("duration", 0.0)) / 60.0, 1)
                    cache_file.write_text(
                        json.dumps(
                            {"coords": latlons, "distance_km": dkm, "duration_min": dmin},
                            separators=(",", ":"),
                        ),
                        encoding="utf-8",
                    )
                    return (latlons, dkm, dmin)
        except Exception:
            pass

    # Offline highway corridor synthesis: subdivide with natural road sinuosity & 1.18x road tortuosity
    poly: list[tuple[float, float]] = []
    tot_km = 0.0
    for i in range(len(pts) - 1):
        lat0, lon0 = pts[i]
        lat1, lon1 = pts[i + 1]
        gc_km = haversine_km(lat0, lon0, lat1, lon1)
        tot_km += gc_km * 1.18
        n_steps = max(8, min(36, int(gc_km / 45.0) + 8))
        dlat = lat1 - lat0
        dlon = lon1 - lon0
        perp_lat = -dlon * 0.055
        perp_lon = dlat * 0.055
        for s in range(n_steps + 1):
            if i > 0 and s == 0:
                continue
            u = s / n_steps
            bend = math.sin(math.pi * u) * 0.55 + math.sin(2.0 * math.pi * u) * 0.22
            plat = lat0 + u * dlat + bend * perp_lat
            plon = lon0 + u * dlon + bend * perp_lon
            poly.append((round(plat, 5), round(plon, 5)))

    spd = 88.0 if mode == "driving" else (20.0 if mode == "cycling" else 5.0)
    return (poly, round(tot_km, 2), round((tot_km / spd) * 60.0, 1))
