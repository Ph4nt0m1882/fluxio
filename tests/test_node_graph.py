"""Tests for `fx.NodeGraph` / `fx.node_graph` / `fig.node_graph` (`Scene` family: V1 Network Topology
with `layered` / `force` / `circular` layouts, subnet `zone` enclosures, `card` & `circle` nodes,
`fx.Icon` + `status` LEDs, directed/bidirectional/animated packet edges, and synchronized exports)."""

from __future__ import annotations

from pathlib import Path
from PIL import Image as PILImage
import pytest

import fluxio as fx


def test_node_graph_hierarchy_chainable_builder_and_zones():
    g = fx.NodeGraph(layout="layered", direction="LR", title="Cold-Chain OT Topology")
    assert isinstance(g, fx.NodeGraph)
    assert isinstance(g, fx.Scene)
    assert isinstance(g, fx.Visual)
    assert not isinstance(g, fx.Axis2D)

    g.node(
        "wan",
        "Public WAN",
        subtitle="Shodan / Internet",
        icon=fx.Icon.lucide("globe", force_color="#38bdf8"),
        status="warn",
        zone="WAN",
    )
    g.node(
        "vpn",
        "Exposed Gateway",
        subtitle="185.22.4.12:443",
        icon=fx.Icon.lucide("shield-alert", force_color="#ef4444"),
        status="crit",
        zone="DMZ",
        details={"CVE": "Default Creds", "Port": "443/tcp"},
    )
    g.node(
        "plc",
        "Danfoss AK-SM800A",
        subtitle="10.20.0.10:502",
        icon=fx.Icon.lucide("cpu", force_color="#f97316"),
        status="crit",
        zone="OT VLAN",
    )
    g.node(
        "probe",
        "Evaporator Probe",
        subtitle="-22.4 °C",
        icon=fx.Icon.lucide("thermometer", force_color="#10b981"),
        status="ok",
        zone="OT VLAN",
    )

    g.edge("wan", "vpn", label="HTTPS", color="#f59e0b", animate=True)
    g.edge("vpn", "plc", label="Modbus :502", color="#ef4444", linestyle="dashed", animate=True)
    g.edge("plc", "probe", label="RS-485", bidirectional=True, color="#10b981")
    g.zone("OT VLAN", label="OT Cold-Room VLAN 20", color="#f97316")

    assert g.is_dynamic is True  # Animated edges make scene dynamic for packet flow!
    spec = g.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "node_graph"
    assert cell["layout"] == "layered"
    assert cell["direction"] == "LR"
    assert cell["node_shape"] == "card"
    assert len(cell["nodes"]) == 4
    assert len(cell["edges"]) == 3
    assert len(cell["zones"]) == 3

    # Verify Sugiyama layered LR ordering: x(wan) < x(vpn) < x(plc) < x(probe)
    by_id = {n["id"]: n for n in cell["nodes"]}
    assert by_id["wan"]["x"] < by_id["vpn"]["x"] < by_id["plc"]["x"] < by_id["probe"]["x"]
    assert by_id["vpn"]["details"]["CVE"] == "Default Creds"

    ot_zone = next(z for z in cell["zones"] if z["id"] == "OT VLAN")
    assert ot_zone["label"] == "OT Cold-Room VLAN 20"
    assert set(ot_zone["node_ids"]) == {"plc", "probe"}


