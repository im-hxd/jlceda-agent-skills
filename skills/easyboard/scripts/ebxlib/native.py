"""EasyBoard CLI boundary. No editor calls during offline planning."""

import hashlib
import json
import shutil
from contextlib import contextmanager
from pathlib import Path

from .layers import check
from .router import propose

JS = str(Path(__file__).with_name("copper.js"))


def fingerprint(data):
    def norm(d):
        if isinstance(d, dict):
            return {k: norm(v) for k, v in sorted(d.items())}
        if isinstance(d, list):
            return [norm(i) for i in d]
        return round(float(d), 5) or 0 if type(d) in (int, float) else d

    return hashlib.sha256(
        json.dumps(norm(data), sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


@contextmanager
def session(path, board, *, visible=False):
    from . import editor

    with editor.opened(editor.connect(), path, visible=visible) as s:
        meta = s.invoke("open_board_pcb", dict(board=board))
        if not meta["ready"] or meta["board"] != board:
            raise ValueError("目标板未就绪")
        yield s, meta


def capture(s, meta):
    uid = meta["pcbUuid"]
    a = s.invoke(
        "pcb_pads",
        dict(pcbUuid=uid, inventory=True, signalIntegrity=True, readArcLayers=True),
        180000,
    )
    a.update(s.invoke(JS, dict(read=True, pcbUuid=uid, layers=a["copper"])))
    a["meta"] = meta
    return a


def snapshot(path, board):
    with session(path, board) as pair:
        return capture(*pair)


def state(a):
    # Native enumeration order and DRC timestamps can change on reopen.
    unordered = ("lines", "vias", "pours", "regions", "otherCopper", "arcs", "arcNets", "copper")
    return fingerprint(
        {
            "projectUuid": a.get("projectUuid"),
            "schematicUuid": a.get("schematicUuid"),
            "silk": a.get("silk"),
            **{k: a[k] for k in ("meta", "outline", "pads", "physicalStackup", "graphics")},
            **{k: sorted(a[k], key=fingerprint) for k in unordered},
        }
    )


def covered(line, actual):
    net, l, x, y, X, Y, w = line
    dx, dy = X - x, Y - y
    length = (dx * dx + dy * dy) ** 0.5
    if not length:
        return False
    spans = []
    for t in actual:
        if t["net"] != net or t["layer"] != l or t["width"] + 0.01 < w:
            continue
        pts = [(t["x0"] - x, t["y0"] - y), (t["x1"] - x, t["y1"] - y)]
        if all(abs(u * dy - v * dx) <= 0.02 * length for u, v in pts):
            spans.append(sorted((u * dx + v * dy) / length for u, v in pts))
    end = 0
    for a, b in sorted(spans):
        if a > end + 0.02:
            break
        end = max(end, b)
    return end >= length - 0.02


def verify(a, job, plan):
    _, _, errors = check(a, job)
    if plan.get("job") != job or plan.get("board") != a.get("meta"):
        errors.append("工单或目标板与原计划不一致")
    if plan.get("errors") or plan.get("remaining"):
        errors.append("存在未完成路径")
    for line in plan["lines"]:
        if not covered(line, a["lines"]):
            errors.append(f"回读缺线或变窄 {line}")
    ring = job.get("minAnnularMil", 0)
    for v in a["vias"]:
        if (
            v.get("type") != 0
            or not 0 < (v.get("hole") or 0) < v["d"]
            or (v["d"] - v["hole"]) / 2 < ring - 1e-8
        ):
            errors.append(f"过孔类型、钻径或孔环不合格 {v}")
    for net, x, y, hole, d in plan["vias"]:
        if not any(
            v["net"] == net
            and abs(x - v["x"]) < 0.02
            and abs(y - v["y"]) < 0.02
            and v.get("type") == 0
            and v.get("hole") is not None
            and abs(hole - v["hole"]) < 0.02
            and abs(d - v["d"]) < 0.02
            and abs((d - hole) - (v["d"] - v["hole"])) < 0.04
            for v in a["vias"]
        ):
            errors.append(f"回读缺孔、钻径或外径变化 {net} {x},{y}")
    for label in plan.get("silk", []):
        item = a.get("silk", {}).get(label["ref"]) or {}
        if (
            item.get("layer") != 3
            or item.get("side") != 1
            or item.get("align") != 5
            or item.get("visible") is not True
            or item.get("keyVisible") is not False
            or any(
                item.get(k) is None or abs(item[k] - label[k]) > 0.02
                for k in ("x", "y", "fontSize", "rotation", "lineWidth")
            )
        ):
            errors.append("丝印未按计划保存 " + label["ref"])
    return errors


def apply(path, board, before, job, plan, output, *, review_pcb=False, schematic=None):
    if (
        plan.get("errors")
        or plan.get("remaining")
        or not any(plan.get(k) for k in ("lines", "vias", "pours", "silk"))
    ):
        raise ValueError("路径未完成或无新增图元")
    if not path.is_file() or path.suffix.lower() != ".eprj3" or not (path.parent / "pcb").is_dir():
        raise ValueError("仅支持独立目录内的本地 .eprj3 工程")
    if output.is_relative_to(path.parent) or output.exists():
        raise ValueError("请用工程目录外的新归档路径")
    if sum(1 for _ in path.parent.glob("*.eprj3")) != 1:
        raise ValueError("工程目录不唯一")
    output.mkdir(parents=True)
    shutil.copytree(path.parent, output / "backup", symlinks=True)
    with session(path, board) as pair:
        s, meta = pair
        if schematic is not None:
            from . import electrical

            spec, named = schematic
            expected = dict(
                boardName=board,
                pcbUuid=before["meta"]["pcbUuid"],
                projectUuid=before["projectUuid"],
                schematicUuid=before["schematicUuid"],
            )
            electrical.live(s, expected, spec, output, named=named, pcb=before)
        # Reading a schematic activates its tab. Reopen the PCB and recheck the reviewed pads.
        current = capture(*pair)
        if state(before) != state(current) or fingerprint(propose(current, job)) != fingerprint(
            plan
        ):
            raise ValueError("板、工单或规划已变化，需重新回读并审查")
        ids = {}
        if plan.get("lines") or plan.get("vias") or plan.get("pours"):
            ids = s.invoke(
                JS,
                dict(
                    pcbUuid=meta["pcbUuid"],
                    lines=plan["lines"],
                    vias=plan["vias"],
                    pours=plan["pours"],
                ),
                300000,
            )
        (output / "created.json").write_text(json.dumps(ids), encoding="utf8")
        if plan.get("silk"):
            result = s.invoke("pcb_silk", {"items": plan["silk"]}, 180000)
            (output / "silk.json").write_text(json.dumps(result), encoding="utf8")
            if (
                not result.get("saved")
                or result.get("errors")
                or result.get("missing")
                or len(result.get("done", [])) != len(plan["silk"])
            ):
                raise ValueError("丝印未完成，检查工程及归档，禁止重复写入")
    with session(path, board) as pair:
        a = capture(*pair)
        drc = pair[0].invoke("pcb_inspect", dict(pcbUuid=meta["pcbUuid"]), 240000)
        (output / "saved.json").write_text(json.dumps(a), encoding="utf8")
        (output / "inspect.json").write_text(json.dumps(drc), encoding="utf8")
        errors = verify(a, job, plan)
        if not plan.get("silk") and current.get("silk") != a.get("silk"):
            errors.append("原有丝印发生变化")
        if fingerprint(current["physicalStackup"]) != fingerprint(a["physicalStackup"]):
            errors.append("原有物理叠层发生变化")
        for line in current["lines"]:
            if not covered(
                [line[k] for k in ("net", "layer", "x0", "y0", "x1", "y1", "width")], a["lines"]
            ):
                errors.append("原有走线变化 " + str(line.get("id")))
        if not {fingerprint(q) for q in current["vias"]} <= {fingerprint(q) for q in a["vias"]}:
            errors.append("原有过孔变化")
        if a["meta"] != meta or fingerprint(a["pads"]) != fingerprint(current["pads"]):
            errors.append("目标或焊盘变化")
        if drc.get("drc", {}).get("errors") != 0:
            errors.append(f"已保存，DRC 未通过或缺失 {drc.get('drc')}")
        if review_pcb:
            from . import views

            try:
                views.capture_pcb(pair[0], meta, output)
            except Exception as exc:
                errors.append(f"已写入，原生核图失败，请用 ebx export 补导，禁止重放写入。{exc}")
        return errors
