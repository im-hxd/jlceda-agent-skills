"""Bounded octilinear A* for additive routing. All units are editor mil."""

from collections import defaultdict
from heapq import heappop, heappush
from math import ceil, floor, hypot, sqrt
from time import monotonic

from .layers import check, number, rect

DIR = [(1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, 1), (-1, -1), (1, -1)]


def distance(x, y, item):
    _, _, a, b, c, d, r, kind = item
    if kind == "line":
        u, v = c - a, d - b
        t = max(0, min(1, ((x - a) * u + (y - b) * v) / (u * u + v * v or 1)))
        return hypot(x - a - t * u, y - b - t * v) - r
    return hypot(max(a - x, 0, x - c), max(b - y, 0, y - d)) - r


class Grid:
    def __init__(self, data, job, stack):
        self.job = job
        self.step = number(job["grid"], "grid")
        self.gap = number(job["clearance"], "clearance")
        self.edge = number(job["edge"], "edge")
        self.hole, self.dia = (number(x, "via") for x in job["via"])
        a, b, c, d = rect(data["outline"])
        if self.step < 0.1 or self.dia > min(c - a, d - b):
            raise ValueError("网格过细或孔径超出板框")
        if self.hole >= self.dia:
            raise ValueError("过孔外径须大于孔径")
        self.bounds = (a, b, c, d)
        self.layers = [l for l, r in stack.items() if r in ("TOP", "BOTTOM", "SIGNAL")]
        self.index = defaultdict(list)
        self.pads = {}
        self.lines, self.vias = [], []
        self.visits = 0
        self.start = monotonic()
        self.deadline = self.start + number(job.get("seconds", 30), "seconds")
        self.limit = number(job.get("nodes", 150000), "nodes")
        for ref, part in data["pads"].items():
            for p in part["pads"]:
                x, y = p["x"], p["y"]
                w, h = number(p["w"], "pad"), number(p["h"], "pad")
                angle = number(p.get("rot", 0), "rot", False)
                turns = round(angle / 90)
                # Editor degree conversions introduce ulp-scale noise around quadrant turns.
                if abs(angle - 90 * turns) > 1e-7:
                    w = h = hypot(w, h)
                elif turns % 2:
                    w, h = h, w
                self.add(p.get("net"), p["layer"], x - w / 2, y - h / 2, x + w / 2, y + h / 2, 0, "pad")
                key = ref + "." + str(p["num"])
                self.pads[key] = (p, x, y, w, h) if key not in self.pads else None
        for q in data["lines"]:
            self.add(q["net"], q["layer"], q["x0"], q["y0"], q["x1"], q["y1"], q["width"] / 2, "line")
        for q in data["vias"]:
            if q.get("type", 0) != 0:
                raise ValueError("暂不支持盲埋孔")
            self.add(q["net"], 12, q["x"], q["y"], q["x"], q["y"], q["d"] / 2, "via")
        for q in job.get("keepouts", []):
            self.add(None, 12, *rect(q), 0, "keepout")

    def add(self, net, layer, a, b, c, d, r, kind):
        obj = (net, layer, a, b, c, d, r, kind)
        for cell in self.cells(min(a, c) - r, min(b, d) - r, max(a, c) + r, max(b, d) + r):
            self.index[cell].append(obj)

    @staticmethod
    def cells(a, b, c, d):
        for i in range(floor(a / 64), floor(c / 64) + 1):
            for j in range(floor(b / 64), floor(d / 64) + 1):
                yield i, j

    def clear(self, net, l, x, y, r):
        a, b, c, d = self.bounds
        if min(x - a, y - b, c - x, d - y) < r + self.edge:
            return False
        gap = r + self.gap
        for cell in self.cells(x - gap, y - gap, x + gap, y + gap):
            for obj in self.index[cell]:
                n, z, *_, kind = obj
                if l != 12 and z not in (12, l):
                    continue
                if n == net and (l != 12 or kind == "line"):
                    continue
                if distance(x, y, obj) < gap:
                    return False
        return True

    def route(self, link, zones):
        net = link["net"]
        width = number(link["width"], "width")
        if not net:
            raise ValueError("无网络")
        pitch = self.step
        layers = (
            self.layers
            if "L" not in link
            else [self.order[i - 1] for i in link["L"] if type(i) == int and 1 <= i <= len(self.order)]
        )
        if "L" not in link:
            layers = [1, 2]  # Inner signal layers require a deliberate choice.
        if (
            not layers
            or not set(layers) <= set(self.layers)
            or ("L" in link and len(layers) != len(link["L"]))
        ):
            raise ValueError(f"{net} 指定了不可走线层")

        def pin(key):
            if not self.pads.get(key):
                raise ValueError(f"{key} 缺失或焊盘号不唯一")
            p, x, y, w, h = self.pads[key]
            if p.get("net") != net or p["layer"] not in [12, *layers] or min(w, h) < pitch:
                raise ValueError(f"{key} 网名、层或网格不适用")
            return [(round(x / pitch), round(y / pitch), l) for l in layers if p["layer"] in (12, l)]

        src = pin(link["from"])
        plane = link.get("plane")
        if plane is None:
            dst = set(pin(link["to"]))
            tx, ty, _ = next(iter(dst))
        else:
            if "to" in link or type(plane) != int or not 1 <= plane <= len(self.order):
                raise ValueError("平面连接需指定唯一物理层")
            regions = [
                q["rect"] for q in zones if q["net"] == net and q["layer"] == self.order[plane - 1]
            ]
            if not regions:
                raise ValueError(f"{net} 不在 L{plane}")
        # Cover the complete segment between samples, including diagonal midpoints.
        margin = width / 2 + pitch / sqrt(2)
        cache = {}

        def ok(pt):
            if pt not in cache:
                i, j, l = pt
                cache[pt] = self.clear(net, l, i * pitch, j * pitch, self.dia / 2 if l == 12 else margin)
            return cache[pt]

        prev, dist, heap = {}, {}, []

        def offer(pt, parent, cost):
            if cost >= dist.get(pt, float("inf")) or not ok(pt):
                return
            i, j, l = pt
            if plane is None:
                dx, dy = abs(i - tx), abs(j - ty)
                h = 10 * max(dx, dy) + 4 * min(dx, dy)
            else:
                h = 0
            prev[pt], dist[pt] = parent, cost
            heappush(heap, (cost + h, cost, pt))

        for pt in src:
            offer(pt, None, 0)
        while heap:
            _, cost, pt = heappop(heap)
            if cost != dist[pt]:
                continue
            self.visits += 1
            if self.visits > self.limit or monotonic() > self.deadline:
                raise ValueError(f"{net} 已达搜索上限，保留已规划路径，请局部调整")
            i, j, l = pt
            x, y = i * pitch, j * pitch
            if plane is None:
                if pt in dst:
                    break
            elif any(min(x - a, y - b, c - x, d - y) > self.dia / 2 for a, b, c, d in regions) and ok(
                (i, j, 12)
            ):
                break
            last = prev[pt]
            for u, v in DIR:
                turn = last and last != (i - u, j - v, l)
                offer((i + u, j + v, l), pt, cost + (14 if u * v else 10) + (12 if turn else 0))
            if plane is None and len(layers) > 1 and ok((i, j, 12)):
                for z in layers:
                    if z != l:
                        offer((i, j, z), pt, cost + ceil(900 / pitch))
        else:
            raise ValueError(f"{net} 无可行路径，请调整出口、网格或元件位置")
        path = []
        while pt is not None:
            path.append(pt)
            pt = prev[pt]
        path.reverse()
        if plane is not None:
            path.append((*path[-1][:2], 12))
        if len(path) < 2:
            raise ValueError(f"{net} 两端重合")
        anchor = 0
        for k in range(1, len(path)):
            i, j, l = path[anchor]
            I, J, L = path[k]
            if L != l:
                if not self.clear(net, 12, I * pitch, J * pitch, self.dia / 2):
                    raise ValueError(f"{net} 换层孔间距不足")
                self.vias.append([net, I * pitch, J * pitch, self.hole, self.dia])
                self.add(net, 12, I * pitch, J * pitch, I * pitch, J * pitch, self.dia / 2, "via")
            elif k + 1 < len(path) and all(
                a + c == 2 * b for a, b, c in zip(path[k - 1], path[k], path[k + 1])
            ):
                continue
            else:
                line = [net, l, i * pitch, j * pitch, I * pitch, J * pitch, width]
                self.lines.append(line)
                self.add(*line[:-1], width / 2, "line")
            anchor = k


