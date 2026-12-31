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


def physical(data, job):
    """Editor dimensions are mil. Compare laminate + copper, excluding masks."""
    raw = sorted(data["physicalStackup"]["layers"], key=lambda v: v["zIndex"])
    rows = [q for q in raw if q["layerId"] in data["copper"] or q.get("layerType") == "SUBSTRATE"]
    target = job.get("stackup")
    if isinstance(target, str):
        from easyboard.fab import profile

        model = profile(len(data["copper"])).get("stackups", {}).get(target)
        if not model:
            raise ValueError(f"未知板厂叠层型号 {target}")
        target = dict(
            model=target,
            thicknessMm=model["thicknessMm"],
            layers=[dict(thicknessMm=t) for name, t in model["layers"]],
        )
    if "stackup" in job and not target:
        raise ValueError("stackup 不能为空")
    if target is None:
        target = {}
    if not isinstance(target, dict) or set(target) - {"model", "layers", "thicknessMm"}:
        raise ValueError("stackup 需用板厂型号或明确的层参数")
    expected = target.get("layers")
    if target.get("model") and not isinstance(job.get("stackup"), str):
        raise ValueError("板厂型号请直接填写 stackup 字符串，禁止用自定义参数冒充")
    errors, warnings, actual = [], [], []
    if expected is not None and (
        not isinstance(expected, list) or not expected or not all(isinstance(q, dict) for q in expected)
    ):
        raise ValueError("stackup.layers 必须为非空参数数组")
    if not expected:
        warnings.append("未指定逐层目标，铜厚、介质及板厂型号待核")
    elif len(rows) != len(expected):
        errors.append(f"物理叠层应为 {len(expected)} 项，实际 {len(rows)} 项")
    if len(set(q["zIndex"] for q in rows)) != len(rows):
        # JLCEDA Pro 4.1.128 can report Dielectric1 and Inner1 at 1001.
        # Resolve only that observed tie, on a copy, without renumbering the snapshot.
        ordered = sorted(rows, key=lambda q: (q["zIndex"], q["layerId"] in data["copper"]))
        if (
            sorted(data["copper"]) == [1, 2, 15, 16]
            and [r["layerId"] for r in ordered] == [1, 361, 15, 362, 16, 363, 2]
            and ordered[1]["zIndex"] == ordered[2]["zIndex"] == 1001
            and len({r["zIndex"] for r in ordered}) == 6
            and all(r.get("layerType") != "SUBSTRATE" for r in ordered[::2])
        ):
            rows = ordered
            warnings.append("介质层 361 与内铜层 15 共用 zIndex=1001，按介质在前核对原始参数")
        else:
            errors.append("物理层序号重复")
    if len(rows) != 2 * len(data["copper"]) - 1 or any(
        (q["layerId"] in data["copper"]) != (i % 2 == 0) for i, q in enumerate(rows)
    ):
        (errors if target else warnings).append("铜层与介质层未完整交替，需核对原始叠层")
    for i, q in enumerate(rows):
        copper = q["layerId"] in data["copper"]
        label = f"层 {q['layerId']}"
        t = q.get("thickness")
        mm = round(number(t, label) * 0.0254, 6) if t is not None else None
        item = dict(layerId=q["layerId"], thicknessMm=mm, kind="copper" if copper else "dielectric")
        if not copper:
            item.update(material=q.get("material"), permittivity=q.get("permittivity"))
        actual.append(item)
        want = expected[i] if expected and i < len(expected) else {}
        if expected and ("thicknessMm" not in want or set(want) - set(item)):
            errors.append(f"{label} 目标字段缺失或不适用")
        if mm is None:
            (errors if target else warnings).append(f"{label} 缺厚度")
        for k, v in want.items():
            value = item.get(k)
            if k in ("thicknessMm", "permittivity"):
                ok = value is not None and abs(value - number(v, k)) <= (
                    0.001 if k == "thicknessMm" else 0.01
                )
            else:
                ok = bool(v) and value == v
            if not ok:
                errors.append(f"{label} {k} 目标 {v}，回读 {value}")
        if not copper and (not want.get("material") or not want.get("permittivity")):
            warnings.append(f"{label} 材料或介电常数未指定，待板厂确认")
    total = (
        round(sum(q["thicknessMm"] for q in actual), 6)
        if all(q["thicknessMm"] for q in actual)
        else None
    )
    if "thicknessMm" in target:
        # Nominal finished board thickness and raw foil + substrate sum may differ.
        design = number(target["thicknessMm"], "thicknessMm")
        if total is None or abs(total - design) > 0.05:
            errors.append(f"不含阻焊合计 {total} mm 与标称 {design} mm 不符，请核对成品厚度口径")
    else:
        warnings.append("未指定标称板厚，成品厚度待核")
    if target.get("model"):
        warnings.append("按板厂型号比对尺寸，材料牌号与实际下单型号需另核")
    return dict(model=target.get("model"), layers=actual, sumMm=total, warnings=warnings, errors=errors)


def check(data, job, final=True):
    stack = layers(data, job)
    zones = planes(data, job, stack)
    errors = physical(data, job)["errors"]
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