def test_node_graph_dict_shorthand_auto_nodes_and_layouts():
    # Passing edges directly auto-creates missing nodes; test force & circular layouts
    g_force = fx.node_graph(
        edges=[
            ("core-1", "core-2", {"label": "400G", "bidirectional": True}),
            ("core-1", "edge-a"),
            ("core-2", "edge-b"),
            ("edge-a", "edge-b", {"linestyle": "dotted"}),
        ],
        layout="force",
        node_shape="circle",
        seed=7,
    )
    c_f = g_force.to_spec()["cells"][0]
    assert c_f["layout"] == "force"
    assert c_f["node_shape"] == "circle"
    assert len(c_f["nodes"]) == 4
    assert all(0.0 <= n["x"] <= 1.0 and 0.0 <= n["y"] <= 1.0 for n in c_f["nodes"])

    # Deterministic: second call with same seed produces identical coordinates
    g_force_2 = fx.node_graph(
        edges=[
            ("core-1", "core-2", {"label": "400G", "bidirectional": True}),
            ("core-1", "edge-a"),
            ("core-2", "edge-b"),
            ("edge-a", "edge-b", {"linestyle": "dotted"}),
        ],
        layout="force",
        node_shape="circle",
        seed=7,
    )
    c_f2 = g_force_2.to_spec()["cells"][0]
    assert [(n["x"], n["y"]) for n in c_f["nodes"]] == [(n["x"], n["y"]) for n in c_f2["nodes"]]

    # Circular layout + parallel opposing edges get opposite non-zero curvatures
    g_circ = fx.node_graph(
        nodes=["N1", "N2", "N3", "N4"],
        edges=[("N1", "N2", {"label": "Req"}), ("N2", "N1", {"label": "Ack"})],
        layout="circular",
    )
    c_c = g_circ.to_spec()["cells"][0]
    assert len(c_c["edges"]) == 2
    assert c_c["edges"][0]["curvature"] > 0
    assert c_c["edges"][1]["curvature"] > 0  # Since N1->N2 and N2->N1 have reversed direction, same sign bends away from each other!


def test_node_graph_tb_direction_manual_pos_and_all_exports(tmp_path: Path):
    fig = fx.Figure(rows=1, cols=2, title="Network Topology Suite", size=(860, 440))

    g1 = fig[0, 0].style(accent="#38bdf8", accent_side="left").node_graph(
        layout="layered",
        direction="TB",
        card_title="Kill-Chain (Top-Down)",
    )
    g1.node("att", "Attacker", subtitle="Shodan Scan", status="crit", zone="External")
    g1.node("gw", "Edge Router", subtitle="Port 502 Open", status="warn", zone="Perimeter")
    g1.node("ctrl", "PLC Master", subtitle="Write Coils", status="crit", zone="OT")
    g1.edge("att", "gw", label="Recon", color="#f59e0b", animate=True)
    g1.edge("gw", "ctrl", label="Exploit", color="#ef4444", animate=True)

    g2 = fig[0, 1].style(variant="reverse", accent="#0f766e", accent_side="right").node_graph(
        layout="circular",
        node_shape="circle",
        card_title="Mesh Ring (Circle Nodes)",
    )
    for k in range(5):
        g2.node(f"r{k}", f"Node {k + 1}", status="ok", icon=fx.Icon.lucide("server"))
    for k in range(5):
        g2.edge(f"r{k}", f"r{(k + 1) % 5}", bidirectional=True)

    # Verify TB ordering: y(att) < y(gw) < y(ctrl)
    s_fig = fig.to_spec()
    n_tb = {n["id"]: n for n in s_fig["cells"][0]["nodes"]}
    assert n_tb["att"]["y"] < n_tb["gw"]["y"] < n_tb["ctrl"]["y"]

    p_png = fig.save(tmp_path / "topo.png", scale=1.5)
    p_svg = fig.save(tmp_path / "topo.svg")
    p_gif = fig.save(tmp_path / "topo.gif", duration=0.5, fps=8, scale=0.8)
    p_html = fig.save(tmp_path / "topo.html")
    p_json = fig.save(tmp_path / "topo.json")
    txt = fig.to_text(ansi=True, width=76)

    assert p_png.stat().st_size > 2000
    with PILImage.open(p_png) as im:
        assert im.size == (int(860 * 1.5), int(440 * 1.5))
    assert "<svg" in p_svg.read_text(encoding="utf-8")
    assert p_gif.stat().st_size > 1500
    assert p_html.stat().st_size > 4000
    assert p_json.stat().st_size > 1000
    assert "Network Topology Suite" in txt
