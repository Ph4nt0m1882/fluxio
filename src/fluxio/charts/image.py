"""Level-3 Image & 2D/3D Array Viewer (`Visual` -> `Field2D` -> `Image`) supporting:
- Light inputs: file paths (`str | Path`), raw `bytes`, `PIL.Image.Image`, and `data:image/...` URIs.
- Hard inputs: 2D scalar matrices `(H, W)` (mapped via `cmap`, `vmin`, `vmax`, `colorbar`, + optional 3D heightfield)
  and 3D color arrays `(H, W, 3|4)` or channel-first `(3|4, H, W)` tensors (`uint8` `[0..255]` or `float` `[0..1]`).
- Circular optical Loupe magnifier (`rendered_diameter = size * zoom`) in 3 modes:
  `'fixed'` (in-place or tangent callout `inset`), `'dynamic'` (4 live bottom-bar inputs), and `'follow'` (cursor hover).
- Interactive A/B wipe split comparator (`compare=...`)."""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator, Mapping, Sequence
import html
import io
import math
from pathlib import Path
from typing import Any
import uuid

from PIL import Image as PILImage, ImageDraw

from ..theme import MONOSPACE_STACK, resolve_cell_style
from ._common import DynamicSourceBuffer
from ._field2d_render import (
    Field2DPillowFrame,
    Field2DSvgFrame,
    ansi_fg,
    ansi_rgb_bg,
    ansi_rgb_fg,
    project_sphere_point,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
    unproject_sphere_point,
)
from .base import register_chart_renderers
from .families import (
    Field2D,
    compute_axis_ticks,
    format_tick_number,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
    shade_rgb_hex,
)
from .plot import _truncate_text_pillow

VALID_INTERPOLATIONS = ("nearest", "bilinear")
VALID_IMAGE_ASPECTS = ("equal", "auto")
VALID_LOUPE_MODES = ("fixed", "dynamic", "follow")
VALID_LOUPE_INSETS = ("top-right", "top-left", "bottom-right", "bottom-left")


def _normalize_interpolation(val: str) -> str:
    v = str(val or "nearest").strip().lower()
    if v in ("nearest", "pixelated", "crisp"):
        return "nearest"
    if v in ("bilinear", "smooth", "linear", "bicubic"):
        return "bilinear"
    raise ValueError(f"Invalid image interpolation '{val}'. Expected 'nearest' or 'bilinear'.")


def _normalize_aspect(val: str) -> str:
    v = str(val or "equal").strip().lower()
    if v in ("equal", "contain", "preserve"):
        return "equal"
    if v in ("auto", "stretch", "fill"):
        return "auto"
    raise ValueError(f"Invalid image aspect '{val}'. Expected 'equal' or 'auto'.")


def _pil_to_png_data_url(im: PILImage.Image) -> str:
    buf = io.BytesIO()
    im.save(buf, format="PNG", compress_level=6)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _png_data_url_to_pil(data_url: str) -> PILImage.Image:
    if "," in data_url:
        _, b64 = data_url.split(",", 1)
    else:
        b64 = data_url
    raw = base64.b64decode(b64)
    with PILImage.open(io.BytesIO(raw)) as im:
        return im.convert("RGBA")


def _unwrap_tensor_or_array(raw: Any) -> Any:
    if hasattr(raw, "detach") and callable(raw.detach):
        raw = raw.detach()
    if hasattr(raw, "cpu") and callable(raw.cpu):
        raw = raw.cpu()
    if hasattr(raw, "numpy") and callable(raw.numpy):
        try:
            raw = raw.numpy()
        except Exception:
            pass
    return raw


def _decode_image_payload(
    src: Any,
    *,
    cmap: str = "viridis",
    vmin: float | None = None,
    vmax: float | None = None,
) -> dict[str, Any]:
    """Decode any Light (path/bytes/PIL/data-URI) or Hard (2D/3D array/tensor/lists) image source."""
    if src is None:
        empty = PILImage.new("RGBA", (16, 16), (15, 23, 42, 255))
        return {
            "pil": empty,
            "data_url": _pil_to_png_data_url(empty),
            "width": 16,
            "height": 16,
            "source_kind": "rgba",
            "vmin": 0.0,
            "vmax": 1.0,
            "scalar_grid": None,
        }

    # 1. Light mode: PIL Image, data URI, file path, or raw bytes
    if isinstance(src, PILImage.Image):
        rgba_im = src.convert("RGBA")
        return {
            "pil": rgba_im,
            "data_url": _pil_to_png_data_url(rgba_im),
            "width": rgba_im.width,
            "height": rgba_im.height,
            "source_kind": "rgba",
            "vmin": 0.0,
            "vmax": 255.0,
            "scalar_grid": None,
        }

    if isinstance(src, str):
        s_clean = src.strip()
        if s_clean.startswith("data:image/"):
            rgba_im = _png_data_url_to_pil(s_clean)
            return {
                "pil": rgba_im,
                "data_url": s_clean if s_clean.startswith("data:image/png;base64,") else _pil_to_png_data_url(rgba_im),
                "width": rgba_im.width,
                "height": rgba_im.height,
                "source_kind": "rgba",
                "vmin": 0.0,
                "vmax": 255.0,
                "scalar_grid": None,
            }
        p = Path(s_clean).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"Image file not found: '{src}'")
        with PILImage.open(p) as opened:
            rgba_im = opened.convert("RGBA")
        return {
            "pil": rgba_im,
            "data_url": _pil_to_png_data_url(rgba_im),
            "width": rgba_im.width,
            "height": rgba_im.height,
            "source_kind": "rgba",
            "vmin": 0.0,
            "vmax": 255.0,
            "scalar_grid": None,
        }

    if isinstance(src, Path):
        p = src.expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"Image file not found: '{src}'")
        with PILImage.open(p) as opened:
            rgba_im = opened.convert("RGBA")
        return {
            "pil": rgba_im,
            "data_url": _pil_to_png_data_url(rgba_im),
            "width": rgba_im.width,
            "height": rgba_im.height,
            "source_kind": "rgba",
            "vmin": 0.0,
            "vmax": 255.0,
            "scalar_grid": None,
        }

    if isinstance(src, (bytes, bytearray, memoryview)):
        with PILImage.open(io.BytesIO(bytes(src))) as opened:
            rgba_im = opened.convert("RGBA")
        return {
            "pil": rgba_im,
            "data_url": _pil_to_png_data_url(rgba_im),
            "width": rgba_im.width,
            "height": rgba_im.height,
            "source_kind": "rgba",
            "vmin": 0.0,
            "vmax": 255.0,
            "scalar_grid": None,
        }

    # 2. Hard mode: NumPy / PyTorch / JAX / nested 2D or 3D sequences
    arr = _unwrap_tensor_or_array(src)
    shape: tuple[int, ...] | None = None
    dtype_str = ""
    if hasattr(arr, "shape"):
        try:
            shape = tuple(int(d) for d in arr.shape)
        except Exception:
            shape = None
    if hasattr(arr, "dtype"):
        dtype_str = str(arr.dtype).lower()

    nested = arr.tolist() if hasattr(arr, "tolist") and callable(arr.tolist) else arr
    if not isinstance(nested, Sequence) or isinstance(nested, (str, bytes)) or len(nested) == 0:
        raise ValueError("Unsupported image source: expected file path, bytes, PIL.Image, or 2D/3D array.")

    # Infer shape from nested lists if not provided
    if shape is None:
        d0 = len(nested)
        r0 = nested[0]
        if not isinstance(r0, Sequence) or isinstance(r0, (str, bytes)) or len(r0) == 0:
            raise ValueError("Image array must be at least 2D (H, W).")
        d1 = len(r0)
        c0 = r0[0]
        if isinstance(c0, Sequence) and not isinstance(c0, (str, bytes)):
            shape = (d0, d1, len(c0))
        else:
            shape = (d0, d1)

    # Channel-first `(C, H, W)` -> `(H, W, C)` auto-transpose (PyTorch / torchvision convention)
    if len(shape) == 3 and shape[0] in (1, 3, 4) and shape[2] not in (1, 3, 4) and shape[1] > 4:
        ch_cnt, h_cnt, w_cnt = shape
        transposed = [
            [[nested[c][y][x] for c in range(ch_cnt)] for x in range(w_cnt)]
            for y in range(h_cnt)
        ]
        nested = transposed
        shape = (h_cnt, w_cnt, ch_cnt)

    # Squeeze single-channel `(H, W, 1)` -> `(H, W)`
    if len(shape) == 3 and shape[2] == 1:
        h_cnt, w_cnt, _ = shape
        nested = [[nested[y][x][0] for x in range(w_cnt)] for y in range(h_cnt)]
        shape = (h_cnt, w_cnt)

    if len(shape) == 2:
        h_cnt, w_cnt = shape
        if h_cnt < 1 or w_cnt < 1:
            raise ValueError("2D image matrix must have non-zero dimensions.")
        grid: list[list[float]] = []
        lo_val = float("inf")
        hi_val = float("-inf")
        for y in range(h_cnt):
            row_src = nested[y]
            row_f: list[float] = []
            for x in range(w_cnt):
                val = float(row_src[x])
                if math.isfinite(val):
                    if val < lo_val:
                        lo_val = val
                    if val > hi_val:
                        hi_val = val
                row_f.append(round(val, 6) if math.isfinite(val) else 0.0)
            grid.append(row_f)

        if not math.isfinite(lo_val):
            lo_val, hi_val = 0.0, 1.0
        eff_vmin = float(vmin) if vmin is not None else lo_val
        eff_vmax = float(vmax) if vmax is not None else hi_val
        if eff_vmax <= eff_vmin:
            eff_vmax = eff_vmin + 1.0
        span = eff_vmax - eff_vmin

        raw_rgba = bytearray(w_cnt * h_cnt * 4)
        idx = 0
        for y in range(h_cnt):
            row_f = grid[y]
            for x in range(w_cnt):
                t_norm = (row_f[x] - eff_vmin) / span
                r8, g8, b8 = sample_field_colormap_rgb(t_norm, cmap)
                raw_rgba[idx] = r8
                raw_rgba[idx + 1] = g8
                raw_rgba[idx + 2] = b8
                raw_rgba[idx + 3] = 255
                idx += 4

        rgba_im = PILImage.frombytes("RGBA", (w_cnt, h_cnt), bytes(raw_rgba))
        # Keep exact scalar_grid when compact (<= 90k cells); downsample otherwise so spec stays snappy
        kept_grid: list[list[float]] | None = grid if (w_cnt * h_cnt <= 90_000) else None
        return {
            "pil": rgba_im,
            "data_url": _pil_to_png_data_url(rgba_im),
            "width": w_cnt,
            "height": h_cnt,
            "source_kind": "scalar",
            "vmin": eff_vmin,
            "vmax": eff_vmax,
            "scalar_grid": kept_grid,
        }

    if len(shape) == 3 and shape[2] in (3, 4):
        h_cnt, w_cnt, ch_cnt = shape
        # Detect float [0..1] vs [0..255]
        is_float_unit = False
        if "int" not in dtype_str:
            max_seen = 0.0
            min_seen = 0.0
            has_float = "float" in dtype_str
            for y in range(min(h_cnt, 32)):
                row_s = nested[y]
                for x in range(min(w_cnt, 32)):
                    px = row_s[x]
                    for c in range(ch_cnt):
                        v = px[c]
                        if isinstance(v, float):
                            has_float = True
                        fv = float(v)
                        if fv > max_seen:
                            max_seen = fv
                        if fv < min_seen:
                            min_seen = fv
            if has_float and max_seen <= 1.0 + 1e-5 and min_seen >= -1e-5:
                is_float_unit = True

        scale_f = 255.0 if is_float_unit else 1.0
        raw_rgba = bytearray(w_cnt * h_cnt * 4)
        idx = 0
        for y in range(h_cnt):
            row_s = nested[y]
            for x in range(w_cnt):
                px = row_s[x]
                raw_rgba[idx] = max(0, min(255, int(round(float(px[0]) * scale_f))))
                raw_rgba[idx + 1] = max(0, min(255, int(round(float(px[1]) * scale_f))))
                raw_rgba[idx + 2] = max(0, min(255, int(round(float(px[2]) * scale_f))))
                raw_rgba[idx + 3] = (
                    max(0, min(255, int(round(float(px[3]) * scale_f))))
                    if ch_cnt == 4
                    else 255
                )
                idx += 4

        rgba_im = PILImage.frombytes("RGBA", (w_cnt, h_cnt), bytes(raw_rgba))
        return {
            "pil": rgba_im,
            "data_url": _pil_to_png_data_url(rgba_im),
            "width": w_cnt,
            "height": h_cnt,
            "source_kind": "rgba",
            "vmin": 0.0,
            "vmax": 255.0,
            "scalar_grid": None,
        }

    raise ValueError(
        f"Unsupported image array shape {shape}. Expected (H, W), (H, W, 3|4), or (3|4, H, W)."
    )


