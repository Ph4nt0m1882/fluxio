"""Transverse state extraction (`.get_data()`) & slot-morphing choreography (`.switch(...)`)
shared across discrete-element Fluxio visualizations (`Bar`, `Hist`, `Stem`, `Scatter`) and `Figure`."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import functools
from typing import Any


def _smoothstep01(x: float) -> float:
    u = max(0.0, min(1.0, float(x)))
    return u * u * (3.0 - 2.0 * u)


@functools.total_ordering
@dataclass
class MorphItem:
    """Self-sufficient, naturally sortable (`sorted(chart.get_data())`) element descriptor."""

    uid: str
    label: str
    value: float
    x: float | None = None
    color: str | None = None
    icon: str | None = None
    marker: str | None = None
    size: float | None = None
    base: float = 0.0
    total: bool = False

    def clone(self) -> MorphItem:
        return MorphItem(
            uid=self.uid,
            label=self.label,
            value=float(self.value),
            x=float(self.x) if self.x is not None else None,
            color=self.color,
            icon=self.icon,
            marker=self.marker,
            size=float(self.size) if self.size is not None else None,
            base=float(self.base),
            total=bool(self.total),
        )

    def __lt__(self, other: object) -> bool:
        if isinstance(other, MorphItem):
            if self.value != other.value:
                return self.value < other.value
            return self.label < other.label
        if isinstance(other, (int, float)):
            return self.value < float(other)
        return NotImplemented

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def __setitem__(self, key: str, val: Any) -> None:
        setattr(self, key, val)


def resolve_switch_state(
    current: Sequence[MorphItem],
    swaps_or_items: Any,
    second_idx: int | None = None,
) -> list[MorphItem]:
    """Compute the next `list[MorphItem]` after applying swap tuple(s) or a reordered reference sequence."""
    state = [it.clone() for it in current]
    n = len(state)
    if n == 0:
        return state

    # 1. Two-argument shorthand: `.switch(i, j)`
    if second_idx is not None:
        i0 = int(swaps_or_items) % n
        j0 = int(second_idx) % n
        state[i0], state[j0] = state[j0], state[i0]
        return state

    # 2. Single `(i, j)` index swap tuple: `.switch((i, j))`
    if (
        isinstance(swaps_or_items, tuple)
        and len(swaps_or_items) == 2
        and isinstance(swaps_or_items[0], int)
        and isinstance(swaps_or_items[1], int)
        and not isinstance(swaps_or_items[0], bool)
    ):
        i0 = swaps_or_items[0] % n
        j0 = swaps_or_items[1] % n
        state[i0], state[j0] = state[j0], state[i0]
        return state

    # 3. Dict `{label: new_value}` reordered mapping
    if isinstance(swaps_or_items, Mapping):
        by_lbl = {it.label: it.clone() for it in state}
        rebuilt: list[MorphItem] = []
        used_uids: set[str] = set()
        for idx, (k_lbl, v_num) in enumerate(swaps_or_items.items()):
            s_lbl = str(k_lbl)
            if s_lbl in by_lbl and by_lbl[s_lbl].uid not in used_uids:
                item = by_lbl[s_lbl].clone()
                item.value = float(v_num)
                used_uids.add(item.uid)
            else:
                item = MorphItem(uid=f"m_new_{idx}_{s_lbl}", label=s_lbl, value=float(v_num))
            rebuilt.append(item)
        return rebuilt

    if isinstance(swaps_or_items, Sequence) and not isinstance(swaps_or_items, (str, bytes)):
        seq = list(swaps_or_items)
        if not seq:
            return state

        # 4. Reordered `Sequence[MorphItem]` (from `.get_data()`)
        if isinstance(seq[0], MorphItem):
            return [it.clone() for it in seq]

        # 5. Sequence of `(i_origin, i_dest)` swap tuples: `.switch([(0, 3), (1, 2)])`
        if (
            isinstance(seq[0], Sequence)
            and not isinstance(seq[0], (str, bytes))
            and len(seq[0]) == 2
            and isinstance(seq[0][0], int)
            and isinstance(seq[0][1], int)
        ):
            for pair in seq:
                i0 = int(pair[0]) % n
                j0 = int(pair[1]) % n
                state[i0], state[j0] = state[j0], state[i0]
            return state

        # 6. Reordered category label strings: `.switch(["Gemini", "GPT", "Claude"])`
        if isinstance(seq[0], str):
            pool = list(state)
            reordered: list[MorphItem] = []
            for lbl in seq:
                match_idx = next((k for k, p in enumerate(pool) if p.label == lbl), None)
                if match_idx is not None:
                    reordered.append(pool.pop(match_idx))
            reordered.extend(pool)
            return reordered

    raise TypeError(
        "Invalid `.switch(...)` argument: expected `(i, j)`, `[(i, j), ...]`, "
        "a reordered `list[MorphItem]` from `.get_data()`, a list of category labels, or `{label: value}`."
    )


class MorphTimeline:
    """Stores step-by-step `.switch(...)` keyframes and evaluates smooth continuous slot positions at any `t`."""

    def __init__(self, step_duration: float = 0.22, hold_end: float = 0.50) -> None:
        self.keyframes: list[list[MorphItem]] = []
        self.step_duration = max(0.04, float(step_duration))
        self.hold_end = max(0.1, float(hold_end))

    @property
    def active(self) -> bool:
        return len(self.keyframes) >= 2

    def effective_step_duration(self, total_budget: float | None = None) -> float:
        m = max(1, len(self.keyframes) - 1)
        if total_budget is not None and total_budget > 0:
            usable = max(0.05, total_budget * 0.84)
            return usable / m
        return min(self.step_duration, 8.0 / m)

    def recommended_duration(self) -> float:
        if not self.active:
            return 0.0
        m = len(self.keyframes) - 1
        return m * self.effective_step_duration() + self.hold_end

    def record(
        self,
        initial_if_empty: Sequence[MorphItem],
        next_items: Sequence[MorphItem],
        step_duration: float | None = None,
    ) -> None:
        if not self.keyframes:
            self.keyframes.append([it.clone() for it in initial_if_empty])
        if step_duration is not None:
            self.step_duration = max(0.04, float(step_duration))
        self.keyframes.append([it.clone() for it in next_items])

    def clear(self) -> None:
        self.keyframes.clear()

    def interpolate_at(
        self,
        t: float,
        *,
        total_budget: float | None = None,
    ) -> tuple[list[MorphItem], list[float]]:
        """Return `(ordered_items, fractional_slots)` at timestamp `t` (`0.0 <= slot <= N - 1`)."""
        if not self.keyframes:
            return ([], [])
        if len(self.keyframes) == 1:
            only = [it.clone() for it in self.keyframes[0]]
            return (only, [float(i) for i in range(len(only))])

        m = len(self.keyframes) - 1
        s_dur = self.effective_step_duration(total_budget)
        hold = (total_budget * 0.16) if (total_budget is not None and total_budget > 0) else self.hold_end
        cycle = m * s_dur + hold
        tau = (float(t) % cycle) if cycle > 1e-6 else 0.0

        if tau >= m * s_dur:
            last = [it.clone() for it in self.keyframes[-1]]
            return (last, [float(i) for i in range(len(last))])

        k = min(m - 1, max(0, int(tau / s_dur)))
        u = _smoothstep01((tau - k * s_dur) / s_dur)
        kf_a = self.keyframes[k]
        kf_b = self.keyframes[k + 1]

        pos_a = {it.uid: idx for idx, it in enumerate(kf_a)}
        pos_b = {it.uid: idx for idx, it in enumerate(kf_b)}
        by_uid_a = {it.uid: it for it in kf_a}
        by_uid_b = {it.uid: it for it in kf_b}

        ref_list = kf_b if u >= 0.5 else kf_a
        items_out: list[MorphItem] = []
        slots_out: list[float] = []

        for idx, ref_it in enumerate(ref_list):
            uid = ref_it.uid
            sa = float(pos_a.get(uid, idx))
            sb = float(pos_b.get(uid, idx))
            ia = by_uid_a.get(uid, ref_it)
            ib = by_uid_b.get(uid, ref_it)
            merged = ref_it.clone()
            merged.value = ia.value + (ib.value - ia.value) * u
            merged.base = ia.base + (ib.base - ia.base) * u
            items_out.append(merged)
            slots_out.append(round(sa + (sb - sa) * u, 5))

        return (items_out, slots_out)


def interp_slot_coords(slot_coords: Sequence[float], fractional_slots: Sequence[float]) -> list[float]:
    """Map fractional slot indices `[0 .. N-1]` onto sorted/reference 1D coordinates `slot_coords`."""
    n = len(slot_coords)
    if n == 0:
        return [float(s) for s in fractional_slots]
    if n == 1:
        return [float(slot_coords[0]) for _ in fractional_slots]
    out: list[float] = []
    for sf in fractional_slots:
        clamped = max(0.0, min(float(n - 1), float(sf)))
        i0 = min(n - 1, int(clamped))
        i1 = min(n - 1, i0 + 1)
        frac = clamped - i0
        out.append(round(float(slot_coords[i0]) + (float(slot_coords[i1]) - float(slot_coords[i0])) * frac, 6))
    return out
