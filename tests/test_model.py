from __future__ import annotations

import struct
from pathlib import Path

import fluxio as fx


class _ArrayLike:
    """Minimal duck-typed NumPy ndarray stand-in (Fluxio has 0 mandatory heavy deps)."""

    def __init__(self, data: list) -> None:
        self._data = data

    def tolist(self) -> list:
        return self._data


def test_model_primitives_numpy_and_isometric_exposition() -> None:
    # 1. Primitive shorthand + isometric + rainbow texture + rotate exposition
    m = fx.model(
        "cube",
        mode="solid",
        projection="isometric",
        exposition="rotate",
        texture="rainbow",
        title="Rainbow Isometric Cube",
    )
    spec = m.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "model"
    assert cell["mode"] == "solid"
    assert cell["projection"] == "ortho"
    assert abs(cell["elev"] - 35.264) < 0.05
    assert abs(cell["azim"] - 45.0) < 0.05
    assert cell["exposition"] == "rotate"
    assert cell["dynamic"] is True
    # Subdivided rainbow cube gives smooth corner-to-corner gradient (6 * 8 * 8 * 2 = 768 tris)
    assert len(cell["faces"]) == 768
    assert len(cell["face_colors"]) == 768
    assert len(set(cell["face_colors"])) > 20  # continuous corner-to-corner rainbow spectrum

    # 2. Direct array-like (NumPy-compatible) (vertices, faces) + static exposition
    verts = _ArrayLike([[0, 0, 0], [1, 0, 0], [0.5, 1, 0], [0.5, 0.5, 1]])
    faces = _ArrayLike([[0, 1, 2], [0, 1, 3], [1, 2, 3], [2, 0, 3]])
    colors = _ArrayLike([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 1.0, 0.0]])
    m_np = fx.model((verts, faces), colors=colors, exposition="static", mode="both")
    c_np = m_np.to_spec()["cells"][0]
    assert c_np["exposition"] == "static"
    assert c_np["dynamic"] is False
    assert len(c_np["vertices"]) == 4
    assert len(c_np["faces"]) == 4
    assert c_np["face_colors"][0] == "#ff0000"
    assert c_np["face_colors"][1] == "#00ff00"


def test_model_obj_and_stl_file_loaders(tmp_path: Path) -> None:
    # Wavefront .obj with quad face (auto-triangulated)
    obj_path = tmp_path / "quad.obj"
    obj_path.write_text(
        "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n",
        encoding="utf-8",
    )
    m_obj = fx.model(obj_path, mode="wireframe", exposition="fix")
    c_obj = m_obj.to_spec()["cells"][0]
    assert len(c_obj["vertices"]) == 4
    assert len(c_obj["faces"]) == 2
    assert c_obj["mode"] == "wireframe"

    # Binary .stl with 1 triangle
    stl_path = tmp_path / "tri.stl"
    header = b"fluxio binary stl test".ljust(80, b"\x00")
    tri_data = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    stl_path.write_bytes(header + struct.pack("<I", 1) + tri_data)
    m_stl = fx.model(stl_path, texture="normal")
    c_stl = m_stl.to_spec()["cells"][0]
    assert len(c_stl["vertices"]) == 3
    assert len(c_stl["faces"]) == 1


def test_model_terminale_3_steps_and_exports(tmp_path: Path) -> None:
    fig = fx.Figure(rows=1, cols=3, title="Terminale 3D Cube Exercise", size=(1080, 400))
    fig[0, 0].model("cube", mode="wireframe", exposition="static", card_title="1. Wireframe (Static)")
    fig[0, 1].model("cube", mode="wireframe", exposition="rotate", card_title="2. Rotating Wireframe")
    fig[0, 2].model("cube", mode="solid", texture="rainbow", exposition="rotate", card_title="3. Rainbow Rotating")

    spec = fig.to_spec()
    assert len(spec["cells"]) == 3
    assert [c["exposition"] for c in spec["cells"]] == ["static", "rotate", "rotate"]

    png_path = tmp_path / "model.png"
    svg_path = tmp_path / "model.svg"
    fig.save(png_path)
    fig.save(svg_path)
    assert png_path.exists() and png_path.stat().st_size > 2000
    assert "<svg" in svg_path.read_text(encoding="utf-8")
    assert len(fig.to_text()) > 20
