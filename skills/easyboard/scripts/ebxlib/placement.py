"""Compare bounded, fully checked placements, without editing the design spec."""

from dataclasses import replace
from itertools import islice
from math import ceil, isfinite

from easyboard.design import pcb_place as pcb
from easyboard.design.spec import SpecError


def alternatives(edges):
    # Include same-edge placements and banks of four or more connectors,
    # which the upstream distinct-edge shortlist does not explore.
    for edge in pcb.EDGES:
        yield (edge,) * len(edges)
    for step in (1, 2, 3):
        yield tuple(pcb.EDGES[(pcb.EDGES.index(e) + step) % 4] for e in edges)
    for step in (1, 2, 3):
        for i, edge in enumerate(edges):
            yield edges[:i] + (pcb.EDGES[(pcb.EDGES.index(edge) + step) % 4],) + edges[i + 1 :]


def trim_frame(spec, fps, plan):
    """Remove only rounding slack. Do not shrink the courtyard or move parts relative to one another."""
    pads = pcb.pads_from_plan(fps, plan)
    from math import sin, cos, radians

    def extent(p):
        angle = radians(p.get("rot") or 0)
        a, b = abs(cos(angle)) / 2, abs(sin(angle)) / 2
        w, h = p["w"] * a + p["h"] * b, p["h"] * a + p["w"] * b
        return p["x"] - w, p["y"] - h, p["x"] + w, p["y"] + h

    bounds = [extent(p) for c in pads.values() for p in c["pads"]]
    margin = pcb.COURTYARD + spec.board_margin * pcb.MIL
    shift, size = {}, []
    for axis, key in enumerate(("x", "y")):
        low = min(b[axis] for b in bounds) - margin
        high = max(b[axis + 2] for b in bounds) + margin
        old = plan["boardMil"][axis]
        # Keep 0.1 mil clearance for editor coordinate rounding.
        new = ceil(ceil((high - low + 0.2) * 10 / pcb.MIL) * pcb.MIL) / 10
        size.append(min(old, new))
        shift[key] = round((new - high - low) / 2, 1) if new < old else 0
    if size == plan["boardMil"]:
        return plan
    moved = [{**p, **{k: round(p[k] + d, 1) for k, d in shift.items()}} for p in plan["placements"]]
    notes = [s for s in plan["notes"] if not s.startswith("自动板框 ")]
    notes.append(f"EBX 自动板框 {size[0] / pcb.MIL:.2f} × {size[1] / pcb.MIL:.2f} mm，仅去除取整余量。")
    return {**plan, "boardMil": size, "placements": moved, "notes": notes}


def compact(original, spec, fps, board_mil, direction):
    if spec.board_auto and (not isfinite(spec.board_margin) or spec.board_margin < 0):
        raise SpecError(["自动板框留边必须为有限非负数"])
    base = original(spec, fps, board_mil, direction)
    if not spec.board_auto:
        return base
    import inspect

    once = getattr(pcb, "_plan_pcb_once", None)
    if not callable(once) or "compact_pass" not in inspect.signature(once).parameters:
        base["notes"].append("上游接口变化，保留原布局，未执行额外方向搜索")
        if not pcb.check_pcb(pcb.pads_from_plan(fps, base), tuple(base["boardMil"]), spec, base)["ok"]:
            raise SpecError(["上游布局未通过复核"])
        return base
    spec.validate_placement_frame()
    hints = spec.pcb_placement
    free = {
        p["ref"]: p["edge"]
        for p in base["placements"]
        if "edge" in p
        and not hints.get(p["ref"])
        and pcb.edge_kind(p["ref"], fps[p["ref"]], None) == "connector"
    }

    def measure(plan):
        if {p["ref"] for p in plan["placements"]} != set(fps):
            raise ValueError("EBX 摆位的器件集合发生变化")
        w, h = plan["boardMil"]
        check = pcb.check_pcb(pcb.pads_from_plan(fps, plan), (w, h), spec, plan)
        area = w * h / pcb.MIL**2
        length = check["ratsnestMm"]
        return check["ok"], (area + length, area, length)

    valid, initial = measure(base)
    winner, score = base, initial if valid else None
    edges = tuple(free.values())
    shortlist = []
    for combo in islice(dict.fromkeys(alternatives(edges)), 16 if edges else 0):
        if combo == edges:
            continue
        chosen = {r: {"edge": e} for r, e in zip(free, combo)}
        trial = replace(spec, pcb_placement={**hints, **chosen})
        try:
            rough = once(trial, fps, board_mil, direction, compact_pass=False)
        except SpecError:
            continue
        ok, rank = measure(rough)
        shortlist.append((not ok, rank, combo, trial))
    count = int(valid)
    for _, _, combo, trial in sorted(shortlist)[:3]:
        try:
            plan = once(trial, fps, board_mil, direction)
        except SpecError:
            continue
        ok, rank = measure(plan)
        if not ok:
            continue
        count += 1
        if score is None or rank < score:
            winner, score = plan, rank
    if score is None:
        raise SpecError(["自动板框没有通过布局检查的候选，请检查接口、器件间距和出线空间"])
    trimmed = trim_frame(spec, fps, winner)
    if trimmed is not winner:
        ok, rank = measure(trimmed)
        if ok and rank < score:
            winner, score = trimmed, rank
    winner["notes"].append(
        f"EBX 紧凑布局：{count} 个合格候选，保留 {spec.board_margin:g} mm 留边，"
        f"面积 {initial[1]:.2f} → {score[1]:.2f} mm²，飞线 {initial[2]:.2f} → {score[2]:.2f} mm。"
        "实际插拔、布通和 DRC 待核。"
    )
    return winner
