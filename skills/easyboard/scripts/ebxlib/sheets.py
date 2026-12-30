"""Plan from the installed EasyBoard symbol geometry, without modifying its files."""

from math import ceil, floor
from unicodedata import east_asian_width

from easyboard.design import sch_draw as sch
from easyboard.design.sch_layout import SHEETS, rotate_geom


def span(text):
    return 5 + sum(10 if east_asian_width(c) in "WF" else 6 for c in text)


def box(x, y, X, Y):
    return min(x, X), min(y, Y), max(x, X), max(y, Y)


def hit(a, b):
    return all(a[i] < b[i + 2] and b[i] < a[i + 2] for i in (0, 1))


def terminal(d, pin, net, owner):
    """Try alternate stub lengths and flag rotations. Text may start at the midpoint."""
    x, y, side = pin
    dx, dy = sch.OUT[side]
    kind = "Ground" if sch.is_ground(net) else "Power" if sch.is_power(net) else None
    size = span(net)
    normal = {"top": "up", "bottom": "down"}.get(side, side)
    for length in range(20, max(260, size * 2 + 150), 10):
        X, Y = x + dx * length, y + dy * length
        path = box(x, y, X, Y)
        wire = (path[0] - 0.6, path[1] - 0.6, path[2] + 0.6, path[3] + 0.6)
        if kind:
            dirs = list(
                dict.fromkeys(([("down" if kind == "Ground" else "up"), normal] if dx else [normal]))
            )
            candidates = [(sch.flag_rect(kind, X, Y, direction, net), direction) for direction in dirs]
        else:
            m, n = (x + X) / 2, (y + Y) / 2
            # Reserve both centered and left-aligned variants of the EDA label.
            label = (m - size / 2, y + 1, m + size, y + 9) if dx else (x - 9, n - size, x + 9, n + size)
            candidates = [(label, None)]
        for rect, direction in candidates:
            if any(
                hit((rect[0] - 0.5, rect[1] - 0.5, rect[2] + 0.5, rect[3] + 0.5), o)
                or (o[4] != owner.rsplit(".", 1)[0] and hit(wire, o))
                for o in d.rects
            ):
                continue
            w = {"line": [[x, y], [X, Y]]}
            if kind:
                d.flags.append(
                    dict(type=kind, net=net, x=X, y=Y, rotation=sch.FLAG_ROT[kind][direction])
                )
            else:
                w["net"] = net
            d.wires.append(w)
            d.rects.extend([(*wire, owner), (*rect, owner)])
            return
    raise ValueError(f"{d.name} {owner} {net} 无安全标注空间，请拆开支路或调整引脚方向")


def clusters(spec, geom, refs, title, owners):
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
            (key, pin, net) for key, (pin, net) in pins.items() if key[0] in group and key not in linked
        ]
        # Place dense signal labels before choosing the power symbols' offsets.
        todo.sort(key=lambda t: (sch.is_ground(t[2]) or sch.is_power(t[2]), t[1][1], t[1][0]))
        for (r, num), pin, net in todo:
            terminal(d, pin, net, r + "." + num)
        yield d


def options(title, items, W, H):
    """Try alternative row widths for the same unbroken functional zone."""
    cells = []
    for d in items:
        a, b, c, e = d.bounds()
        x, y = floor(a / 10) * 10, ceil(e / 10) * 10
        cells.append((d, x, y, ceil((c - x) / 10) * 10, ceil((y - b) / 10) * 10))
    variants = {}
    for cap in range(W - 30, 0, -20):
        x = y = row = 0
        group = []
        width = max(50 + span(title), 0)
        for d, left, top, w, h in cells:
            if w > cap:
                break
            if x and x + w > cap:
                x, y, row = 0, y + row + 20, 0
            group.append((d, x + 20 - left, -y - 40 - top))
            width = max(width, x + w + 40)
            x += w + 20
            row = max(row, h)
        else:
            height = y + row + 60
            if width <= W and height <= H:
                variants[width, height] = group
    if not variants:
        raise ValueError(f"{title} 超过可用区域 {W} × {H}，需按功能拆分，禁止自动放大纸型")
    best_h = H + 1
    for (w, h), parts in sorted(variants.items()):
        if h < best_h:
            best_h = h
            yield w, h, parts


def pack(choices, W, H, separate):
    # Beam search over row breaks, zone shapes and page breaks, retaining block order.
    states = [(1, 0, 0, 0, [])]
    for variants in choices:
        found = {}
        for page, x, y, row, path in states:
            starts = [(page, x, y, row)] if not (separate and path) else []
            if path:
                starts.append((page + 1, 0, 0, 0))
                if not separate:
                    starts.append((page, 0, y + row + 20, 0))
            for p, X, Y, rh in starts:
                for w, h, group in variants:
                    if X + w <= W and Y + h <= H:
                        key = (p, X + w + 20, Y, max(rh, h))
                        found.setdefault(key, path + [(p, X, Y, w, h, group)])
        states = [
            (*k, found[k]) for k in sorted(found, key=lambda k: (k[0], k[2] + k[3], k[1], k[2]))[:192]
        ]
    if not choices:
        raise ValueError("无分区")
    return states[0][-1]


def plan(spec, geom, mode="zones", blocks=None):
    if mode not in ("zones", "pages"):
        raise ValueError("仅支持自动排版")
    sheet = "A4" if spec.sheet_size == "auto" else spec.sheet_size
    W, H = SHEETS[sheet]
    W, H = (W - 50) // 10 * 10, (H - 235) // 10 * 10
    blocks = [(n, rs) for n, rs in (blocks or spec.blocks or sch.infer_blocks(spec, geom)) if rs]
    owners = {r: n for n, rs in blocks for r in rs}
    if sorted(r for n, rs in blocks for r in rs) != sorted(geom):
        raise ValueError("功能块遗漏或重复器件")
    choices = [list(options(n, list(clusters(spec, geom, rs, n, owners)), W, H)) for n, rs in blocks]
    pages = []
    for (title, _), (idx, x, y, w, h, parts) in zip(blocks, pack(choices, W, H, mode == "pages")):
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
        pg = pages[-1]
        x, y = x + 30, 210 + H - y
        pg["zones"].append(dict(title=title, x=x, y=y - h, width=w, height=h, titleAt=[x + 10, y - 10]))
        for d, dx, dy in parts:
            X, Y = x + dx, y + dy
            for ref, q in d.parts.items():
                pg["parts"].append(dict(ref=ref, x=q["x"] + X, y=q["y"] + Y, rotation=q["rotation"]))
            for q in d.wires:
                pg["wires"].append({**q, "line": [[a + X, b + Y] for a, b in q["line"]]})
            for q in d.flags:
                pg["flags"].append({**q, "x": q["x"] + X, "y": q["y"] + Y})
            pg["rects"].extend(
                [a + X, b + Y, c + X, e + Y, title + ":" + r] for a, b, c, e, r in d.rects
            )
    for pg in pages:
        pg["metrics"] = sch.readability(pg, spec, geom)
    return dict(mode=mode, pages=pages, blocks=blocks)
