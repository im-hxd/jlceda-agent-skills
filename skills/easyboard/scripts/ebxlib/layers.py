"""Explicit physical layer contracts. Never infer PWR from layer count."""

from math import isfinite


def number(x, label, positive=True):
    if type(x) not in (int, float) or not isfinite(x) or (positive and x <= 0):
        raise ValueError(f"{label} 数值无效")
    return x


def rect(values):
    a, b, c, d = (number(x, "rect", False) for x in values)
    if c <= a or d <= b:
        raise ValueError("矩形坐标顺序应为 xmin,ymin,xmax,ymax")
    return [a, b, c, d]


def layers(data, job):
    copper = data["copper"]
    order = [
        q["layerId"]
        for q in sorted(
            (v for v in data["physicalStackup"]["layers"] if v.get("layerId") in copper),
            key=lambda v: v["zIndex"],
        )
    ]
    roles = job["layers"]
    if (
        len(order) != len(roles)
        or len(set(order)) != len(copper)
        or set(order) != set(copper)
        or len(roles) not in (2, 4, 6, 8)
        or order[0] != 1
        or order[-1] != 2
        or roles[0] != "TOP"
        or roles[-1] != "BOTTOM"
        or any(r not in ("GND", "PWR", "SIGNAL") for r in roles[1:-1])
    ):
        raise ValueError(f"物理铜层 {order} 与设计 {roles} 不符")
    return dict(zip(order, roles))


def planes(data, job, stack):
    limits = rect(data["outline"])
    clearance = number(job["clearance"], "clearance")
    edge = number(job["edge"], "edge")
    default = [x + (edge if i < 2 else -edge) for i, x in enumerate(limits)]
    ground = job.get("ground", "GND")
    valid = {p["net"] for c in data["pads"].values() for p in c["pads"] if p["net"]}
    zones = []
    for zone in job.get("planes", []):
        i = zone["L"]
        if type(i) != int or not 1 <= i <= len(stack):
            raise ValueError("L 必须使用从 1 起的物理层序号")
        layer = list(stack)[i - 1]
        role, net = stack[layer], zone["net"]
        if (
            net not in valid
            or (role == "GND" and net != ground)
            or (role == "PWR" and (net == ground or net not in job["powerNets"]))
        ):
            raise ValueError(f"L{i} {role} 不接受网络 {net}")
        a, b, c, d = rect(zone.get("rect", default))
        if a < default[0] or b < default[1] or c > default[2] or d > default[3]:
            raise ValueError(f"L{i} 覆铜越界")
        for item in zones:
            x, y, X, Y = item["rect"]
            if item["layer"] == layer and max(a - X, b - Y, x - c, y - d) < clearance:
                raise ValueError(f"L{i} 分区重叠或间隔不足")
        zones.append(dict(layer=layer, net=net, rect=[a, b, c, d]))
    for layer, role in stack.items():
        if role in ("GND", "PWR") and not any(z["layer"] == layer for z in zones):
            raise ValueError(f"{role} 层未指定实际覆铜网络")
    return zones


def check(data, job, final=True):
    stack = layers(data, job)
    zones = planes(data, job, stack)
    errors = []
    actual = {(v["layer"], v["net"]) for v in data["fills"] if v.get("polygon")}
    defined = {(v["layer"], v["net"]) for v in data.get("pours", [])}
    for i, (layer, role) in enumerate(stack.items(), 1):
        expect = {q["net"] for q in zones if q["layer"] == layer}
        have = {n for l, n in actual if l == layer}
        declared = {n for l, n in defined if l == layer}
        if role in ("GND", "PWR"):
            if (have | declared) - expect:
                errors.append(f"L{i} {role} 存在非目标覆铜 {sorted((have | declared) - expect)}")
            if any(q["layer"] == layer for q in data["lines"] + data.get("arcs", [])):
                errors.append(f"L{i} 专用平面有走线或圆弧")
        if final and expect - have:
            errors.append(f"L{i} 缺少实际填铜 {sorted(expect - have)}")
    return stack, zones, errors
