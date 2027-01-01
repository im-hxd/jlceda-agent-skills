"""Plan from the installed EasyBoard symbol geometry, without modifying its files."""

from math import ceil, floor
from unicodedata import east_asian_width

from easyboard.design import sch_draw as sch
from . import zone_style
from easyboard.design.sch_layout import SHEETS, rotate_geom


def span(text):
    return 5 + sum(10 if east_asian_width(c) in "WF" else 6 for c in text)


def box(x, y, X, Y):
    return min(x, X), min(y, Y), max(x, X), max(y, Y)


def hit(a, b):
    return all(a[i] < b[i + 2] and b[i] < a[i + 2] for i in (0, 1))


def fan(pin, net, direction):
    """Peel a vertical bank outwards. Keep each net on one connected polyline."""
    x, y, side = pin
    dy = sch.OUT[side][1]
    size = span(net)
    for depth in range(40, 310, 20):
        Y = y + dy * depth
        length = ceil((2 * size + depth + 20) / 10) * 10
        X = x + direction * length
        # Reserve the entire horizontal leg, including both possible text anchors.
        yield [[x, y], [x, Y], [X, Y]], (min(x, X) - 1, Y - 1, max(x, X) + 1, Y + 10), None


def candidates(pin, net, named=False):
    """Keep signal labels straight. Fan out flags with a single orthogonal bend."""
    x, y, side = pin
    dx, dy = sch.OUT[side]
    kind = "Ground" if sch.is_ground(net) else "Power" if sch.is_power(net) else None
    normal = {"top": "up", "bottom": "down"}.get(side, side)
    size = span(net)
    if named or not kind:
        for length in range(20, max(260, size * 2 + 150), 10):
            X, Y = x + dx * length, y + dy * length
            m, n = (x + X) / 2, (y + Y) / 2
            label = (
                (m - size / 2, y + 1, m + size, y + 9) if dx else (x - 9, n - size, x + 9, n + size)
            )
            yield [[x, y], [X, Y]], label, None
        return

    preferred = "down" if kind == "Ground" else "up"
    for reach in range(20, max(260, size * 2 + 150), 10):
        for shift in (0, -20, 20, -30, 30, -40, 40, -60, 60):
            length = reach - abs(shift)
            if length < 20:
                continue
            X, Y = x + dx * length, y + dy * length
            path = [[x, y], [X, Y]]
            if shift:
                X, Y = X + abs(dy) * shift, Y + abs(dx) * shift
                path.append([X, Y])
            dirs = [preferred, normal] if dx else [normal]
            for direction in dirs:
                if shift and direction == preferred and dx and (shift > 0) != (preferred == "up"):
                    continue  # a backwards flag would cover its own incoming wire
                flag = dict(type=kind, net=net, x=X, y=Y, rotation=sch.FLAG_ROT[kind][direction])
                yield path, sch.flag_rect(kind, X, Y, direction, net), flag


def wire_box(a, b):
    x, y, X, Y = box(*a, *b)
    return x - 0.6, y - 0.6, X + 0.6, Y + 0.6


def dense_labels(groups):
    """Dense same-net banks use named Source wires, never mixed canvas branches."""
    names = set()
    for (power, ref, side), items in groups.items():
        if not power or side not in ("left", "right"):
            continue
        run = []
        prev = last = None
        for pin, net, owner in sorted(items, key=lambda q: q[0][1]):
            if run and (pin[0] != prev[0] or pin[1] - prev[1] != 10 or net != last):
                run = []
            run.append(owner)
            if len(run) >= 4:
                names.update(run)
            prev, last = pin, net
    return names


