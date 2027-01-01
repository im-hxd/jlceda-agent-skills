"""Electrical checks at the native schematic / PCB boundary."""

import json
import sys
from collections import Counter
from functools import wraps
from pathlib import Path
from unittest.mock import patch


def classify(raw):
    """Count rule records separately from affected objects. Unknown is never clean."""
    counts = Counter()
    rules = Counter()
    if not isinstance(raw, list):
        return dict(status="unknown", reason="缺少原生 DRC 明细")
    for entry in raw:
        if not isinstance(entry, dict):
            return dict(status="unknown", reason="DRC 条目格式异常")
        code = str(entry.get("type", "")).casefold()
        severity = {
            "error": "errors",
            "fatalerror": "errors",
            "warn": "warnings",
            "warning": "warnings",
            "info": "info",
        }.get(code)
        primitives = entry.get("primitives")
        if not severity or (primitives is not None and not isinstance(primitives, list)):
            return dict(status="unknown", reason="DRC 严重性或图元列表无法识别")
        counts[severity] += 1
        rules[f"{code}:{entry.get('rule') or '?'}"] += len(primitives or [1])
    status = "blocked" if counts["errors"] else "review" if counts["warnings"] else "clear"
    return dict(
        status=status,
        errors=counts["errors"],
        warnings=counts["warnings"],
        info=counts["info"],
        byRule=dict(rules),
    )


def problems(drc):
    if drc["status"] == "unknown":
        return [drc["reason"] + "，原理图待核"]
    if drc["errors"]:
        return [f"原理图 DRC 错误 {drc['errors']} 组"]
    return []


def pin_conflicts(netlist):
    # Upstream maps each pin number to one net. Check before a later pin can mask a conflict.
    errors = []
    for part in netlist.get("components", {}).values():
        ref = (part.get("props") or {}).get("Designator")
        seen = {}
        for pin in (part.get("pinInfoMap") or {}).values():
            number = str(pin.get("number"))
            net = pin.get("net") or ""
            if ref and seen.setdefault(number, net) != net:
                errors.append(f"{ref}.{number} 同一脚号存在不同连接状态")
    return errors


def compare(netlist, spec, named):
    from easyboard.verify.netlist import verify_netlist

    result = verify_netlist(netlist, spec, named)
    result["connectivityOnly"] = sorted(set(spec.nets) - set(named))
    result["conflictingPins"] = pin_conflicts(netlist)
    if result["conflictingPins"] or not result["connections"]:
        result["ok"] = False
    return result


def record(folder, ids, raw, netlist, verification, pcb=None):
    from easyboard.pipeline import pcb_mismatches

    drc = classify(raw)
    issues = problems(drc)
    if not verification["ok"]:
        issues.append("原生网表与规格不符或无有效连接")
    mismatches = pcb_mismatches(pcb, netlist) if pcb is not None else None
    if mismatches:
        issues.append(f"PCB 与网表不符 {len(mismatches)} 项")
    result = dict(
        ids=ids,
        drc=drc,
        details=raw,
        netlist=verification,
        pcbMismatches=mismatches,
        blockers=issues,
    )
    path = folder / "ebx-electrical.json"
    with path.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    if issues or drc["status"] == "review":
        print("[EBX]", "，".join(issues) or "原理图有警告，交付前逐项复核", path, file=sys.stderr)
    return result


def guarded(fn):
    """Use the same export as upstream. Report both DRC and wiring failures in one pass."""
    from easyboard import pipeline

    @wraps(fn)
    def run(sess, log, report, spec, ids, parts, geom, sym, named):
        export = pipeline.schematic_check
        evidence = None

        @wraps(export)
        def capture(*args, **kwargs):
            nonlocal evidence
            data = export(*args, **kwargs)
            raw = data.get("drc")
            netlist = json.loads(data["netlistText"] or "{}")
            check = compare(netlist, spec, named)
            evidence = record(log.dir, ids, raw, netlist, check)
            report["ebxElectrical"] = evidence["drc"]
            if evidence["blockers"]:
                log.save("netlist.enet", netlist)
                report["netlist"] = check
                raise pipeline.StepFailed(
                    "，".join(evidence["blockers"]) + "，详见 ebx-electrical.json"
                )
            return data

        with patch.object(pipeline, "schematic_check", capture):
            value = fn(sess, log, report, spec, ids, parts, geom, sym, named)
        if evidence is None or report.get("netlist", {}).get("ok") is not True:
            raise pipeline.StepFailed("未完整执行原理图核验，停止 PCB 操作")
        return value

    return run


