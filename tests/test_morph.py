"""Tests for Fluxio's transverse state extraction (`.get_data()`) & slot-morphing choreography (`.switch(...)`)
across `Bar`, `Hist`, `Stem`, `Scatter`, `SubplotSlot`, and `Figure`."""

from __future__ import annotations

from pathlib import Path
import pytest

import fluxio as fx


def test_bar_get_data_sort_and_switch_preserves_icons_and_colors():
    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")

    b = fx.Bar(
        ["Claude", "GPT", "Gemini"],
        [3.00, 2.50, 0.35],
        color=["#d97757", "#10a37f", "#38bdf8"],
        icon=[ic_cla, ic_gpt, ic_gem],
        unit=" $/M",
        card_title="LLM Token Price",
    )

    items = b.get_data()
    assert len(items) == 3
    assert [it.label for it in items] == ["Claude", "GPT", "Gemini"]
    assert [it.value for it in items] == pytest.approx([3.00, 2.50, 0.35])
    assert items[0]["label"] == "Claude"

    # Update live price & sort naturally (MorphItem orders by .value ascending!)
    items[1].value = 1.80
    cheapest_first = sorted(items)
    assert [it.label for it in cheapest_first] == ["Gemini", "GPT", "Claude"]

    b.switch(cheapest_first)
    assert b.is_dynamic is True  # Recorded initial -> sorted morph choreography!

    after = b.get_data()
    assert [it.label for it in after] == ["Gemini", "GPT", "Claude"]
    assert [it.value for it in after] == pytest.approx([0.35, 1.80, 3.00])
    # Icons & colors moved WITH their provider!
    assert after[0].color == "#38bdf8"
    assert after[0].icon == ic_gem.id
    assert after[2].color == "#d97757"
    assert after[2].icon == ic_cla.id

    spec = b.to_spec(bake_duration=1.0)
    c = spec["cells"][0]
    assert c["dynamic"] is True
    assert len(c["series"][0]["frames"]) >= 10
    # Mid-transition frame has fractional `slots` so bars glide smoothly instead of popping!
    mid_fr = c["series"][0]["frames"][len(c["series"][0]["frames"]) // 3]
    assert "slots" in mid_fr and len(mid_fr["slots"]) == 3


def test_hist_bubblesort_switch_choreography_invariants_and_gif(tmp_path: Path):
    # Classic sorting algorithm demo on a 1D Hist!
    raw_samples = [
        1.2, 1.3, 1.4, 1.5, 1.6,       # bin 0: count 5
        2.2,                            # bin 1: count 1
        3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8,  # bin 2: count 7
        4.2, 4.3, 4.4,                  # bin 3: count 3
    ]
    h = fx.Hist(raw_samples, bins=[1.0, 2.0, 3.0, 4.0, 5.0], cmap="turbo", card_title="BubbleSort on Hist")
    bins_items = h.get_data()
    assert [it.value for it in bins_items] == pytest.approx([5.0, 1.0, 7.0, 3.0])

    # Run BubbleSort recording every adjacent swap via h.switch((j, j + 1))!
    arr = list(bins_items)
    n = len(arr)
    swaps_count = 0
    for i in range(n):
        for j in range(0, n - i - 1):
            if arr[j] > arr[j + 1]:
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
                h.switch((j, j + 1))
                swaps_count += 1

    assert swaps_count == 3  # (5,1), (7,3), (5,3) -> [1, 3, 5, 7]
    final_items = h.get_data()
    assert [it.value for it in final_items] == pytest.approx([1.0, 3.0, 5.0, 7.0])

    # Verify heights are NEVER shrunk/grown at mid-swap — only horizontal slots glide!
    spec_mid = h.to_spec(t=0.12)
    sr_mid = spec_mid["cells"][0]["series"][0]
    assert sorted(sr_mid["values"]) == pytest.approx([1.0, 3.0, 5.0, 7.0])
    assert "slots" in sr_mid and len(sr_mid["slots"]) == 4

    # Animated GIF & HTML export work out-of-the-box
    p_gif = tmp_path / "hist_sort.gif"
    p_html = tmp_path / "hist_sort.html"
    h.save(p_gif, duration=0.8, fps=10, scale=0.6)
    h.save(p_html)
    assert p_gif.exists() and p_gif.stat().st_size > 1000
    assert p_html.exists()


def test_stem_and_scatter_get_data_and_switch():
    st = fx.Stem(["A", "B", "C", "D"], [40, 10, 30, 20], color="#38bdf8")
    st.switch([(0, 1), (2, 3)])
    assert [it.value for it in st.get_data()] == pytest.approx([10.0, 40.0, 20.0, 30.0])
    assert [it.label for it in st.get_data()] == ["B", "A", "D", "C"]

    sc = fx.Scatter([1.0, 2.0, 3.0], [90.0, 20.0, 50.0], s=[8, 14, 20])
    sc_items = sc.get_data()
    sc.switch(sorted(sc_items))  # Reorders points across the X slots [1.0, 2.0, 3.0] by ascending Y!
    after_sc = sc.get_data()
    assert [it.value for it in after_sc] == pytest.approx([20.0, 50.0, 90.0])
    assert [it.x for it in after_sc] == pytest.approx([1.0, 2.0, 3.0])
    assert [it.size for it in after_sc] == pytest.approx([14.0, 20.0, 8.0])


def test_figure_cell_switch_slot_delegation_and_plot_guard():
    # 1. Multi-cell Figure.switch swaps grid positions of two sub-charts
    fig = fx.Figure(rows=1, cols=2, title="Swap Grid Cells")
    c0 = fig[0, 0].number(42, label="Left KPI")
    c1 = fig[0, 1].bar(["X", "Y"], [8, 3], card_title="Right Bar")

    # Slot-level get_data & switch
    assert [it.value for it in fig[0, 1].get_data()] == pytest.approx([8.0, 3.0])
    fig[0, 1].switch(0, 1)
    assert [it.value for it in fig[0, 1].get_data()] == pytest.approx([3.0, 8.0])

    # Swap subplot positions (0, 0) <-> (0, 1)
    fig.switch((0, 0), (0, 1))
    assert (c0.row, c0.col) == (0, 1)
    assert (c1.row, c1.col) == (0, 0)

    # 2. Continuous curve Plot rejects .switch() with a clear TypeError
    p = fx.Plot([0, 1, 2], [3, 5, 4])
    with pytest.raises(TypeError, match="switch"):
        p.switch((0, 2))