def terminals(d, todo):
    # Reserve every exit. Resolve vertical supply banks before nearby signal bends.
    groups = {}
    for (ref, num), pin, net in todo:
        key = (sch.is_ground(net) or sch.is_power(net), ref, pin[2])
        groups.setdefault(key, []).append((pin, net, ref + "." + num))
    pending = {}
    for pin, _, owner in (item for group in groups.values() for item in group):
        x, y, side = pin
        dx, dy = sch.OUT[side]
        pending[owner] = (*wire_box((x, y), (x + 20 * dx, y + 40 * dy)), owner)

    named = dense_labels(groups)
    for key in sorted(groups, key=lambda k: (k[2] not in ("bottom", "top") or not k[0], k)):
        if not groups[key]:
            continue
        group = sorted(groups[key], key=lambda q: (q[0][1], q[0][0]))
        obstacles = d.rects + list(pending.values())
        for _, _, owner in group:
            del pending[owner]

        def solve(order, directions=None):
            # Iterative backtracking, bounded even for large connector banks.
            stack = []
            trials = 0
            while len(stack) < len(order):
                pin, net, owner = order[len(stack)]
                choices = iter(
                    fan(pin, net, directions[owner])
                    if directions
                    else candidates(pin, net, owner in named)
                )
                while True:
                    for path, rect, flag in choices:
                        trials += 1
                        if trials > 6000:
                            return None
                        wires = [wire_box(a, b) for a, b in zip(path, path[1:])]
                        area = (rect[0] - 0.25, rect[1] - 0.25, rect[2] + 0.25, rect[3] + 0.25)
                        if any(
                            hit(area, o) or (o[4] != key[1] and any(hit(w, o) for w in wires))
                            for o in obstacles
                            if o[4] != owner
                        ):
                            continue
                        mark = len(obstacles)
                        obstacles.extend((*r, owner) for r in [*wires, rect])
                        stack.append((choices, mark, path, net, flag))
                        break
                    else:
                        if not stack:
                            return None
                        choices, mark, *_ = stack.pop()
                        del obstacles[mark:]
                        pin, net, owner = order[len(stack)]
                        continue
                    break
            return stack

        base = len(obstacles)
        strategies = []
        if not key[0] and key[2] in ("top", "bottom"):
            bank = sorted(group, key=lambda item: item[0][0])
            if any(b[0][0] - a[0][0] < 20 for a, b in zip(bank, bank[1:])):
                # The outermost pins turn first so no horizontal leg crosses a later exit.
                for split in dict.fromkeys([(len(bank) + 1) // 2, len(bank) // 2, 0, len(bank)]):
                    ways = {item[2]: (-1 if i < split else 1) for i, item in enumerate(bank)}
                    strategies.append((bank[:split] + bank[split:][::-1], ways))
        strategies.extend([(group, None), (group[::-1], None)])
        for order, directions in strategies:
            del obstacles[base:]
            result = solve(order, directions)
            if result:
                break
        if not result:
            raise ValueError(
                f"{d.name} {key[1]} {key[2]} 侧无安全标注空间，请拆开支路或调整引脚方向"
            )
        d.rects.extend(obstacles[base:])
        for _, _, path, net, flag in result:
            d.wires.append({"line": path} if flag else {"line": path, "net": net})
            if flag:
                d.flags.append(flag)


def terminal(d, pin, net, owner):
    terminals(d, [(owner.rsplit(".", 1), pin, net)])


def clusters(spec, geom, refs, title, owners, rotate_caps=False):
    from unittest.mock import patch

    for lead in (sch.CHAIN_WIRE, 120, 180):
        try:
            with patch.object(sch, "CHAIN_WIRE", lead):
                items = list(_clusters(spec, geom, refs, title, owners, rotate_caps))
        except ValueError as exc:
            if "侧无安全标注空间" not in str(exc) or lead == 180:
                raise
        else:
            yield from items
            return


def _clusters(spec, geom, refs, title, owners, rotate_caps=False):
    """Keep real local wires rigid. Rebuild one-pin stubs from authoritative pin nets."""
    planner = sch.Planner(spec, geom, refs, title, owners)
    raw = planner.plan()
    if set(raw.parts) != set(refs):
        raise ValueError(f"{title} 器件集合变化")
    pins, points = {}, {}
    links, groups = [], {r: {r} for r in refs}
    for ref, part in raw.parts.items():
        for p in rotate_geom(geom[ref], part["rotation"])["pins"]:
            num = str(p["pinNumber"])
            net = planner.pins.get(ref, {}).get(num)
            if not net:
                continue
            key = ref, num
            pos = part["x"] + p["x"], part["y"] + p["y"]
            if key in pins or pos in points:
                raise ValueError(f"{ref}.{num} 存在重复引脚或端点")
            pins[key] = (*pos, p["side"]), net
            points[pos] = key
    if set(pins) != {(r, str(k)) for r in refs for k in planner.pins.get(r, {})}:
        raise ValueError(f"{title} 符号与网表引脚不符")
    linked = set()
    flags = {(f["x"], f["y"]) for f in raw.flags}
    for w in raw.wires:
        a, b = map(tuple, (w["line"][0], w["line"][-1]))
        if w.get("net") or a in flags or b in flags:
            continue
        if a not in points or b not in points or pins[points[a]][1] != pins[points[b]][1]:
            raise ValueError(f"{title} 无法验证局部直连 {a} → {b}")
        u, v = points[a], points[b]
        if len(spec.nets[pins[u][1]]) != 2:
            raise ValueError(f"{title} 多端网络需核对")
        group = groups[u[0]] | groups[v[0]]
        for r in group:
            groups[r] = group
        linked.update((u, v))
        links.append((u[0], w))
    seen = set()
    for ref in raw.parts:
        if ref in seen:
            continue
        group = groups[ref]
        seen.update(group)
        d = sch.Draw(title)
        for r, part in raw.parts.items():
            if r not in group:
                continue
            d.parts[r] = part
            area = planner.part_rect(r, part["x"], part["y"], part["rotation"])
            d.rects.append((*area, r))
        for r, w in links:
            if r in group:
                d.wires.append(w)
                for a, b in zip(w["line"], w["line"][1:]):
                    x, y, X, Y = box(*a, *b)
                    d.rects.append((x - 0.6, y - 0.6, X + 0.6, Y + 0.6, r + ".w"))
        todo = [
            (key, pin, net)
            for key, (pin, net) in pins.items()
            if key[0] in group and key not in linked
        ]
        # Rotate only electrically independent two-pin capacitor cells.
        if rotate_caps and len(group) == 1 and ref.startswith("C") and len(todo) == 2:
            angle = (d.parts[ref]["rotation"] + 90) % 360
            pins2 = rotate_geom(geom[ref], angle)["pins"]
            if len(pins2) == 2:
                d.parts[ref] = dict(d.parts[ref], rotation=angle, x=0, y=0)
                d.rects = [(*planner.part_rect(ref, 0, 0, angle), ref)]
                todo = [
                    (
                        (ref, str(p["pinNumber"])),
                        (p["x"], p["y"], p["side"]),
                        planner.pins[ref][str(p["pinNumber"])],
                    )
                    for p in pins2
                ]
        terminals(d, todo)
        yield d


def terraces(cells, cap, gap, pad, head):
    """Preserve the main component. Fill the space beside it with aligned columns."""
    placed = []
    group = []
    for d, left, top, w, h in cells:
        candidates = []
        for x in {0, *(right + gap for _, right, _ in placed)}:
            if x + w > cap:
                continue
            y = max(
                (
                    bottom + gap
                    for start, right, bottom in placed
                    if x < right + gap and x + w + gap > start
                ),
                default=0,
            )
            candidates.append((y, x))
        if not candidates:
            return
        y, x = min(candidates)
        placed.append((x, x + w, y + h))
        group.append((d, x + pad - left, -y - head - top))
    return max(b for _, b, _ in placed) + 2 * pad, max(c for _, _, c in placed), group


def options(title, items, W, H, compact=False, style=None):
    """Try alternative row widths for the same unbroken functional zone."""
    pad, head = (10, 30) if compact else (20, 40)
    cells = []
    for d in items:
        a, b, c, e = d.bounds()
        x, y = floor((a + 1) / 10) * 10, ceil((e - 1) / 10) * 10
        cells.append((d, x, y, ceil((c - x - 1) / 10) * 10, ceil((y - b - 1) / 10) * 10))
    gap = 10 if compact else 20
    minimum = zone_style.min_width(style) if style else 50 + span(title)
    variants = {}
    for cap in range(W - 2 * pad, 0, -10):
        x = y = row = 0
        group = []
        width = ceil(minimum / 10) * 10
        for d, left, top, w, h in cells:
            if w > cap:
                break
            if x and x + w > cap:
                x, y, row = 0, y + row + gap, 0
            group.append((d, x + pad - left, -y - head - top))
            width = max(width, x + w + 2 * pad)
            x += w + gap
            row = max(row, h)
        else:
            height = y + row + head + gap + (zone_style.footer(style, width) if style else 0)
            if width <= W and height <= H:
                variants[width, height] = group
    if len(cells) >= 3:
        for ordered in [
            cells,
            sorted(cells, key=lambda c: (-c[4], -c[3])),
            sorted(cells, key=lambda c: -c[3] * c[4]),
        ]:
            for cap in range(W - 2 * pad, max(c[3] for c in cells) - 1, -10):
                width, height, group = terraces(ordered, cap, gap, pad, head)
                width = max(width, ceil(minimum / 10) * 10)
                height += head + gap + (zone_style.footer(style, width) if style else 0)
                if width <= W and height <= H:
                    variants.setdefault((width, height), group)
    if not variants:
        raise ValueError(f"{title} 超过可用区域 {W} × {H}，需按功能拆分，禁止自动放大纸型")
    best_h = H + 1
    for (w, h), parts in sorted(variants.items()):
        if h < best_h:
            best_h = h
            yield w, h, parts


def refill(choices, W, H):
    """Bounded 2-D placement. Keep block indices even if a later zone fills an earlier hole."""
    if (
        len(choices) > 32
        or sum(min(w * h for w, h, _ in v) for v in choices) > W * H + max(0, W - 720) * 180
    ):
        return
    indices = list(range(len(choices)))
    orders = [indices, sorted(indices, key=lambda i: -min(w * h for w, h, _ in choices[i]))]
    orders.extend(
        indices[:i] + [i + 1, i] + indices[i + 2 :] for i in range(min(len(indices) - 1, 12))
    )
    result = [None] * len(indices)

    def visit(k, taken):
        nonlocal budget
        if k == len(order):
            return True
        i = order[k]
        for y in sorted({0, *(b + 10 for _, _, _, b in taken)}):
            for x in sorted({0, *(a + 10 for _, _, a, _ in taken)}):
                for w, h, parts in choices[i]:
                    budget -= 1
                    if budget < 0:
                        return False
                    if x + w > W or y + h > H + (180 if x + w <= W - 720 else 0):
                        continue
                    if any(hit((x - 10, y - 10, x + w + 10, y + h + 10), b) for b in taken):
                        continue
                    result[i] = (1, x, y, w, h, parts)
                    if visit(k + 1, taken + [(x, y, x + w, y + h)]):
                        return True
        return False

    for order in orders:
        budget = 15000
        if visit(0, []):
            return result


def distribute(choices, W, H):
    """Bounded first-fit across pages, including earlier holes. Index by logical block."""
    indices = list(range(len(choices)))
    if len(indices) > 96:
        return
    for order in (indices, sorted(indices, key=lambda i: -min(w * h for w, h, _ in choices[i]))):
        sheets, result, budget = [], [None] * len(indices), 100000
        for i in order:
            for page, taken in enumerate([*sheets, []]):
                candidates = []
                for y in sorted({0, *(b + 10 for _, _, _, b in taken)}):
                    for x in sorted({0, *(a + 10 for _, _, a, _ in taken)}):
                        for w, h, parts in choices[i]:
                            budget -= 1
                            if budget < 0:
                                return
                            if x + w > W or y + h > H + (180 if x + w <= W - 720 else 0):
                                continue
                            if any(hit((x - 10, y - 10, x + w + 10, y + h + 10), r) for r in taken):
                                continue
                            candidates.append((x, y, w, h, parts))
                if not candidates:
                    continue
                x, y, w, h, parts = min(candidates, key=lambda v: (v[1] + v[3], v[0], v[2]))
                if page == len(sheets):
                    sheets.append(taken)
                taken.append((x, y, x + w, y + h))
                result[i] = (page + 1, x, y, w, h, parts)
                break
            else:
                return
        # Number sheets by first appearance, preserving block IDs and stream order.
        remap = {}
        yield [(remap.setdefault(p, len(remap) + 1), *rest) for p, *rest in result]


def pack(choices, W, H, separate):
    """Ordered skyline search. Keep the title block and a 10-unit gutter clear."""
    if not choices or any(not v for v in choices):
        raise ValueError("无可用分区")

    # X and Y are relative to the upper left of the drawing area.
    # Each step starts at the left edge or beside an earlier rectangle.
    # Nondecreasing Y preserves reading order while allowing unequal row heights.
    def search(gap):
        states = [(1, (), [])]
        for variants in choices:
            found = {}
            for page, taken, path in states:
                starts = [(page + 1, (), 0)] if path else []
                if not (separate and path):
                    starts.extend(
                        (page, taken, x) for x in sorted({0, *(r[2] + gap for r in taken)})
                    )
                for p, boxes, x in starts:
                    for w, h, group in variants:
                        if x + w > W:
                            continue
                        y = max(
                            (b + gap for a, _, c, b in boxes if x < c + gap and a < x + w + gap),
                            default=0,
                        )
                        if boxes:
                            y = max(y, boxes[-1][1])
                        # On A4 the short area left of the title is also usable.
                        limit = H + 180 if x + w <= W - 720 else H
                        if y + h > limit:
                            continue
                        new = boxes + ((x, y, x + w, y + h),)
                        found.setdefault((p, new), path + [(p, x, y, w, h, group)])

            def score(state):
                p, boxes = state
                bottom = max(b for _, _, _, b in boxes)
                return p, bottom, boxes[-1][1], max(c for _, _, c, _ in boxes)

            states = [(p, boxes, found[p, boxes]) for p, boxes in sorted(found, key=score)[:192]]
            if not states:
                raise ValueError("分区超出图框")
        return states[0][2]

    best = search(20)
    if not separate and best[-1][0] > 1:
        smaller = refill(choices, W, H) or search(10)
        if smaller[-1][0] < best[-1][0]:
            best = smaller
    if not separate and best[-1][0] > 1:
        count = best[-1][0]
        for trial in distribute(choices, W, H):
            n = max(t[0] for t in trial)
            if n < count:
                best, count = trial, n
    return best


def plan(spec, geom, mode="zones", blocks=None, *, source=None, devices=None, variant=0):
    if mode not in ("zones", "pages"):
        raise ValueError("仅支持自动排版")
    sheet = "A4" if spec.sheet_size == "auto" else spec.sheet_size
    W, H = SHEETS[sheet]
    W, H = (W - 50) // 10 * 10, (H - 235) // 10 * 10
    blocks = [(n, rs) for n, rs in (blocks or spec.blocks or sch.infer_blocks(spec, geom)) if rs]
    owners = {r: n for n, rs in blocks for r in rs}
    if sorted(r for n, rs in blocks for r in rs) != sorted(geom):
        raise ValueError("功能块遗漏或重复器件")
    sections = []
    for (title, refs), style in zip(blocks, zone_style.metadata(spec, blocks, source, devices)):
        sections.extend(
            section_options(
                spec, geom, title, refs, style, owners, W, H, mode, compact=variant != 5
            )
        )
    choices = [variants for _, _, variants in sections]
    if variant:
        # Repack the same complete functional groups. Never change nets or page policy.
        layout = alternate(choices, W, H, mode == "pages", variant)
    else:
        layout = arrange(choices, W, H, mode == "pages")
    pages = []
    for (title, style, _), (idx, x, y, w, h, parts) in zip(sections, layout):
        if idx > len(pages):
            pages.append(
                dict(
                    name=title if mode == "pages" else f"P{idx}",
                    sheetSize=sheet,
                    parts=[],
                    wires=[],
                    flags=[],
                    zones=[],
                    rects=[],
                )
            )
        pg = pages[idx - 1]
        x, y = x + 30, 210 + H - y
        pg["zones"].append(zone_style.zone(title, style, x, y, w, h))
        for d, dx, dy in parts:
            X, Y = x + dx, y + dy
            for ref, q in d.parts.items():
                pg["parts"].append(
                    dict(ref=ref, x=q["x"] + X, y=q["y"] + Y, rotation=q["rotation"])
                )
            for q in d.wires:
                pg["wires"].append({**q, "line": [[a + X, b + Y] for a, b in q["line"]]})
            for q in d.flags:
                pg["flags"].append({**q, "x": q["x"] + X, "y": q["y"] + Y})
            pg["rects"].extend(
                [a + X, b + Y, c + X, e + Y, title + ":" + r] for a, b, c, e, r in d.rects
            )
    for pg in pages:
        zone_style.validate(pg)
        check_unused(pg, spec, geom)
        pg["metrics"] = measures(pg, spec, geom)
    maximum = ((source or {}).get("schematic") or {}).get("maxPages")
    if maximum is not None and (type(maximum) is not int or maximum < 1 or len(pages) > maximum):
        raise ValueError(
            f"当前方案 {len(pages)} 页，核对正整数 maxPages={maximum}，先调整分区或引出，不能缩字硬塞"
        )
    for pg in pages:
        used = sum(z["width"] * z["height"] for z in pg["zones"])
        pg["metrics"]["zoneFill"] = round(used / (W * H + max(0, W - 720) * 180), 3)
    summary = dict(
        pageCount=len(pages),
        mode=mode,
        sections=len(sections),
        explicitPages=mode == "pages",
        areaEstimate=ceil(
            sum(min(w * h for w, h, _ in v) for v in choices) / (W * H + max(0, W - 720) * 180)
        ),
        namedSupplyPins=sum(
            1
            for pg in pages
            for w in pg["wires"]
            if w.get("net") and (sch.is_power(w["net"]) or sch.is_ground(w["net"]))
        ),
    )
    return dict(mode=mode, pages=pages, blocks=blocks, pagination=summary)


def section_options(spec, geom, title, refs, style, owners, W, H, mode, *, compact=True):
    """Allow continuation only for an oversized zone, at intact IC group boundaries."""
    variants = {}
    failure = None
    families = []
    for rotate in (False, True):
        if rotate and not any(r.startswith("C") for r in refs):
            continue
        try:
            items = list(clusters(spec, geom, refs, title, owners, rotate))
            families.append(items)
            for w, h, parts in options(title, items, W, H, compact, style):
                variants.setdefault((w, h), parts)
        except ValueError as exc:
            failure = exc
    if variants:
        best = H + 1
        choices = []
        for (w, h), parts in sorted(variants.items()):
            if h < best:
                choices.append((w, h, parts))
                best = h
        return [(title, style, choices)]
    if mode == "pages" or not families:
        raise failure

    # Respect source order, keep all direct wires, and leave passives with their IC.
    def position(d):
        return min(refs.index(r) for r in d.parts)

    for cells in families:
        cells = sorted(cells, key=position)
        cuts = [
            i for i, d in enumerate(cells) if i and any(len(geom[r]["pins"]) >= 4 for r in d.parts)
        ]
        for cut in sorted(cuts, key=lambda i: abs(2 * i - len(cells)))[:8]:
            result = []
            for j, subset in enumerate((cells[:cut], cells[cut:]), 1):
                suffix = f" ({j}/2)"
                meta = dict(
                    style, heading=style["heading"] + suffix, notes=style["notes"] if j == 1 else []
                )
                try:
                    choices = list(options(title, subset, W, H, compact, meta))
                except ValueError:
                    break
                result.append((title + suffix, meta, choices))
            if len(result) == 2:
                return result
    raise failure


def pairing(choices, W, H):
    """Exact matching of compatible two-zone pages, bounded to small block counts."""
    from functools import lru_cache

    candidates = {}
    for i, row in enumerate(choices):
        for j in range(i + 1, len(choices)):
            best = None
            for w, h, a in row:
                for u, v, b in choices[j]:
                    if w + u + 10 <= W:
                        step = (w + 10, 0)
                        mismatch = abs(h - v)
                    elif h + v + 10 <= H + (180 if u <= W - 720 else 0):
                        step = (0, h + 10)
                        mismatch = abs(w - u)
                    else:
                        continue
                    score = mismatch + abs(w * h + u * v - W * H * 0.82) / 700
                    if not best or score < best[0]:
                        best = (score, [(i, 0, 0, w, h, a), (j, *step, u, v, b)])
            if best:
                candidates[i, j] = best

    @lru_cache(None)
    def solve(left):
        if not left:
            return (0, 0), []
        i = left[0]
        w, h, parts = min(choices[i], key=lambda v: abs(v[0] - 1.65 * v[1]) + v[0] * v[1] / 1500)
        (pages, loss), tail = solve(left[1:])
        best = ((pages + 1, loss), [[(i, 0, 0, w, h, parts)], *tail])
        for j in left[1:]:
            if (i, j) not in candidates:
                continue
            score, placed = candidates[i, j]
            (pages, loss), tail = solve(tuple(k for k in left[1:] if k != j))
            cost = pages + 1, loss + score + 120 * (j - i - 1) ** 2
            if cost < best[0]:
                best = cost, [placed, *tail]
        return best

    result = [None] * len(choices)
    for p, items in enumerate(solve(tuple(range(len(choices))))[1], 1):
        for i, *rest in items:
            result[i] = (p, *rest)
    return result


def alternate(choices, W, H, separate, variant):
    """Bounded alternatives for a rejected preview, preserving source order and titles."""
    if variant == 1:
        return align(pack(choices, W, H, separate), W, H)
    if variant == 5:
        return arrange(choices, W, H, separate)
    if variant in (6, 7, 8) and not separate and 2 <= len(choices) <= 9:
        grid = grid_page(choices, W, H, 1, columns_only=variant - 5)
        if grid:
            return align(grid, W, H)
    if variant not in (2, 3, 4):
        raise ValueError("未知预排方案")
    # Try different column widths or a squat row, without clipping oversized sections.
    target = {2: (W - 20) // 2, 3: (W - 40) // 3, 4: W}[variant]
    constrained = []
    for group in choices:
        closest = min(group, key=lambda v: (abs(v[0] - target), v[1]))
        constrained.append([closest])
    return arrange(constrained, W, H, separate)


def arrange(choices, W, H, separate):
    layout = pack(choices, W, H, separate)
    if (
        not separate
        and 3 <= len(choices) <= 16
        and max(v[0] for v in layout) >= (len(choices) + 1) // 2
    ):

        def score(path):
            ids = [v[0] for v in path]
            jumps = sum(abs(a - b) for a, b in zip(ids, ids[1:]))
            return max(ids), jumps

        layout = min(layout, pairing(choices, W, H), key=score)
    if separate:
        return align(layout, W, H)
    # Rebalance adjacent functional blocks before using a distant hole on another page.
    if max(v[0] for v in layout) == 2 and 4 <= len(choices) <= 16:

        def imbalance(path):
            pages = [sum(w * h for i, _, _, w, h, _ in path if i == p) for p in (1, 2)]
            return (sum(a[0] > b[0] for a, b in zip(path, path[1:])), abs(pages[0] - pages[1]))

        cut = len(choices) // 2
        for k in sorted({cut, len(choices) - cut}):
            first, second = pack(choices[:k], W, H, False), pack(choices[k:], W, H, False)
            if all(i == 1 for i, *_ in first + second):
                trial = first + [(2, *r) for i, *r in second]
                layout = min(layout, trial, key=imbalance)
    # On a sparse sheet avoid a single, long line of tiny blocks along the top.
    if len(layout) >= 3 and max(item[0] for item in layout) == 1:
        area = sum(w * h for _, _, _, w, h, _ in layout)
        if area < W * H * 0.45:
            width = min(
                W,
                max(ceil((area * 2) ** 0.5 / 10) * 10, max(min(v[0] for v in c) for c in choices)),
            )
            trial = pack(choices, width, H, False)
            if max(item[0] for item in trial) == 1:
                layout = trial
    for p in sorted({q[0] for q in layout}):
        indices = [i for i, q in enumerate(layout) if q[0] == p]
        if not 2 <= len(indices) <= 9:
            continue
        items = [choices[i] for i in indices]
        grid = grid_page(items, W, H, p)
        if grid:
            for i, q in zip(indices, grid):
                layout[i] = q
    return align(layout, W, H)


def grid_page(choices, W, H, page, *, columns_only=None):
    """Use a regular reading grid only if the same blocks still fit the same sheet."""
    n = len(choices)
    best = None

    # Avoid breaking a bank of repeated channels over two rows when it fits.
    def signature(options):
        import re

        return sorted(re.sub(r"\d+$", "", r) for d, _, _ in options[0][2] for r in d.parts)

    patterns = [signature(options) for options in choices]
    repeated = [i for i in range(1, n) if patterns[i] and patterns[i] == patterns[i - 1]]
    for columns in range(1, min(n, 4) + 1):
        if columns_only and columns != columns_only:
            continue
        rows = ceil(n / columns)
        if rows > 4 or (rows > 1 and n % columns and n % columns < columns - 1):
            continue
        gap = 20
        for width in range((W - gap * (columns - 1)) // (10 * columns) * 10, 0, -10):
            cells = [
                min((q for q in v if q[0] <= width), key=lambda q: q[1], default=None)
                for v in choices
            ]
            if any(q is None for q in cells):
                break
            heights = [max(v[1] for v in cells[i : i + columns]) for i in range(0, n, columns)]
            total = sum(heights) + (rows - 1) * gap
            if total > H:
                break
            if any(
                width - w > max(140, w * 0.55) or heights[i // columns] - h > max(110, h * 0.65)
                for i, (w, h, _) in enumerate(cells)
            ):
                continue
            occupied = width * sum(heights) * columns
            aspect = (width * columns + gap * (columns - 1)) / total
            score = abs(aspect - 1.75) * 0.45 + occupied / (W * H) + 0.18 * (rows * columns - n)
            score += 0.8 * sum(i % columns == 0 for i in repeated)
            if best is not None and score >= best[0]:
                continue
            group = []
            for i, (w, h, parts) in enumerate(cells):
                row, col = divmod(i, columns)
                x = col * (width + gap)
                y = sum(heights[:row]) + row * gap
                adjusted = [
                    (d, X + (width - w) // 20 * 10, Y - (heights[row] - h) // 20 * 10)
                    for d, X, Y in parts
                ]
                group.append((page, x, y, width, heights[row], adjusted))
            best = (score, group)
    return best[1] if best else None


def align(layout, W, H):
    """Even out row heights where the frame can grow without shifting any neighbour."""
    result = list(layout)
    for page in sorted({q[0] for q in layout}):
        ids = [i for i, q in enumerate(layout) if q[0] == page]
        right = max(layout[i][1] + layout[i][3] for i in ids)
        bottom = max(layout[i][2] + layout[i][4] for i in ids)
        # Moving down or right is safe only above the drawing title.
        dx, dy = ((W - right) // 20 * 10, (H - bottom) // 20 * 10) if bottom <= H else (0, 0)
        for i in ids:
            p, x, y, w, h, items = layout[i]
            peers = [layout[j][4] for j in ids if layout[j][2] == y]
            target = max((v for v in peers if h <= v <= h + 60), default=h)
            if any(
                j != i and hit((x - 10, y - 10, x + w + 10, y + target + 10), (a, b, a + u, b + v))
                for j in ids
                for _, a, b, u, v, _ in [layout[j]]
            ):
                target = h
            if y + dy + target > H and x + dx + w > W - 720:
                target = h
            result[i] = (
                p,
                x + dx,
                y + dy,
                w,
                target,
                [(d, X, Y - (target - h) // 20 * 10) for d, X, Y in items],
            )
    return result


def check_unused(page, spec, geom):
    """Check unused contacts in final page coordinates, including rotated symbols."""
    used = spec.pins_by_ref()
    active = set()
    unused = []
    for part in page["parts"]:
        ref = part["ref"]
        for p in rotate_geom(geom[ref], part["rotation"])["pins"]:
            pos = part["x"] + p["x"], part["y"] + p["y"]
            num = str(p["pinNumber"])
            if used.get(ref, {}).get(num):
                active.add(pos)
            else:
                unused.append((ref, num, pos))
    if not unused:
        return
    active.update((f["x"], f["y"]) for f in page["flags"])
    segments = [(a, b) for wire in page["wires"] for a, b in zip(wire["line"], wire["line"][1:])]
    for ref, num, (x, y) in unused:
        if (x, y) in active or any(
            min(a, c) <= x <= max(a, c)
            and min(b, d) <= y <= max(b, d)
            and (x - a) * (d - b) == (y - b) * (c - a)
            for (a, b), (c, d) in segments
        ):
            raise ValueError(f"{ref}.{num} 未连接引脚与导线、旗标或已接引脚相碰")


def measures(page, spec, geom):
    """Separate actual body crossings from short pin exits inside a library bounding box."""
    metrics = sch.readability(page, spec, geom)
    pins = spec.pins_by_ref()
    count = sum(len(pins.get(p["ref"], {})) for p in page["parts"])
    metrics.update(connections=count, labelRatio=round(metrics["labels"] / max(1, count), 2))
    if not metrics["wiresThroughParts"]:
        return metrics
    exits = 0
    for part in page["parts"]:
        ref = part["ref"]
        g = geom[ref]
        if not g.get("bodyBBox"):
            continue
        body = rotate_geom(dict(fullBBox=g["bodyBBox"], pins=[]), part["rotation"])["fullBBox"]
        for pin in rotate_geom(g, part["rotation"])["pins"]:
            x, y = pin["x"], pin["y"]
            if not (body["minX"] < x < body["maxX"] and body["minY"] < y < body["maxY"]):
                continue
            net = pins.get(ref, {}).get(str(pin["pinNumber"]))
            dx, dy = sch.OUT[pin["side"]]
            for wire in page["wires"]:
                (a, b), (u, v) = wire["line"][:2]
                if (
                    not net
                    or wire.get("net", net) != net
                    or (a, b) != (part["x"] + x, part["y"] + y)
                ):
                    continue
                length = (u - a) * dx + (v - b) * dy
                if length <= 10 or (u - a, v - b) != (dx * length, dy * length):
                    continue
                if (
                    dx
                    and 0 < max(dx * (body[k] - x) for k in ("minX", "maxX")) <= 10
                    or dy
                    and 0 < max(dy * (body[k] - y) for k in ("minY", "maxY")) <= 10
                ):
                    exits += 1
    metrics["pinExitsInsideBounds"] = exits
    metrics["wiresThroughParts"] -= exits
    return metrics
