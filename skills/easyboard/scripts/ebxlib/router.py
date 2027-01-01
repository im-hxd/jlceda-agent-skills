"""Bounded octilinear A* for additive routing. All units are editor mil."""

from collections import Counter, defaultdict
from heapq import heappop, heappush
from math import ceil, floor, hypot, sqrt
from time import monotonic

from .layers import check, number, rect, physical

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
        # Extra class spacings are lower bounds, never relax the base clearance.
        rules = job.get("rulesMil", {})
        if not isinstance(rules, dict) or rules.keys() - {
            "tracePad",
            "traceTrace",
            "viaPad",
            "viaTrace",
            "viaVia",
        }:
            raise ValueError("rulesMil 仅支持 tracePad、traceTrace、viaPad、viaTrace、viaVia")

        def gap(key):
            return max(self.gap, number(rules.get(key, self.gap), key))

        self.gaps = {
            False: {"line": gap("traceTrace"), "pad": gap("tracePad"), "via": gap("viaTrace")},
            True: {"line": gap("viaTrace"), "pad": gap("viaPad"), "via": gap("viaVia")},
        }
        self.max_gap = {k: max(v.values()) for k, v in self.gaps.items()}
        self.edge = number(job["edge"], "edge")
        self.hole, self.dia = (number(x, "via") for x in job["via"])
        a, b, c, d = rect(data["outline"])
        if self.step < 0.1 or self.dia > min(c - a, d - b):
            raise ValueError("网格过细或孔径超出板框")
        if self.hole >= self.dia:
            raise ValueError("过孔外径须大于孔径")
        self.ring = number(job.get("minAnnularMil", 0), "minAnnularMil", False)
        if self.ring < 0 or (self.dia - self.hole) / 2 < self.ring:
            raise ValueError("工单孔环不足")
        self.blocked = Counter()
        self.order = list(stack)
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
                self.add(
                    p.get("net"), p["layer"], x - w / 2, y - h / 2, x + w / 2, y + h / 2, 0, "pad"
                )
                key = ref + "." + str(p["num"])
                self.pads[key] = (p, x, y, w, h) if key not in self.pads else None
        for q in data["lines"]:
            self.add(
                q["net"], q["layer"], q["x0"], q["y0"], q["x1"], q["y1"], q["width"] / 2, "line"
            )
        for q in data["vias"]:
            if q.get("type") != 0:
                raise ValueError("暂不支持盲埋孔")
            if (
                "hole" not in q
                or number(q["hole"], "钻径") >= number(q["d"], "孔外径")
                or (q["d"] - q["hole"]) / 2 < self.ring
            ):
                raise ValueError("已有过孔钻径缺失或孔环不足，请重新 snapshot")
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
            self.blocked["board edge"] += 1
            return False
        is_via = l == 12
        gap = r + self.max_gap[is_via]
        for cell in self.cells(x - gap, y - gap, x + gap, y + gap):
            for obj in self.index[cell]:
                n, z, *_, kind = obj
                if l != 12 and z not in (12, l):
                    continue
                if n == net and (l != 12 or kind == "line"):
                    continue
                if distance(x, y, obj) < r + self.gaps[is_via].get(kind, self.gap):
                    self.blocked[f"{kind} {n} @ {obj[2]:g},{obj[3]:g} layerId={z}"] += 1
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
            else [
                self.order[i - 1] for i in link["L"] if type(i) == int and 1 <= i <= len(self.order)
            ]
        )
        if "L" not in link:
            layers = [
                self.order[0],
                self.order[-1],
            ]  # Inner signal layers require a deliberate choice.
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
            return [
                (round(x / pitch), round(y / pitch), l) for l in layers if p["layer"] in (12, l)
            ]

        if "plane" in link and "to" in link:
            raise ValueError("平面不能指定 to")
        src = pin(link["from"])
        if "waypoints" in link:
            points = link["waypoints"]
            if "plane" in link or "to" not in link or not isinstance(points, list) or not points:
                raise ValueError("waypoints 仅用于明确的点对点通道")
            dest = pin(link["to"])
            for point in points:
                if not isinstance(point, list) or len(point) != 3:
                    raise ValueError("waypoints 格式为 [[xMil,yMil,L], ...]")
                x, y, z = point
                if (
                    type(z) != int
                    or not 1 <= z <= len(self.order)
                    or self.order[z - 1] not in layers
                ):
                    raise ValueError(f"{net} 引导点层不在可走线范围")
                coords = [number(a, "引导点", False) / pitch for a in (x, y)]
                if any(abs(a - round(a)) > 1e-7 for a in coords):
                    raise ValueError(f"{net} 引导点不在当前网格")
                target = [(round(coords[0]), round(coords[1]), self.order[z - 1])]
                self._segment(net, width, layers, src, target, None, zones)
                src = target
            self._segment(net, width, layers, src, dest, None, zones)
            return
        target = None if "plane" in link else pin(link["to"])
        self._segment(net, width, layers, src, target, link.get("plane"), zones)

    def _segment(self, net, width, layers, src, target, plane, zones):
        pitch = self.step
        if plane is None:
            if not target:
                raise ValueError("缺少终点或平面")
            dst = set(target)
            tx, ty, _ = next(iter(dst))
        else:
            if target is not None or type(plane) != int or not 1 <= plane <= len(self.order):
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
                cache[pt] = self.clear(
                    net, l, i * pitch, j * pitch, self.dia / 2 if l == 12 else margin
                )
            return cache[pt]

        if plane is None and not any(ok(pt) for pt in dst):
            raise ValueError(f"{net} 终点被阻挡，先检查焊盘出口和通道")
        prev, dist, heap = {}, {}, []

        def offer(pt, parent, cost):
            if cost >= dist.get(pt, float("inf")) or not ok(pt):
                return
            i, j, l = pt
            if plane is None:
                dx, dy = abs(i - tx), abs(j - ty)
                h = 10 * max(dx, dy) + 4 * min(dx, dy)
            else:
                h = min(
                    10
                    * max(
                        0,
                        a + self.dia / 2 - i * pitch,
                        i * pitch - c + self.dia / 2,
                        b + self.dia / 2 - j * pitch,
                        j * pitch - d + self.dia / 2,
                    )
                    / pitch
                    for a, b, c, d in regions
                )
            prev[pt], dist[pt] = parent, cost
            heappush(heap, (cost + h, cost, pt))

        for pt in src:
            offer(pt, None, 0)
        while heap:
            _, cost, pt = heappop(heap)
            if cost != dist[pt]:
                continue
            if self.visits >= self.limit or monotonic() >= self.deadline:
                raise ValueError(f"{net} 已达搜索上限，保留已规划路径，请局部调整")
            self.visits += 1
            i, j, l = pt
            x, y = i * pitch, j * pitch
            if plane is None:
                if pt in dst:
                    break
            elif any(
                min(x - a, y - b, c - x, d - y) > self.dia / 2 for a, b, c, d in regions
            ) and ok((i, j, 12)):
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
        if "waypoints" in link:
            raise ValueError("指定通道请将 pins 拆成明确的 from/to")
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