def _normalize_loupe_inset(inset: Any) -> str | list[float] | None:
    if inset is None or inset is False:
        return None
    if isinstance(inset, str):
        v = inset.strip().lower()
        if v in ("none", "in-place", "inplace", "center"):
            return None
        if v in VALID_LOUPE_INSETS:
            return v
        raise ValueError(
            f"Invalid loupe inset '{inset}'. Expected one of {VALID_LOUPE_INSETS} or an (x, y) tuple."
        )
    if isinstance(inset, Sequence) and len(inset) == 2:
        return [float(inset[0]), float(inset[1])]
    raise ValueError("Invalid loupe inset: expected corner name, (x, y) tuple, or None.")


def _compile_loupe_dict(
    raw: dict[str, Any],
    img_w: int,
    img_h: int,
) -> dict[str, Any]:
    mode = str(raw.get("mode", "fixed")).strip().lower()
    if mode not in VALID_LOUPE_MODES:
        raise ValueError(f"Invalid loupe mode '{mode}'. Expected 'fixed', 'dynamic', or 'follow'.")
    min_dim = max(2.0, float(min(img_w, img_h)))
    def_size = max(6.0, round(min_dim * 0.16, 1))
    raw_size = raw.get("size")
    if raw_size is None:
        size = def_size
    else:
        s_val = float(raw_size)
        if 0.0 < s_val <= 1.0 and min_dim >= 8.0:
            s_val = s_val * min_dim
        size = max(2.0, min(min_dim, round(s_val, 2)))

    zoom = max(1.0, float(raw.get("zoom", 4.0)))
    rx = raw.get("x")
    ry = raw.get("y")
    if (
        rx is not None
        and ry is not None
        and img_w >= 8
        and img_h >= 8
        and 0.0 <= float(rx) <= 1.0
        and 0.0 <= float(ry) <= 1.0
        and (isinstance(rx, float) or isinstance(ry, float))
        and not (float(rx) == 0.0 and float(ry) == 0.0)
    ):
        x = round(float(rx) * img_w, 2)
        y = round(float(ry) * img_h, 2)
    else:
        x = float(rx) if rx is not None else round(img_w * 0.5, 1)
        y = float(ry) if ry is not None else round(img_h * 0.5, 1)

    # Always clamp inside [0, img_w] x [0, img_h] so the loupe never points into empty void
    x = max(0.0, min(float(img_w), x))
    y = max(0.0, min(float(img_h), y))

    inset = _normalize_loupe_inset(raw.get("inset")) if mode == "fixed" else None
    if isinstance(inset, list) and len(inset) == 2:
        if img_w >= 8 and img_h >= 8 and 0.0 < inset[0] <= 1.0 and 0.0 < inset[1] <= 1.0:
            inset = [round(inset[0] * img_w, 2), round(inset[1] * img_h, 2)]
        inset = [max(0.0, min(float(img_w), inset[0])), max(0.0, min(float(img_h), inset[1]))]

    return {
        "uid": str(raw.get("uid") or f"lp_{uuid.uuid4().hex[:6]}"),
        "mode": mode,
        "x": x,
        "y": y,
        "size": size,
        "zoom": zoom,
        "lens_size": round(size * zoom, 4),
        "inset": inset,
        "color": raw.get("color"),
        "pixel_grid": bool(raw["pixel_grid"]) if raw.get("pixel_grid") is not None else True,
    }