def named_nets(spec):
    from easyboard.design.netclass import net_kind

    return (
        spec.differential_nets
        | set(spec.net_props)
        | {n for n in spec.nets if net_kind(n, spec.net_props) in ("ground", "power")}
    )


def live(session, expected, spec, folder, *, named=(), pcb=None):
    from .projects import identity

    ids = session.invoke("find_board", dict(board=expected["boardName"]))
    if identity(ids) != identity(expected):
        raise ValueError("核验目标工程、板名或关联文档已变化")
    return measure(session, ids, spec, folder, named, pcb)


def measure(session, ids, spec, folder, named, pcb=None):
    page = session.invoke(
        str(Path(__file__).with_name("page.js")), dict(pageUuid=ids["pageUuid"], activate=True)
    )
    if page["uuid"] != ids["schematicUuid"]:
        raise ValueError("实际图页不属于目标原理图")
    response = session.invoke(str(Path(__file__).with_suffix(".js")), ids, 180000)
    netlist = json.loads(response["netlistText"])
    with (folder / "netlist.enet").open("x", encoding="utf8") as stream:
        json.dump(netlist, stream, ensure_ascii=False)
    result = record(
        folder,
        ids,
        response.get("drc"),
        netlist,
        compare(netlist, spec, named_nets(spec) | set(named)),
        pcb,
    )
    if result["blockers"]:
        raise ValueError("，".join(result["blockers"]) + "，未写入 PCB")
    return result


def plan_names(plan):
    return {
        item["net"]
        for page in plan["pages"]
        for group in ("wires", "flags")
        for item in page.get(group, ())
        if item.get("net")
    }


def select_sheet(info, board, prior, plan):
    uid = info["projectUuid"]
    if (
        not uid
        or (prior and prior["projectUuid"] != uid)
        or (plan is not None and plan.get("projectUuid") != uid)
    ):
        raise ValueError("工程身份与绑定记录或原理图计划不符")
    board = board or prior.get("boardName")
    options = [s for s in info["sheets"] if not board or s.get("boardName") == board]
    if len(options) != 1 or not options[0].get("pageUuid") or not options[0].get("schematicUuid"):
        raise ValueError("无法确定唯一原理图和首页，请指定已有 project.board")
    selected = options[0]["schematicUuid"]
    if (prior and board == prior["boardName"] and prior["schematicUuid"] != selected) or (
        plan is not None and plan.get("schematicUuid") != selected
    ):
        raise ValueError("原理图与绑定记录或计划不符")
    return dict(options[0], projectUuid=uid)


def check(spec_path, runs, folder, plan=None):
    from easyboard import cli
    from . import editor, projects

    spec = cli.DesignSpec.load(spec_path)
    client = editor.connect()
    target = projects.locate(
        spec_path,
        runs,
        spec.name,
        projects.read(spec_path)["project"],
        cli.default_project_root(),
        client.sessions(),
    )
    path = target["path"]
    if path is None:
        raise ValueError("请用 project.path 指定已有本地工程")
    if folder.is_relative_to(path.parent):
        raise ValueError("核验目录须位于工程外")
    if folder.exists():
        raise FileExistsError("请使用新核验目录")
    with editor.opened(client, path, reuse_user=True) as session:
        info = session.invoke(projects.INSPECT, dict(readOnly=True))
        ids = select_sheet(info, spec.board_name, target["prior"], plan)
        folder.mkdir(parents=True, exist_ok=False)
        result = measure(
            session, ids, spec, folder, plan_names(plan) if plan is not None else set()
        )
    v = result["netlist"]
    print(
        "网表连接",
        v["matched"],
        "其中仅验连通性的网络",
        len(v["connectivityOnly"]),
        "个，原理图 DRC",
        result["drc"]["status"],
        folder,
    )