def dedup(lines, existing):
    """Subtract same-net, same-width collinear intervals without modifying existing tracks."""
    spans = defaultdict(list)
    result = []
    old = [[t[k] for k in ("net", "layer", "x0", "y0", "x1", "y1", "width")] for t in existing]
    for idx, (net, l, x, y, X, Y, w) in enumerate(old + lines):
        vertical = x == X
        if not vertical and y != Y and abs(abs(X - x) - abs(Y - y)) > 1e-8:
            if idx >= len(old):
                raise ValueError("非 45° 线段")
            continue
        slope = 0 if vertical or y == Y else (1 if (Y - y) * (X - x) > 0 else -1)
        offset = x if vertical else y - slope * x
        key = net, l, w, vertical, slope, round(offset, 8)
        start, end = sorted((y, Y) if vertical else (x, X))
        todo = [(start, end)]
        if idx >= len(old):
            for left, right in spans[key]:
                todo = [
                    (p, q)
                    for a, b in todo
                    for p, q in ((a, min(b, left)), (max(a, right), b))
                    if q - p > 1e-8
                ]
            for a, b in todo:
                coords = (
                    [x, a, x, b] if vertical else [a, slope * a + offset, b, slope * b + offset]
                )
                result.append([net, l, *coords, w])
        spans[key].append((start, end))
    return result