def links_for(job, grid):
    """Expand named branches only. Never assume permission to route every board net."""
    result = []
    for link in job["links"]:
        if "pins" not in link:
            result.append(link)
            continue
        if "to" in link or "from" in link:
            raise ValueError("pins 与 from/to 不能混用")
        spec = dict(link)
        pins = spec.pop("pins")
        if not isinstance(pins, list) or not pins or len(set(pins)) != len(pins):
            raise ValueError("pins 需要一组互异的焊盘")
        if "plane" in spec:
            result.extend({**spec, "from": p} for p in pins)
            continue
        if len(pins) < 2 or any(not grid.pads.get(p) for p in pins):
            raise ValueError("树形连接需要至少两个有效焊盘")

        def cost(a, b):
            _, x, y, *_ = grid.pads[a]
            _, X, Y, *_ = grid.pads[b]
            return hypot(x - X, y - Y), a, b

        tree, todo = [pins[0]], set(pins[1:])
        while todo:
            _, a, b = min(cost(u, v) for u in tree for v in todo)
            result.append({**spec, "from": a, "to": b})
            tree.append(b)
            todo.remove(b)
    return result


def propose(data, job):
    stack, zones, errors = check(data, job, False)
    if errors:
        raise ValueError(" / ".join(errors))
    if any(q.get("layer") not in (*stack, 12) for c in data["pads"].values() for q in c["pads"]):
        raise ValueError("未知焊盘层")
    if (data.get("arcNets") or data.get("regions") or data.get("otherCopper")) and not job.get(
        "keepouts"
    ):
        raise ValueError("有额外图元，请用 keepouts 覆盖禁区、弧线和填充铜")
    # Avoid duplicating existing pours. Require an explicit review of partial zones.
    present = {(p["layer"], p["net"]) for p in data.get("pours", []) + data["fills"]}
    additions = [p for p in zones if (p["layer"], p["net"]) not in present]
    if any(q["layer"] == z["layer"] for q in additions for z in data.get("pours", [])):
        raise ValueError("已有覆铜的层不能直接叠加新区，请先核实同层边界与优先级")
    g = Grid(data, job, stack)
    g.order = list(stack)
    done = []
    tasks = links_for(job, g)
    for link in tasks:
        nl, nv = len(g.lines), len(g.vias)
        try:
            g.route(link, zones)
        except ValueError as exc:
            del g.lines[nl:]
            del g.vias[nv:]
            errors.append(str(exc))
            break
        done.append(link)
    return dict(
        job=job,
        board=data.get("meta"),
        lines=g.lines,
        vias=g.vias,
        pours=additions,
        completed=done,
        remaining=tasks[len(done) :],
        errors=errors,
        nodes=g.visits,
    )