class Image(Field2D):
    """Level-3 Image & 2D/3D Array visualization (`fx.Image` / `fx.image` / `fig.image`)."""

    kind = "image"

    def __init__(
        self,
        source: Any = None,
        *,
        cmap: str = "viridis",
        colorbar: bool | None = None,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        interpolation: str = "nearest",
        aspect: str = "equal",
        axes: bool | None = None,
        loupe: Any = None,
        compare: Any = None,
        compare_pos: float = 0.5,
        compare_labels: Sequence[str] | None = None,
        caption: str = "",
        credit: str = "",
        allow_3d: bool = False,
        view: str = "2d",
        geometry: str = "planar",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        card_title: str = "",
        label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        color: str | None = None,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
        **figure_kwargs: Any,
    ) -> None:
        self._explicit_colorbar = colorbar
        self._explicit_axes = axes
        self.interpolation = _normalize_interpolation(interpolation)
        self.aspect = _normalize_aspect(aspect)
        self._loupe_specs: list[dict[str, Any]] = []

        self._dyn_buf = DynamicSourceBuffer()
        self._static_source: Any = None
        self._bind_source(source)

        self._compare_source = compare
        self.compare_pos = max(0.02, min(0.98, float(compare_pos)))
        if compare_labels is not None and len(compare_labels) >= 2:
            self.compare_labels: list[str] = [str(compare_labels[0]), str(compare_labels[1])]
        else:
            self.compare_labels = ["Before", "After"]

        self.caption = str(caption or credit or "").strip()
        if self.caption and "size" not in figure_kwargs:
            figure_kwargs["size"] = (900, 538)

        eff_title = card_title or label
        super().__init__(
            cmap=cmap,
            colorbar=bool(colorbar) if colorbar is not None else False,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
            geometry=geometry,
            elev=22.0 if (str(geometry).strip().lower() == "spherical" and elev == 38.0) else elev,
            azim=-20.0 if (str(geometry).strip().lower() == "spherical" and azim == -52.0) else azim,
            zscale=zscale,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            label=eff_title,
            color=color,
            description=description,
            row_span=row_span,
            col_span=col_span,
            **figure_kwargs,
        )

        if loupe is not None:
            self._apply_init_loupe(loupe)

    def _bind_source(self, src: Any) -> None:
        self._dyn_buf = DynamicSourceBuffer()
        if callable(src) and not isinstance(src, PILImage.Image):
            self._dyn_buf.bind_callable(src)
            self._static_source = None
        elif isinstance(src, Iterator):
            self._dyn_buf.bind_iterator(src)
            self._static_source = None
        else:
            self._static_source = src

    @property
    def is_dynamic(self) -> bool:
        return self._dyn_buf.is_active

    def _apply_init_loupe(self, spec: Any) -> None:
        if isinstance(spec, str):
            self.loupe(spec)
        elif isinstance(spec, Mapping):
            d = dict(spec)
            mode = str(d.pop("mode", "fixed"))
            self.loupe(mode, **d)
        elif isinstance(spec, Sequence) and len(spec) in (3, 4):
            if len(spec) == 3:
                self.loupe("fixed", x=float(spec[0]), y=float(spec[1]), size=float(spec[2]))
            else:
                self.loupe(
                    "fixed",
                    x=float(spec[0]),
                    y=float(spec[1]),
                    size=float(spec[2]),
                    zoom=float(spec[3]),
                )
        elif spec is True:
            self.loupe("follow")
        else:
            raise ValueError(
                "Invalid `loupe` argument: pass 'follow' | 'dynamic' | (x, y, size, zoom) | dict."
            )

    def loupe(
        self,
        mode: str = "fixed",
        *,
        x: float | None = None,
        y: float | None = None,
        size: float | None = None,
        zoom: float | None = None,
        multiplier: float | None = None,
        inset: str | Sequence[float] | None = None,
        color: str | None = None,
        pixel_grid: bool | None = None,
    ) -> Image:
        """Attach a circular optical magnifier (`rendered_diameter = size * zoom`).

        Modes:
        - `'fixed'`: hardcoded `(x, y, size, zoom)` rendered in `<canvas>`, `.png`, and `.svg`
          (pass `inset='top-right' | 'bottom-right' | ...` for scientific tangent callout lines).
        - `'dynamic'`: adds a sleek bottom bar with 4 editable inputs (`X`, `Y`, `Size`, `×Zoom`).
        - `'follow'`: circular lens smoothly tracks the cursor on hover.
        """
        m_norm = str(mode or "fixed").strip().lower()
        if m_norm not in VALID_LOUPE_MODES:
            raise ValueError(f"Invalid loupe mode '{mode}'. Expected 'fixed', 'dynamic', or 'follow'.")
        eff_zoom = float(multiplier if multiplier is not None else (zoom if zoom is not None else 4.0))
        entry = {
            "uid": f"lp_{len(self._loupe_specs)}_{uuid.uuid4().hex[:5]}",
            "mode": m_norm,
            "x": float(x) if x is not None else None,
            "y": float(y) if y is not None else None,
            "size": float(size) if size is not None else None,
            "zoom": max(1.0, eff_zoom),
            "inset": inset,
            "color": color,
            "pixel_grid": pixel_grid,
        }
        if m_norm in ("dynamic", "follow"):
            # Keep at most one active interactive loupe (while preserving any fixed callouts)
            self._loupe_specs = [lp for lp in self._loupe_specs if lp["mode"] == "fixed"]
        self._loupe_specs.append(entry)
        return self

    def compare(
        self,
        other: Any,
        *,
        pos: float = 0.5,
        labels: Sequence[str] | None = None,
    ) -> Image:
        """Attach a second image/matrix for interactive A/B vertical split-wipe comparison."""
        self._compare_source = other
        self.compare_pos = max(0.02, min(0.98, float(pos)))
        if labels is not None and len(labels) >= 2:
            self.compare_labels = [str(labels[0]), str(labels[1])]
        return self

    def image(
        self,
        source: Any,
        **kwargs: Any,
    ) -> Image:
        """Update image source or superpose options in-place on an existing grid slot."""
        self._bind_source(source)
        if "cmap" in kwargs and kwargs["cmap"] is not None:
            self.cmap = str(kwargs["cmap"]).strip().lower()
        if "colorbar" in kwargs:
            self._explicit_colorbar = kwargs["colorbar"]
        if "axes" in kwargs:
            self._explicit_axes = kwargs["axes"]
        if "interpolation" in kwargs and kwargs["interpolation"] is not None:
            self.interpolation = _normalize_interpolation(kwargs["interpolation"])
        if "aspect" in kwargs and kwargs["aspect"] is not None:
            self.aspect = _normalize_aspect(kwargs["aspect"])
        if "compare" in kwargs:
            self._compare_source = kwargs["compare"]
        if "caption" in kwargs or "credit" in kwargs:
            self.caption = str(kwargs.get("caption") or kwargs.get("credit") or "").strip()
        if "loupe" in kwargs and kwargs["loupe"] is not None:
            self._apply_init_loupe(kwargs["loupe"])
        return self

    def _evaluate_raw_at(self, t: float, step_index: int | None) -> Any:
        if self._dyn_buf.is_active:
            return self._dyn_buf.evaluate(t, step_index)
        return self._static_source

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        raw = self._evaluate_raw_at(t, step_index)
        dec = _decode_image_payload(raw, cmap=self.cmap, vmin=self.vmin, vmax=self.vmax)
        return {
            "id": self.id,
            "data_url": dec["data_url"],
            "img_width": dec["width"],
            "img_height": dec["height"],
            "vmin": dec["vmin"],
            "vmax": dec["vmax"],
            "scalar_grid": dec["scalar_grid"],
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
        raw_now = self._evaluate_raw_at(t, step_index)
        dec = _decode_image_payload(raw_now, cmap=self.cmap, vmin=self.vmin, vmax=self.vmax)
        is_scalar = dec["source_kind"] == "scalar"

        eff_axes = (
            bool(self._explicit_axes)
            if self._explicit_axes is not None
            else is_scalar
        )
        eff_colorbar = (
            bool(self._explicit_colorbar)
            if self._explicit_colorbar is not None
            else is_scalar
        )

        compare_url: str | None = None
        if self._compare_source is not None:
            comp_dec = _decode_image_payload(
                self._compare_source,
                cmap=self.cmap,
                vmin=dec["vmin"] if is_scalar else self.vmin,
                vmax=dec["vmax"] if is_scalar else self.vmax,
            )
            compare_url = comp_dec["data_url"]

        w_px = int(dec["width"])
        h_px = int(dec["height"])
        compiled_loupes = [_compile_loupe_dict(lp, w_px, h_px) for lp in self._loupe_specs]

        frames: list[dict[str, Any]] | None = None
        if self.is_dynamic and bake_duration is not None and bake_duration > 0:
            n_frames = max(2, min(180, int(round(bake_duration * max(1, fps)))))
            frames = []
            for fi in range(n_frames):
                ft = (fi / max(1, fps))
                f_raw = self._evaluate_raw_at(ft, fi)
                f_dec = _decode_image_payload(f_raw, cmap=self.cmap, vmin=self.vmin, vmax=self.vmax)
                frames.append(
                    {
                        "data_url": f_dec["data_url"],
                        "img_width": f_dec["width"],
                        "img_height": f_dec["height"],
                        "vmin": f_dec["vmin"],
                        "vmax": f_dec["vmax"],
                        "scalar_grid": f_dec["scalar_grid"],
                    }
                )

        res = resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        base = self.to_field2d_base_dict(theme_dict=theme_dict, resolved_style=res)
        base["colorbar"] = eff_colorbar
        base["vmin"] = dec["vmin"]
        base["vmax"] = dec["vmax"]
        base.update(
            {
                "source_kind": dec["source_kind"],
                "data_url": dec["data_url"],
                "img_width": w_px,
                "img_height": h_px,
                "interpolation": self.interpolation,
                "aspect": self.aspect,
                "axes": eff_axes,
                "scalar_grid": dec["scalar_grid"],
                "loupes": compiled_loupes,
                "compare_data_url": compare_url,
                "compare_pos": self.compare_pos,
                "compare_labels": list(self.compare_labels),
                "caption": self.caption,
                "frames": frames,
            }
        )
        return base


def image(
    source: Any = None,
    *,
    cmap: str = "viridis",
    colorbar: bool | None = None,
    colorbar_label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    interpolation: str = "nearest",
    aspect: str = "equal",
    axes: bool | None = None,
    loupe: Any = None,
    compare: Any = None,
    compare_pos: float = 0.5,
    compare_labels: Sequence[str] | None = None,
    caption: str = "",
    credit: str = "",
    allow_3d: bool = False,
    view: str = "2d",
    geometry: str = "planar",
    elev: float = 38.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    card_title: str = "",
    label: str = "",
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "",
    xlim: Sequence[float | None] | None = None,
    ylim: Sequence[float | None] | None = None,
    xmin: float | None = None,
    xmax: float | None = None,
    xstep: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    ystep: float | None = None,
    grid: bool = False,
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> Image:
    """Create a standalone `Image` visualization (Light file/PIL or Hard 2D/3D array + Loupe magnifier)."""
    return Image(
        source,
        cmap=cmap,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        vmin=vmin,
        vmax=vmax,
        interpolation=interpolation,
        aspect=aspect,
        axes=axes,
        loupe=loupe,
        compare=compare,
        compare_pos=compare_pos,
        compare_labels=compare_labels,
        caption=caption,
        credit=credit,
        allow_3d=allow_3d,
        view=view,
        geometry=geometry,
        elev=elev,
        azim=azim,
        zscale=zscale,
        card_title=card_title,
        label=label,
        xlabel=xlabel,
        ylabel=ylabel,
        zlabel=zlabel,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
        grid=grid,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Shared Geometry Helpers for Pillow & SVG Static Renderers
# ---------------------------------------------------------------------------


def _compute_fitted_image_rect(
    box_x: float,
    box_y: float,
    box_w: float,
    box_h: float,
    img_w: int,
    img_h: int,
    aspect: str,
) -> tuple[float, float, float, float]:
    if aspect == "auto" or img_w <= 0 or img_h <= 0:
        return (box_x, box_y, box_w, box_h)
    scale = min(box_w / img_w, box_h / img_h)
    dw = img_w * scale
    dh = img_h * scale
    return (box_x + (box_w - dw) * 0.5, box_y + (box_h - dh) * 0.5, dw, dh)


def _resolve_loupe_screen_geometry(
    lp: Mapping[str, Any],
    ix: float,
    iy: float,
    iw: float,
    ih: float,
    img_w: int,
    img_h: int,
) -> tuple[float, float, float, float, float, float]:
    """Return `(src_cx, src_cy, r_src, lens_cx, lens_cy, r_lens)` in screen/canvas coordinates."""
    px_sx = iw / max(1, img_w)
    px_sy = ih / max(1, img_h)
    px_s = min(px_sx, px_sy)

    lx = max(0.0, min(float(img_w), float(lp.get("x", img_w * 0.5))))
    ly = max(0.0, min(float(img_h), float(lp.get("y", img_h * 0.5))))
    size_img = max(2.0, min(float(min(img_w, img_h)), float(lp.get("size", 16.0))))
    zoom = max(1.0, float(lp.get("zoom", 4.0)))

    src_cx = ix + lx * px_sx
    src_cy = iy + ly * px_sy
    r_src = max(3.0, (size_img * 0.5) * px_s)
    r_lens = max(10.0, r_src * zoom)
    # Cap lens radius to 35% of min image dim while preserving exact `zoom` magnification
    max_r = min(iw, ih) * 0.35
    if r_lens > max_r > 8.0:
        r_lens = max_r
        r_src = max(3.0, r_lens / zoom)

    inset = lp.get("inset")
    margin = max(8.0, r_lens * 0.14)
    if inset == "top-right":
        lens_cx = ix + iw - r_lens - margin
        lens_cy = iy + r_lens + margin
    elif inset == "top-left":
        lens_cx = ix + r_lens + margin
        lens_cy = iy + r_lens + margin
    elif inset == "bottom-right":
        lens_cx = ix + iw - r_lens - margin
        lens_cy = iy + ih - r_lens - margin
    elif inset == "bottom-left":
        lens_cx = ix + r_lens + margin
        lens_cy = iy + ih - r_lens - margin
    elif isinstance(inset, Sequence) and not isinstance(inset, (str, bytes)) and len(inset) == 2:
        lens_cx = ix + float(inset[0]) * px_sx
        lens_cy = iy + float(inset[1]) * px_sy
    else:
        lens_cx = src_cx
        lens_cy = src_cy

    return (src_cx, src_cy, r_src, lens_cx, lens_cy, r_lens)


def _external_circle_tangents(
    x0: float,
    y0: float,
    r0: float,
    x1: float,
    y1: float,
    r1: float,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    dx = x1 - x0
    dy = y1 - y0
    d = math.hypot(dx, dy)
    if d <= abs(r1 - r0) + 1.5:
        return []
    theta = math.atan2(dy, dx)
    cos_a = max(-1.0, min(1.0, (r0 - r1) / d))
    alpha = math.acos(cos_a)
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for sign in (1.0, -1.0):
        beta = theta + sign * alpha
        cb, sb = math.cos(beta), math.sin(beta)
        p0 = (x0 + r0 * cb, y0 + r0 * sb)
        p1 = (x1 + r1 * cb, y1 + r1 * sb)
        lines.append((p0, p1))
    return lines


def _render_image_pillow(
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
    src_im = _png_data_url_to_pil(str(cell.get("data_url", "")))
    comp_url = cell.get("compare_data_url")
    comp_im = _png_data_url_to_pil(str(comp_url)) if comp_url else None
    img_w = int(cell.get("img_width") or src_im.width)
    img_h = int(cell.get("img_height") or src_im.height)
    interp = str(cell.get("interpolation", "nearest"))
    resample = PILImage.Resampling.NEAREST if interp == "nearest" else PILImage.Resampling.BILINEAR
    aspect = str(cell.get("aspect", "equal"))
    show_axes = bool(cell.get("axes", False))
    show_cbar = bool(cell.get("colorbar", False))
    is_3d = bool(cell.get("allow_3d", False)) and str(cell.get("view", "2d")).lower() == "3d"
    loupes = [lp for lp in (cell.get("loupes") or []) if lp.get("mode") in ("fixed", "dynamic")]
    has_dyn_bar = any(lp.get("mode") == "dynamic" for lp in loupes)

    vmin = float(cell.get("vmin") or 0.0)
    vmax = float(cell.get("vmax") or 1.0)
    if vmax <= vmin:
        vmax = vmin + 1.0

    # Spherical globe texture mapping via ray-sphere inverse projection
    if str(cell.get("geometry", "planar")).lower() == "spherical":
        src_pil = src_im
        sw, sh = src_pil.size
        src_px = src_pil.load()

        def draw_spherical_img(frame: Field2DPillowFrame, cx: float, cy: float, rad: float) -> None:
            if frame.plot_layer is None or src_px is None:
                return
            dst_px = frame.plot_layer.load()
            if dst_px is None:
                return
            pw_i, ph_i = frame.plot_layer.size
            x0 = max(0, int(math.floor(cx - rad)))
            x1 = min(pw_i - 1, int(math.ceil(cx + rad)))
            y0 = max(0, int(math.floor(cy - rad)))
            y1 = min(ph_i - 1, int(math.ceil(cy + rad)))
            for py_i in range(y0, y1 + 1):
                for px_i in range(x0, x1 + 1):
                    hit = unproject_sphere_point(px_i + 0.5, py_i + 0.5, cx, cy, rad, frame.elev, frame.azim)
                    if hit is None:
                        continue
                    u_n, v_n, shade = hit
                    sx_i = min(sw - 1, max(0, int(round(u_n * (sw - 1)))))
                    sy_i = min(sh - 1, max(0, int(round((1.0 - v_n) * (sh - 1)))))
                    r8, g8, b8, a8 = src_px[sx_i, sy_i]
                    dst_px[px_i, py_i] = (
                        min(255, int(round(r8 * shade))),
                        min(255, int(round(g8 * shade))),
                        min(255, int(round(b8 * shade))),
                        a8,
                    )

        render_field2d_pillow_scaffold(
            tdraw,
            cell,
            cs,
            cw,
            ch,
            rw,
            rh,
            fscale,
            s,
            helpers,
            vmin=vmin,
            vmax=vmax,
            x_domain=(0.0, float(img_w)),
            y_domain=(0.0, float(img_h)),
            draw_2d=lambda _f: None,
            draw_3d=lambda _f: None,
            draw_spherical=draw_spherical_img,
        )
        return

    # If 3D relief mode is active on a scalar matrix, delegate to Field2D 3D scaffold
    if is_3d and cell.get("scalar_grid"):
        grid_vals = cell["scalar_grid"]
        ny = len(grid_vals)
        nx = len(grid_vals[0]) if ny > 0 else 1
        v_span = vmax - vmin

        def draw_3d(frame: Field2DPillowFrame) -> None:
            phi = math.radians(frame.azim + 90.0)
            sin_p, cos_p = math.sin(phi), math.cos(phi)
            step_x = max(1, nx // 40)
            step_y = max(1, ny // 40)
            xs_idx = list(range(0, nx, step_x))
            ys_idx = list(range(0, ny, step_y))
            if sin_p >= 0:
                xs_idx.reverse()
            if cos_p < 0:
                ys_idx.reverse()
            rim_col = frame.rgba("#090d16", 0.38)
            for iy in ys_idx:
                iy1 = min(ny, iy + step_y)
                # Image row 0 is top (+0.5 in Field2D v), row ny is bottom (-0.5)
                v0 = 0.5 - (iy1 / ny)
                v1 = 0.5 - (iy / ny)
                for ix in xs_idx:
                    ix1 = min(nx, ix + step_x)
                    u0 = (ix / nx) - 0.5
                    u1 = (ix1 / nx) - 0.5
                    val = float(grid_vals[iy][ix])
                    hn = max(0.0, min(1.0, (val - vmin) / v_span))
                    rgb_top = sample_field_colormap_rgb((val - vmin) / v_span, frame.cmap_name)
                    col_top = frame.rgba(shade_rgb_hex(rgb_top, 1.0), 0.96)
                    col_side = frame.rgba(shade_rgb_hex(rgb_top, 0.66), 0.96)
                    if hn > 1e-4:
                        uf = u0 if sin_p >= 0 else u1
                        tdraw.polygon(
                            [frame.proj(uf, v0, 0.0), frame.proj(uf, v1, 0.0), frame.proj(uf, v1, hn), frame.proj(uf, v0, hn)],
                            fill=col_side,
                            outline=rim_col,
                        )
                    tdraw.polygon(
                        [frame.proj(u0, v0, hn), frame.proj(u1, v0, hn), frame.proj(u1, v1, hn), frame.proj(u0, v1, hn)],
                        fill=col_top,
                        outline=rim_col,
                    )

        render_field2d_pillow_scaffold(
            tdraw,
            cell,
            cs,
            cw,
            ch,
            rw,
            rh,
            fscale,
            s,
            helpers,
            vmin=vmin,
            vmax=vmax,
            x_domain=(0.0, float(img_w)),
            y_domain=(0.0, float(img_h)),
            draw_2d=lambda _f: None,
            draw_3d=draw_3d,
            draw_3d_xy_grid=True,
        )
        return

    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fs = fscale * card_ui

    label = str(cell.get("label", "")).strip()
    caption = str(cell.get("caption", "")).strip()
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    accent_hex = str(cell.get("color") or cs["accent"])
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fs * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(10.0 * fs * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(11.0 * fs * s)), bold=True, mono=is_mono)
    f_badge = load_font(int(round(9.8 * fs * s)), bold=True, mono=True)

    pad_x = 18.0 * s
    top_pad = (34.0 if label else 12.0) * fs * s
    dyn_bar_h = (32.0 * fs * s) if has_dyn_bar else 0.0
    bot_pad = ((36.0 if xlabel else 24.0) if show_axes else 14.0) * fs * s + dyn_bar_h

    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 12.0 * fs * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x_ticks = compute_axis_ticks(0.0, float(img_w), 5, step=cell.get("xstep")) if show_axes else []
    y_ticks = compute_axis_ticks(0.0, float(img_h), 5, step=cell.get("ystep")) if show_axes else []
    z_ticks = compute_axis_ticks(vmin, vmax, 5) if show_cbar else []

    max_yt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in y_ticks), default=0.0)
    max_zt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in z_ticks), default=16.0 * s)

    left_pad = (max_yt_w + (30.0 if ylabel else 16.0) * fs * s) if show_axes else 14.0 * s
    cbar_reserve = (22.0 * fs * s + max_zt_w + 18.0 * s) if show_cbar else 14.0 * s

    box_x = left_pad
    box_y = top_pad
    box_w = max(32.0 * s, cw - left_pad - cbar_reserve)
    box_h = max(32.0 * s, ch - top_pad - bot_pad)

    ix, iy, iw, ih = _compute_fitted_image_rect(box_x, box_y, box_w, box_h, img_w, img_h, aspect)
    # If a source/caption line is present, shift `iy` into any natural vertical letterbox slack without shrinking `ih`!
    if caption and not show_axes and not has_dyn_bar:
        cap_need = 18.0 * fs * s
        overflow_bot = (iy + ih + cap_need) - ch
        if overflow_bot > 0:
            slack_top = max(0.0, iy - top_pad)
            shift_up = min(overflow_bot, slack_top + 2.0 * s)
            iy -= shift_up
    iw_i = max(2, int(round(iw)))
    ih_i = max(2, int(round(ih)))
    ix_i = int(round(ix))
    iy_i = int(round(iy))

    scaled_main = src_im.resize((iw_i, ih_i), resample=resample)
    if comp_im is not None:
        split_t = max(0.02, min(0.98, float(cell.get("compare_pos", 0.5))))
        split_px = max(1, min(iw_i - 1, int(round(iw_i * split_t))))
        scaled_comp = comp_im.resize((iw_i, ih_i), resample=resample)
        combined = scaled_comp.copy()
        combined.paste(scaled_main.crop((0, 0, split_px, ih_i)), (0, 0))
        scaled_main = combined
    else:
        split_t = None

    tdraw._image.alpha_composite(scaled_main, dest=(ix_i, iy_i))  # type: ignore[attr-defined]
    tdraw.rectangle([ix, iy, ix + iw, iy + ih], outline=rgba(ink_hex, 0.36), width=max(1, int(round(1.1 * s))))

    # A/B compare split line + vector chevron handle + corner pills
    if split_t is not None:
        sx_line = ix + iw * split_t
        tdraw.line([(sx_line, iy), (sx_line, iy + ih)], fill=rgba("#ffffff", 0.92), width=max(2, int(round(2.0 * s))))
        hr = 11.5 * fs * s
        hy = iy + ih * 0.5
        tdraw.ellipse(
            [sx_line - hr, hy - hr, sx_line + hr, hy + hr],
            fill=rgba("#0f172a", 0.92),
            outline=rgba("#ffffff", 0.94),
            width=max(1, int(round(1.6 * s))),
        )
        # Vector '<' and '>' chevrons (zero font glyph dependency)
        cw_c = 3.4 * fs * s
        ch_c = 3.8 * fs * s
        chev_w = max(1, int(round(1.6 * s)))
        tdraw.line([(sx_line - 1.8 * s, hy - ch_c), (sx_line - 1.8 * s - cw_c, hy), (sx_line - 1.8 * s, hy + ch_c)], fill=rgba("#f8fafc", 0.96), width=chev_w)
        tdraw.line([(sx_line + 1.8 * s, hy - ch_c), (sx_line + 1.8 * s + cw_c, hy), (sx_line + 1.8 * s, hy + ch_c)], fill=rgba("#f8fafc", 0.96), width=chev_w)

        c_labels = cell.get("compare_labels") or ["Before", "After"]
        for side_idx, side_lbl in enumerate(c_labels[:2]):
            lbl_s = str(side_lbl).strip()
            if not lbl_s:
                continue
            tw_l = tdraw.textlength(lbl_s, font=f_badge)
            bw_l = tw_l + 12.0 * s
            bh_l = 16.5 * fs * s
            bx_l = (ix + 8.0 * s) if side_idx == 0 else (ix + iw - bw_l - 8.0 * s)
            by_l = iy + 8.0 * s
            tdraw.rounded_rectangle(
                [bx_l, by_l, bx_l + bw_l, by_l + bh_l],
                radius=5.0 * s,
                fill=rgba("#0f172a", 0.80),
                outline=rgba("#ffffff", 0.22),
                width=max(1, int(round(s))),
            )
            tdraw.text((bx_l + bw_l * 0.5, by_l + bh_l * 0.5), lbl_s, fill=rgba("#f8fafc", 0.95), font=f_badge, anchor="mm")

    # Axes ticks (Y top-to-bottom: 0 at top, img_h at bottom)
    if show_axes:
        for xt in x_ticks:
            if 0.0 <= xt <= img_w + 1e-6:
                px = ix + (xt / max(1.0, float(img_w))) * iw
                tdraw.text((px, iy + ih + 5.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
        for yt in y_ticks:
            if 0.0 <= yt <= img_h + 1e-6:
                py = iy + (yt / max(1.0, float(img_h))) * ih
                tdraw.text((ix - 6.0 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
        if xlabel:
            tdraw.text((ix + iw * 0.5, iy + ih + 21.0 * fs * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")

    # Colorbar
    if show_cbar:
        cb_x = box_x + box_w + 10.0 * s
        cb_w = max(8.0 * s, 11.0 * fs * s)
        cb_h = max(24, int(round(ih)))
        cb_im = PILImage.new("RGBA", (max(2, int(round(cb_w))), cb_h))
        cb_px = cb_im.load()
        assert cb_px is not None
        for row_y in range(cb_h):
            t_cb = 1.0 - (row_y / max(1, cb_h - 1))
            r8, g8, b8 = sample_field_colormap_rgb(t_cb, cmap_name)
            for col_x in range(cb_im.width):
                cb_px[col_x, row_y] = (r8, g8, b8, 255)
        tdraw._image.alpha_composite(cb_im, dest=(int(round(cb_x)), int(round(iy))))  # type: ignore[attr-defined]
        tdraw.rectangle([cb_x, iy, cb_x + cb_im.width, iy + cb_h], outline=rgba(ink_hex, 0.35), width=max(1, int(round(s))))
        for zt in z_ticks:
            if vmin - 1e-6 <= zt <= vmax + 1e-6:
                zn = (zt - vmin) / (vmax - vmin)
                zy = iy + cb_h * (1.0 - zn)
                tdraw.text((cb_x + cb_im.width + 5.0 * s, zy), format_tick_number(zt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="lm")

    # Circular Loupes (Fixed & Dynamic)
    for lp in loupes:
        src_cx, src_cy, r_src, lens_cx, lens_cy, r_lens = _resolve_loupe_screen_geometry(
            lp, ix, iy, iw, ih, img_w, img_h
        )
        lp_hex = str(lp.get("color") or accent_hex)
        zoom = max(1.0, float(lp.get("zoom", 4.0)))
        size_img = max(2.0, float(lp.get("size", 16.0)))
        lx_img = float(lp.get("x", img_w * 0.5))
        ly_img = float(lp.get("y", img_h * 0.5))

        # Draw offset source ring + tangent callout lines if lens is offset from source
        if math.hypot(lens_cx - src_cx, lens_cy - src_cy) > 2.5:
            for p0, p1 in _external_circle_tangents(src_cx, src_cy, r_src, lens_cx, lens_cy, r_lens):
                tdraw.line([p0, p1], fill=rgba(lp_hex, 0.78), width=max(1, int(round(1.4 * s))))
            tdraw.ellipse(
                [src_cx - r_src, src_cy - r_src, src_cx + r_src, src_cy + r_src],
                outline=rgba(lp_hex, 0.96),
                width=max(2, int(round(1.8 * s))),
            )

        # Render magnified circular crop onto an RGBA patch with circular mask (clamped in-bounds -> 0 black void!)
        diam_i = max(8, int(round(r_lens * 2.0)))
        px_s = min(iw / max(1, img_w), ih / max(1, img_h))
        size_eff = min(float(min(img_w, img_h)), max(2.0, (2.0 * r_src) / max(1e-6, px_s)))
        half_w = size_eff * 0.5
        samp_cx = max(half_w, min(float(img_w) - half_w, lx_img)) if img_w > size_eff else img_w * 0.5
        samp_cy = max(half_w, min(float(img_h) - half_w, ly_img)) if img_h > size_eff else img_h * 0.5
        patch = PILImage.new("RGBA", (diam_i, diam_i), (11, 17, 32, 255))
        x0_src = samp_cx - half_w
        y0_src = samp_cy - half_w
        src_crop = src_im.transform(
            (diam_i, diam_i),
            PILImage.Transform.EXTENT,
            (x0_src, y0_src, x0_src + size_eff, y0_src + size_eff),
            resample=resample,
        )
        patch.alpha_composite(src_crop)

        # Optional crisp pixel grid alpha-composited onto patch (preserves full 255 pixel alpha!)
        px_step = diam_i / max(1.0, size_eff)
        if interp == "nearest" and lp.get("pixel_grid", True) and px_step >= 6.0 * s:
            grid_layer = PILImage.new("RGBA", (diam_i, diam_i), (0, 0, 0, 0))
            gdraw = ImageDraw.Draw(grid_layer)
            frac_x = x0_src - math.floor(x0_src)
            frac_y = y0_src - math.floor(y0_src)
            gx = (1.0 - frac_x) * px_step if frac_x > 1e-6 else 0.0
            while gx < diam_i:
                gdraw.line([(gx, 0), (gx, diam_i)], fill=(255, 255, 255, 42), width=max(1, int(round(0.9 * s))))
                gx += px_step
            gy = (1.0 - frac_y) * px_step if frac_y > 1e-6 else 0.0
            while gy < diam_i:
                gdraw.line([(0, gy), (diam_i, gy)], fill=(255, 255, 255, 42), width=max(1, int(round(0.9 * s))))
                gy += px_step
            patch.alpha_composite(grid_layer)

        mask = PILImage.new("L", (diam_i, diam_i), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, diam_i - 1, diam_i - 1], fill=255)

        # Subtle dark halo shadow behind lens
        sh_pad = int(round(3.0 * s))
        tdraw.ellipse(
            [lens_cx - r_lens - sh_pad, lens_cy - r_lens - sh_pad + 2 * s, lens_cx + r_lens + sh_pad, lens_cy + r_lens + sh_pad + 2 * s],
            fill=rgba("#020617", 0.46),
        )
        dest_x = int(round(lens_cx - diam_i * 0.5))
        dest_y = int(round(lens_cy - diam_i * 0.5))
        tdraw._image.paste(patch, (dest_x, dest_y), mask)  # type: ignore[attr-defined]

        # Crisp dual glass rim + zoom badge pill
        tdraw.ellipse(
            [lens_cx - r_lens, lens_cy - r_lens, lens_cx + r_lens, lens_cy + r_lens],
            outline=rgba("#ffffff", 0.85),
            width=max(2, int(round(2.4 * s))),
        )
        tdraw.ellipse(
            [lens_cx - r_lens - 1.2 * s, lens_cy - r_lens - 1.2 * s, lens_cx + r_lens + 1.2 * s, lens_cy + r_lens + 1.2 * s],
            outline=rgba(lp_hex, 0.95),
            width=max(1, int(round(1.6 * s))),
        )
        z_txt = f"×{zoom:g}"
        tw = tdraw.textlength(z_txt, font=f_badge)
        pw_b = tw + 10.0 * s
        ph_b = 15.0 * fs * s
        bx_c = lens_cx
        by_c = lens_cy + r_lens - ph_b * 0.35
        tdraw.rounded_rectangle(
            [bx_c - pw_b * 0.5, by_c - ph_b * 0.5, bx_c + pw_b * 0.5, by_c + ph_b * 0.5],
            radius=ph_b * 0.48,
            fill=rgba("#0f172a", 0.90),
            outline=rgba(lp_hex, 0.9),
            width=max(1, int(round(1.1 * s))),
        )
        tdraw.text((bx_c, by_c), z_txt, fill=rgba("#f8fafc", 0.98), font=f_badge, anchor="mm")

    # Static representation of the 4-input Dynamic Loupe bar at bottom of card
    if has_dyn_bar:
        dyn_lp = next(lp for lp in loupes if lp.get("mode") == "dynamic")
        fields_ui = [
            ("X", f"{dyn_lp['x']:g}"),
            ("Y", f"{dyn_lp['y']:g}"),
            ("Size", f"{dyn_lp['size']:g}"),
            ("×Zoom", f"{dyn_lp['zoom']:g}"),
        ]
        bar_h = 26.0 * fs * s
        bar_y = ch - bar_h - 6.0 * s
        inp_w = 34.0 * fs * s
        inp_h = 17.5 * fs * s
        gap_f = 9.0 * fs * s
        seg_widths: list[tuple[str, str, float]] = []
        for k_lbl, v_str in fields_ui:
            lw = tdraw.textlength(k_lbl, font=f_tick)
            seg_widths.append((k_lbl, v_str, lw + 4.0 * s + inp_w))
        total_inner_w = sum(sw[2] for sw in seg_widths) + gap_f * (len(seg_widths) - 1)
        bar_w = min(cw - 16.0 * s, total_inner_w + 18.0 * s)
        bar_x = (cw - bar_w) * 0.5
        tdraw.rounded_rectangle(
            [bar_x, bar_y, bar_x + bar_w, bar_y + bar_h],
            radius=8.0 * s,
            fill=rgba("#0f172a", 0.92),
            outline=rgba(accent_hex, 0.52),
            width=max(1, int(round(s))),
        )
        cur_x = bar_x + (bar_w - total_inner_w) * 0.5
        cy_bar = bar_y + bar_h * 0.5
        for k_lbl, v_str, seg_w in seg_widths:
            tdraw.text((cur_x, cy_bar), k_lbl, fill=rgba("#94a3b8", 0.95), font=f_tick, anchor="lm")
            lw = tdraw.textlength(k_lbl, font=f_tick)
            ix0 = cur_x + lw + 4.0 * s
            tdraw.rounded_rectangle(
                [ix0, cy_bar - inp_h * 0.5, ix0 + inp_w, cy_bar + inp_h * 0.5],
                radius=4.5 * s,
                fill=rgba("#020617", 0.85),
                outline=rgba("#94a3b8", 0.36),
                width=max(1, int(round(s))),
            )
            tdraw.text((ix0 + inp_w * 0.5, cy_bar), v_str, fill=rgba("#f8fafc", 0.98), font=f_badge, anchor="mm")
            cur_x += seg_w + gap_f

    # Subtle source / caption line beneath the image (without compressing image aspect or size)
    if caption:
        f_cap = load_font(int(round(9.8 * fs * s)), bold=False, mono=is_mono)
        fit_cap = _truncate_text_pillow(tdraw, caption, f_cap, max(40.0 * s, iw))
        cap_y = (
            min(ch - 5.0 * s - dyn_bar_h, iy + ih + (22.0 if show_axes else 5.0) * fs * s)
        )
        tdraw.text(
            (ix + iw, cap_y),
            fit_cap,
            fill=rgba(ink_hex, min(0.9, ink_op * 0.82)),
            font=f_cap,
            anchor="rt",
        )


def _render_image_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    img_w = max(1, int(cell.get("img_width") or 16))
    img_h = max(1, int(cell.get("img_height") or 16))
    data_url = str(cell.get("data_url", ""))
    comp_url = cell.get("compare_data_url")
    interp = str(cell.get("interpolation", "nearest"))
    img_rendering = "pixelated" if interp == "nearest" else "auto"
    aspect = str(cell.get("aspect", "equal"))
    show_axes = bool(cell.get("axes", False))
    show_cbar = bool(cell.get("colorbar", False))
    is_3d = bool(cell.get("allow_3d", False)) and str(cell.get("view", "2d")).lower() == "3d"
    loupes = [lp for lp in (cell.get("loupes") or []) if lp.get("mode") in ("fixed", "dynamic")]

    vmin = float(cell.get("vmin") or 0.0)
    vmax = float(cell.get("vmax") or 1.0)
    if vmax <= vmin:
        vmax = vmin + 1.0

    if str(cell.get("geometry", "planar")).lower() == "spherical":
        src_pil = _png_data_url_to_pil(data_url) if data_url else PILImage.new("RGBA", (16, 16), (22, 78, 160, 255))
        sw, sh = src_pil.size
        src_px = src_pil.load()

        def draw_spherical_svg(frame: Field2DSvgFrame, cx: float, cy: float, rad: float) -> list[str]:
            parts_s: list[str] = []
            if src_px is None:
                return parts_s
            n_lat = min(36, max(12, sh))
            n_lon = min(72, max(24, sw))
            facets: list[tuple[float, str, str]] = []
            for i_lat in range(n_lat):
                v0 = i_lat / n_lat
                v1 = (i_lat + 1) / n_lat
                vm = 0.5 * (v0 + v1)
                sy_i = min(sh - 1, max(0, int(round((1.0 - vm) * (sh - 1)))))
                for j_lon in range(n_lon):
                    u0 = j_lon / n_lon
                    u1 = (j_lon + 1) / n_lon
                    um = 0.5 * (u0 + v1 * 0.0 + u1)
                    p3 = [
                        project_sphere_point(u0, v0, cx, cy, rad, frame.elev, frame.azim),
                        project_sphere_point(u1, v0, cx, cy, rad, frame.elev, frame.azim),
                        project_sphere_point(u1, v1, cx, cy, rad, frame.elev, frame.azim),
                        project_sphere_point(u0, v1, cx, cy, rad, frame.elev, frame.azim),
                    ]
                    zs = [pt[2] for pt in p3]
                    if max(zs) <= 0.0 or min(zs) < -0.16:
                        continue
                    z_avg = sum(zs) * 0.25
                    sx_i = min(sw - 1, max(0, int(round(um * (sw - 1)))))
                    r8, g8, b8, _a8 = src_px[sx_i, sy_i]
                    col_hex = shade_rgb_hex((r8, g8, b8), 0.48 + 0.52 * max(0.0, min(1.0, z_avg)))
                    pts_s = " ".join(f"{pt[0]:.1f},{pt[1]:.1f}" for pt in p3)
                    facets.append((z_avg, pts_s, col_hex))
            facets.sort(key=lambda it: it[0])
            for _z, pts_s, col_hex in facets:
                parts_s.append(f'  <polygon points="{pts_s}" fill="{col_hex}" stroke="{col_hex}" stroke-width="0.6" />')
            return parts_s

        return render_field2d_svg_scaffold(
            cell,
            cs,
            rx,
            ry,
            rw,
            rh,
            vmin=vmin,
            vmax=vmax,
            cbar_prefix="img_sph",
            x_domain=(0.0, float(img_w)),
            y_domain=(0.0, float(img_h)),
            draw_2d=lambda _f: [],
            draw_3d=lambda _f: [],
            draw_spherical=draw_spherical_svg,
        )

    if is_3d and cell.get("scalar_grid"):
        grid_vals = cell["scalar_grid"]
        ny = len(grid_vals)
        nx = len(grid_vals[0]) if ny > 0 else 1
        v_span = vmax - vmin

        def draw_3d_svg(frame: Field2DSvgFrame) -> list[str]:
            out_3d: list[str] = []
            step_x = max(1, nx // 32)
            step_y = max(1, ny // 32)
            for iy in range(0, ny, step_y):
                iy1 = min(ny, iy + step_y)
                v0 = 0.5 - (iy1 / ny)
                v1 = 0.5 - (iy / ny)
                for ix in range(0, nx, step_x):
                    ix1 = min(nx, ix + step_x)
                    u0 = (ix / nx) - 0.5
                    u1 = (ix1 / nx) - 0.5
                    val = float(grid_vals[iy][ix])
                    hn = max(0.0, min(1.0, (val - vmin) / v_span))
                    col_hex = sample_field_colormap_hex((val - vmin) / v_span, frame.cmap_name)
                    pts = [frame.proj(u0, v0, hn), frame.proj(u1, v0, hn), frame.proj(u1, v1, hn), frame.proj(u0, v1, hn)]
                    pts_str = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
                    out_3d.append(f'  <polygon points="{pts_str}" fill="{col_hex}" stroke="#090d16" stroke-opacity="0.3" stroke-width="0.6" />')
            return out_3d

        return render_field2d_svg_scaffold(
            cell,
            cs,
            rx,
            ry,
            rw,
            rh,
            vmin=vmin,
            vmax=vmax,
            x_domain=(0.0, float(img_w)),
            y_domain=(0.0, float(img_h)),
            cbar_prefix="imgcb",
            draw_2d=lambda _f: [],
            draw_3d=draw_3d_svg,
            draw_3d_xy_grid=True,
        )

    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    font_fam = MONOSPACE_STACK if is_mono else "Inter, system-ui, sans-serif"
    fscale = float(cs.get("font_scale", 1.0))
    label = str(cell.get("label", "")).strip()
    accent_hex = str(cell.get("color") or cs["accent"])
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    cmap_name = str(cell.get("cmap", "viridis"))

    has_dyn_bar = any(lp.get("mode") == "dynamic" for lp in loupes)
    top_pad = (36.0 if label else 14.0) * fscale
    bot_pad = (26.0 if show_axes else 14.0) * fscale + (30.0 * fscale if has_dyn_bar else 0.0)
    left_pad = (38.0 if show_axes else 14.0) * fscale
    cbar_res = (52.0 if show_cbar else 14.0) * fscale

    bx = rx + left_pad
    by = ry + top_pad
    bw = max(32.0, rw - left_pad - cbar_res)
    bh = max(32.0, rh - top_pad - bot_pad)
    ix, iy, iw, ih = _compute_fitted_image_rect(bx, by, bw, bh, img_w, img_h, aspect)

    uid = html.escape(str(cell.get("id", "img")))
    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 18:.1f}" y="{ry + 24 * fscale:.1f}" fill="{txt_hex}" '
            f'font-family="{font_fam}" font-size="{14 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    if comp_url:
        split_t = max(0.02, min(0.98, float(cell.get("compare_pos", 0.5))))
        split_x = ix + iw * split_t
        clip_left = f"{uid}_cmp_l"
        out.append(
            f'  <defs><clipPath id="{clip_left}"><rect x="{ix:.2f}" y="{iy:.2f}" '
            f'width="{iw * split_t:.2f}" height="{ih:.2f}" /></clipPath></defs>'
        )
        out.append(
            f'  <image href="{comp_url}" x="{ix:.2f}" y="{iy:.2f}" width="{iw:.2f}" height="{ih:.2f}" '
            f'preserveAspectRatio="none" style="image-rendering:{img_rendering}" />'
        )
        out.append(
            f'  <image href="{data_url}" x="{ix:.2f}" y="{iy:.2f}" width="{iw:.2f}" height="{ih:.2f}" '
            f'preserveAspectRatio="none" clip-path="url(#{clip_left})" style="image-rendering:{img_rendering}" />'
        )
        out.append(
            f'  <line x1="{split_x:.2f}" y1="{iy:.2f}" x2="{split_x:.2f}" y2="{iy + ih:.2f}" '
            f'stroke="#ffffff" stroke-width="2" />'
        )
    else:
        out.append(
            f'  <image href="{data_url}" x="{ix:.2f}" y="{iy:.2f}" width="{iw:.2f}" height="{ih:.2f}" '
            f'preserveAspectRatio="none" style="image-rendering:{img_rendering}" />'
        )

    out.append(
        f'  <rect x="{ix:.2f}" y="{iy:.2f}" width="{iw:.2f}" height="{ih:.2f}" '
        f'fill="none" stroke="{ink_hex}" stroke-opacity="0.38" stroke-width="1.1" />'
    )

    if show_axes:
        for xt in compute_axis_ticks(0.0, float(img_w), 5):
            if 0.0 <= xt <= img_w + 1e-6:
                px = ix + (xt / img_w) * iw
                out.append(
                    f'  <text x="{px:.2f}" y="{iy + ih + 14 * fscale:.2f}" text-anchor="middle" '
                    f'fill="{ink_hex}" font-family="{font_fam}" font-size="{10 * fscale:.1f}">{format_tick_number(xt)}</text>'
                )
        for yt in compute_axis_ticks(0.0, float(img_h), 5):
            if 0.0 <= yt <= img_h + 1e-6:
                py = iy + (yt / img_h) * ih
                out.append(
                    f'  <text x="{ix - 6:.2f}" y="{py + 3.5:.2f}" text-anchor="end" '
                    f'fill="{ink_hex}" font-family="{font_fam}" font-size="{10 * fscale:.1f}">{format_tick_number(yt)}</text>'
                )

    if show_cbar:
        grad_id = f"{uid}_cb_grad"
        stops_svg = []
        for si in range(9):
            frac = si / 8.0
            c_hex = sample_field_colormap_hex(1.0 - frac, cmap_name)
            stops_svg.append(f'<stop offset="{frac * 100:.1f}%" stop-color="{c_hex}" />')
        cb_x = bx + bw + 10.0
        cb_w = 11.0 * fscale
        out.append(f'  <defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">{"".join(stops_svg)}</linearGradient></defs>')
        out.append(f'  <rect x="{cb_x:.2f}" y="{iy:.2f}" width="{cb_w:.2f}" height="{ih:.2f}" fill="url(#{grad_id})" stroke="{ink_hex}" stroke-opacity="0.35" />')

    # Vector clipped Loupes
    for li, lp in enumerate(loupes):
        src_cx, src_cy, r_src, lens_cx, lens_cy, r_lens = _resolve_loupe_screen_geometry(
            lp, ix, iy, iw, ih, img_w, img_h
        )
        lp_hex = str(lp.get("color") or accent_hex)
        zoom = max(1.0, float(lp.get("zoom", 4.0)))
        size_img = max(2.0, float(lp.get("size", 16.0)))
        lx_img = float(lp.get("x", img_w * 0.5))
        ly_img = float(lp.get("y", img_h * 0.5))

        if math.hypot(lens_cx - src_cx, lens_cy - src_cy) > 2.5:
            for p0, p1 in _external_circle_tangents(src_cx, src_cy, r_src, lens_cx, lens_cy, r_lens):
                out.append(
                    f'  <line x1="{p0[0]:.2f}" y1="{p0[1]:.2f}" x2="{p1[0]:.2f}" y2="{p1[1]:.2f}" '
                    f'stroke="{lp_hex}" stroke-opacity="0.8" stroke-width="1.4" />'
                )
            out.append(
                f'  <circle cx="{src_cx:.2f}" cy="{src_cy:.2f}" r="{r_src:.2f}" '
                f'fill="none" stroke="{lp_hex}" stroke-width="1.8" />'
            )

        clip_id = f"{uid}_lp_{li}"
        px_s = min(iw / max(1, img_w), ih / max(1, img_h))
        size_eff = min(float(min(img_w, img_h)), max(2.0, (2.0 * r_src) / max(1e-6, px_s)))
        half_w = size_eff * 0.5
        samp_cx = max(half_w, min(float(img_w) - half_w, lx_img)) if img_w > size_eff else img_w * 0.5
        samp_cy = max(half_w, min(float(img_h) - half_w, ly_img)) if img_h > size_eff else img_h * 0.5
        scale_x = (2.0 * r_lens) / size_eff
        scale_y = (2.0 * r_lens) / size_eff
        draw_w = img_w * scale_x
        draw_h = img_h * scale_y
        draw_x = lens_cx - samp_cx * scale_x
        draw_y = lens_cy - samp_cy * scale_y

        out.append(f'  <defs><clipPath id="{clip_id}"><circle cx="{lens_cx:.2f}" cy="{lens_cy:.2f}" r="{r_lens:.2f}" /></clipPath></defs>')
        out.append(f'  <circle cx="{lens_cx:.2f}" cy="{lens_cy:.2f}" r="{r_lens:.2f}" fill="#0b1120" />')
        out.append(
            f'  <image href="{data_url}" x="{draw_x:.2f}" y="{draw_y:.2f}" width="{draw_w:.2f}" height="{draw_h:.2f}" '
            f'preserveAspectRatio="none" clip-path="url(#{clip_id})" style="image-rendering:{img_rendering}" />'
        )
        out.append(
            f'  <circle cx="{lens_cx:.2f}" cy="{lens_cy:.2f}" r="{r_lens:.2f}" fill="none" stroke="#ffffff" stroke-width="2.2" />'
        )
        out.append(
            f'  <circle cx="{lens_cx:.2f}" cy="{lens_cy:.2f}" r="{r_lens + 1.2:.2f}" fill="none" stroke="{lp_hex}" stroke-width="1.5" />'
        )

    caption_svg = str(cell.get("caption", "")).strip()
    if caption_svg:
        cap_y = min(ry + rh - 5.0, iy + ih + (22.0 if show_axes else 12.0) * fscale)
        out.append(
            f'  <text x="{ix + iw:.2f}" y="{cap_y:.2f}" text-anchor="end" fill="{ink_hex}" fill-opacity="0.78" '
            f'font-family="{font_fam}" font-size="{9.8 * fscale:.1f}">{html.escape(caption_svg)}</text>'
        )

    return out


def _render_image_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(colors.get("reset"))
    rst = colors.get("reset", "")
    src_im = _png_data_url_to_pil(str(cell.get("data_url", "")))
    img_w = int(cell.get("img_width") or src_im.width)
    img_h = int(cell.get("img_height") or src_im.height)

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    loupes = cell.get("loupes") or []
    meta = f"{img_w}×{img_h}px"
    if loupes:
        lp0 = loupes[0]
        meta += f" · loupe({lp0.get('mode')} ×{lp0.get('zoom', 4):g})"
    hdr_txt = f"{label}  [{meta}]" if label else f"[{meta}]"
    lines.append(ansi_fg(str(cell.get("color") or "#38bdf8"), ansi, bold=True) + hdr_txt[:inner_w] + rst)

    avail_h = max(2, inner_h - len(lines))
    # Each character cell displays 2 vertical pixels via `▀` (`~2:1` char aspect)
    cols = max(4, min(inner_w, int(round(avail_h * 2.0 * (img_w / max(1, img_h))))))
    rows_px = max(2, avail_h * 2)
    thumb = src_im.resize((cols, rows_px), resample=PILImage.Resampling.BILINEAR).convert("RGB")
    px = thumb.load()
    assert px is not None
    pad_left = " " * max(0, (inner_w - cols) // 2)

    for r_pair in range(0, rows_px, 2):
        if ansi:
            segs: list[str] = [pad_left]
            for cx in range(cols):
                tr, tg, tb = px[cx, r_pair]
                br, bg, bb = px[cx, min(rows_px - 1, r_pair + 1)]
                segs.append(f"{ansi_rgb_fg(tr, tg, tb)}{ansi_rgb_bg(br, bg, bb)}▀")
            segs.append(rst)
            lines.append("".join(segs))
        else:
            shades = " .:-=+*#%@"
            chars: list[str] = [pad_left]
            for cx in range(cols):
                tr, tg, tb = px[cx, r_pair]
                lum = (0.299 * tr + 0.587 * tg + 0.114 * tb) / 255.0
                chars.append(shades[min(len(shades) - 1, int(lum * len(shades)))])
            lines.append("".join(chars))

    while len(lines) < inner_h:
        lines.append("")
    return lines[:inner_h]


register_chart_renderers(
    "image",
    pillow=_render_image_pillow,
    svg=_render_image_svg,
    tui=_render_image_tui,
)