def silk_plan(data, job, vias, errors):
    mode = job.get("silk", "preserve" if data["lines"] or data["vias"] else "auto")
    if mode not in ("auto", "preserve"):
        raise ValueError("silk 仅支持 auto 或 preserve")
    if mode == "auto" and "silk" in job and "silk" not in data:
        errors.append("丝印数据缺失，需重新 snapshot")
    if mode == "preserve" or "silk" not in data:
        return []
    from easyboard.design.silk import plan_designators, check_designators
    from copy import deepcopy

    pads = deepcopy(data["pads"])
    a, b, c, d = data["outline"]
    holes = deepcopy(data["vias"]) + [dict(x=x, y=y, d=dia) for _, x, y, _, dia in vias]
    for q in holes + [p for part in pads.values() for p in part["pads"]]:
        q["x"] -= a
        q["y"] -= b
    for ref in sorted(pads):
        attr = data["silk"].get(ref) or {}
        if attr.get("side") != 1 or attr.get("layer") != 3:
            errors.append(f"{ref} 无可确认顶面位号，需保留原丝印并单独复核")
            return []
    board = c - a, d - b
    planned = plan_designators(dict(sorted(pads.items())), holes, board)
    if planned["hidden"]:
        errors.append("位号无安全位置，禁止自动隐藏 " + str(planned["hidden"]))
    items = planned["items"]
    if {q["ref"] for q in items} != set(pads):
        errors.append("丝印计划位号不完整")
    errors.extend(check_designators(items, pads, holes, board))
    for q in items:
        q["x"] += a
        q["y"] += b
    return items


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
    tasks = links_for(job, g)
    retry = job.get("retryBlocked", False)
    if type(retry) is not bool:
        raise ValueError("retryBlocked 需要布尔值")
    g, done, remaining, diagnostics, errors = attempt(data, job, stack, zones, g, tasks)
    if retry and remaining and done and g.visits < g.limit and monotonic() < g.deadline:
        revised = remaining + done
        if revised != tasks:
            # Replan only the proposed additions, never rip up existing copper.
            trial = Grid(data, job, stack)
            trial.visits, trial.deadline = g.visits, g.deadline
            trial, ok, left, stats, issues = attempt(data, job, stack, zones, trial, revised)
            if len(left) < len(remaining):
                g, done, remaining, diagnostics, errors = trial, ok, left, stats, issues
            else:
                g.visits = trial.visits
    silk = silk_plan(data, job, g.vias, errors) if not remaining else []
    if remaining:
        errors.append(
            "离线候选未完成，禁止写入。先按 diagnostics 排查端点、障碍或预算，再调整通道或顺序。"
        )
    scope = {key for t in tasks for key in (t["from"], t.get("to")) if key}
    counts = Counter(p.get("net") for part in data["pads"].values() for p in part["pads"])
    outside = sorted(
        ref + "." + str(p["num"])
        for ref, part in data["pads"].items()
        for p in part["pads"]
        if p.get("net") and counts[p["net"]] > 1 and ref + "." + str(p["num"]) not in scope
    )
    return dict(
        job=job,
        board=data.get("meta"),
        physical=physical(data, job),
        lines=dedup(g.lines, data["lines"]),
        vias=g.vias,
        pours=additions,
        silk=silk,
        completed=done,
        remaining=remaining,
        outsideJob=outside,
        diagnostics=diagnostics,
        errors=errors,
        nodes=g.visits,
    )


def attempt(data, job, stack, zones, g, tasks):
    done, remaining, diagnostics, errors = [], [], [], []
    # All searches, including retries, share one node counter and one deadline.
    for index, link in enumerate(tasks):
        if g.visits >= g.limit or monotonic() >= g.deadline:
            remaining.extend(tasks[index:])
            errors.append(f"已达工单搜索上限，尚有 {len(tasks) - index} 条连接未尝试")
            break
        attempts = [link]
        if "to" in link and "from" in link and "plane" not in link:
            reverse = {**link, "from": link["to"], "to": link["from"]}
            if isinstance(link.get("waypoints"), list):
                reverse["waypoints"] = link["waypoints"][::-1]
            attempts.append(reverse)
        start_nodes = g.visits
        g.blocked.clear()
        for count, candidate in enumerate(attempts, 1):
            nl, nv = len(g.lines), len(g.vias)
            try:
                g.route(candidate, zones)
            except ValueError as exc:
                # Only the path materialisation phase mutates the spatial index.
                if len(g.lines) > nl or len(g.vias) > nv:
                    restored = Grid(data, job, stack)
                    restored.lines, restored.vias = g.lines[:nl], g.vias[:nv]
                    for line in restored.lines:
                        restored.add(*line[:-1], line[-1] / 2, "line")
                    for n, x, y, _, dia in restored.vias:
                        restored.add(n, 12, x, y, x, y, dia / 2, "via")
                    restored.visits, restored.deadline, restored.blocked = (
                        g.visits,
                        g.deadline,
                        g.blocked,
                    )
                    g = restored
                if count < len(attempts) and g.visits < g.limit and monotonic() < g.deadline:
                    continue
                remaining.append(link)
                errors.append(str(exc))
            else:
                done.append(link)
            break
        if count > 1 or link in remaining:
            diagnostics.append(
                dict(
                    link=link,
                    attempts=count,
                    nodes=g.visits - start_nodes,
                    blocked=[list(v) for v in g.blocked.most_common(5)],
                    resolved=link not in remaining,
                )
            )
    return g, done, remaining, diagnostics, errors
