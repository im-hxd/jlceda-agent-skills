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


def candidates(pin, net):
    """Keep signal labels straight. Fan out flags with a single orthogonal bend."""
    x, y, side = pin
    dx, dy = sch.OUT[side]
    kind = "Ground" if sch.is_ground(net) else "Power" if sch.is_power(net) else None
    normal = {"top": "up", "bottom": "down"}.get(side, side)
    size = span(net)
    if not kind:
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


def terminals(d, todo):
    # Reserve the first two grid steps of every exit. Solve signals first, then
    # neighbouring flags jointly. Try the alternate sweep before giving up.
    groups = {}
    for (ref, num), pin, net in todo:
        key = (sch.is_ground(net) or sch.is_power(net), ref, pin[2])
        groups.setdefault(key, []).append((pin, net, ref + "." + num))
    pending = {}
    for pin, _, owner in (item for group in groups.values() for item in group):
        x, y, side = pin
        dx, dy = sch.OUT[side]
        pending[owner] = (*wire_box((x, y), (x + 20 * dx, y + 20 * dy)), owner)

    for key in sorted(groups):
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
                    fan(pin, net, directions[owner]) if directions else candidates(pin, net)
                )
                while True:
                    for path, rect, flag in choices:
                        trials += 1
                        if trials > 6000:
                            return None
                        wires = [wire_box(a, b) for a, b in zip(path, path[1:])]
                        area = (rect[0] - 0.5, rect[1] - 0.5, rect[2] + 0.5, rect[3] + 0.5)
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


def options(title, items, W, H, compact=False, style=None):
    """Try alternative row widths for the same unbroken functional zone."""
    cells = []
    for d in items:
        a, b, c, e = d.bounds()
        x, y = floor(a / 10) * 10, ceil(e / 10) * 10
        cells.append((d, x, y, ceil((c - x) / 10) * 10, ceil((y - b) / 10) * 10))
    gap = 10 if compact else 20
    minimum = zone_style.min_width(style) if style else 50 + span(title)
    variants = {}
    for cap in range(W - 40, 0, -10):
        x = y = row = 0
        group = []
        width = ceil(minimum / 10) * 10
        for d, left, top, w, h in cells:
            if w > cap:
                break
            if x and x + w > cap:
                x, y, row = 0, y + row + gap, 0
            group.append((d, x + 20 - left, -y - 40 - top))
            width = max(width, x + w + 40)
            x += w + gap
            row = max(row, h)
        else:
            height = y + row + 40 + gap + (zone_style.footer(style, width) if style else 0)
            if width <= W and height <= H:
                variants[width, height] = group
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


def plan(spec, geom, mode="zones", blocks=None, *, source=None, devices=None):
    if mode not in ("zones", "pages"):
        raise ValueError("仅支持自动排版")
    sheet = "A4" if spec.sheet_size == "auto" else spec.sheet_size
    W, H = SHEETS[sheet]
    W, H = (W - 50) // 10 * 10, (H - 235) // 10 * 10
    blocks = [(n, rs) for n, rs in (blocks or spec.blocks or sch.infer_blocks(spec, geom)) if rs]
    owners = {r: n for n, rs in blocks for r in rs}
    if sorted(r for n, rs in blocks for r in rs) != sorted(geom):
        raise ValueError("功能块遗漏或重复器件")
    choices = []
    styles = list(zone_style.metadata(spec, blocks, source, devices))
    for (n, rs), style in zip(blocks, styles):
        variants = {}
        failure = None
        for rotate in (False, True):
            if rotate and not any(r.startswith("C") for r in rs):
                continue
            try:
                items = list(clusters(spec, geom, rs, n, owners, rotate))
                for w, h, parts in options(n, items, W, H, True, style):
                    variants.setdefault((w, h), parts)
            except ValueError as exc:
                failure = exc
        if not variants:
            raise failure
        choices.append(
            [
                (w, h, parts)
                for (w, h), parts in sorted(variants.items())
                if not any(a <= w and b <= h and (a, b) != (w, h) for a, b in variants)
            ]
        )
    pages = []
    for (title, _), style, (idx, x, y, w, h, parts) in zip(
        blocks, styles, pack(choices, W, H, mode == "pages")
    ):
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
        pg["metrics"] = sch.readability(pg, spec, geom)
    maximum = ((source or {}).get("schematic") or {}).get("maxPages")
    if maximum is not None and (type(maximum) is not int or maximum < 1 or len(pages) > maximum):
        raise ValueError(
            f"当前方案 {len(pages)} 页，核对正整数 maxPages={maximum}，先调整分区或引出，不能缩字硬塞"
        )
    for pg in pages:
        used = sum(z["width"] * z["height"] for z in pg["zones"])
        pg["metrics"]["zoneFill"] = round(used / (W * H + max(0, W - 720) * 180), 3)
    return dict(mode=mode, pages=pages, blocks=blocks)
