"""Portable EasyBoard companion. See ../references/ebx.md."""

import argparse
import importlib.util
import inspect
import json
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager, redirect_stdout
from functools import wraps
from pathlib import Path

from ebxlib import layers, native, router, electrical


def read(file):
    return json.loads(Path(file).read_text(encoding="utf-8-sig"))


def save(file, value):
    path = Path(file)
    if path.suffix.lower() != ".json":
        raise ValueError("输出需为新的 JSON 文件")
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)


def review(plan, visual=None):
    if not plan.get("pages"):
        raise ValueError("缺少图页")
    problems = []
    images = set()
    if visual is not None:
        names = [page["name"] for page in plan["pages"]]
        if (
            not isinstance(visual, dict)
            or set(visual) != set(names)
            or len(names) != len(set(names))
        ):
            return ["复审记录与实际图页集合不一致"]
        if any(not isinstance(item, dict) for item in visual.values()):
            return ["复审记录应逐页填写"]
        if not (
            plan.get("visualRequired") is True
            and plan.get("schematicUuid")
            and plan.get("exportHashes")
        ):
            return ["缺少本轮原生原理图导出证据，预排图不能用于视觉验收"]
        if sorted(plan["exportHashes"]) != sorted(
            str(item.get("sha256", "")) for item in visual.values()
        ):
            problems.append("图像集合不属于本次导出")
        if len(names) > 1:
            reason = visual[names[0]].get("pagination")
            if not isinstance(reason, str) or not reason.strip():
                problems.append("多页图须在首条 pagination 记录合并评估与分页依据")
            notes = [str(item.get("notes", "")).strip() for item in visual.values()]
            if len(set(notes)) != len(notes):
                problems.append("请逐页记录不同的实际观察，不能复制相同结论")
    for page in plan["pages"]:
        name = page["name"]
        m = page.get("metrics") or {}
        print(
            name,
            page.get("sheetSize"),
            len(page["parts"]),
            "parts",
            "overlaps",
            m.get("overlaps"),
            "through",
            m.get("wiresThroughParts"),
            "zoneFill",
            m.get("zoneFill"),
            "crossings",
            m.get("crossings"),
        )
        if m.get("overlaps") != 0 or m.get("wiresThroughParts") != 0:
            problems.append(f"{name} 几何检测未通过或缺失 {m.get('overlapPairs', [])}")
        if visual is not None:
            entry = visual.get(name, {})
            if (
                entry.get("ok") is not True
                or not entry.get("image")
                or not isinstance(entry.get("notes"), str)
                or not entry["notes"].strip()
            ):
                problems.append(f"{name} 未完成实际图面复审")
            elif plan.get("pageHashes") and plan["pageHashes"].get(name) != entry.get("sha256"):
                problems.append(f"{name} 复审记录不属于本次图页")
            elif entry["image"] in images:
                problems.append(f"{name} 复用了其他图页图像")
            elif native_hash(entry["image"]) != entry.get("sha256"):
                problems.append(f"{name} 导出图与复审版本不一致")
            if entry.get("image"):
                images.add(entry["image"])
    return problems


def native_hash(file):
    import hashlib

    content = Path(file).read_bytes()
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"{file} 需要实际导出的 PNG")
    return hashlib.sha256(content).hexdigest()


def upstream():
    import easyboard.pipeline as pipeline
    from ebxlib import sheets

    if (
        not hasattr(pipeline, "plan_drawing")
        or not hasattr(pipeline, "run_electrical")
        or any(
            "run_electrical" not in inspect.unwrap(fn).__code__.co_names
            for fn in (pipeline.build, pipeline.modify)
        )
        or not {"spec", "geom", "mode", "blocks"}
        <= set(inspect.signature(pipeline.plan_drawing).parameters)
        or any(
            "plan_drawing" not in inspect.unwrap(fn).__code__.co_names
            for fn in (pipeline.build, pipeline.refresh_schematic)
        )
    ):
        raise ValueError("上游绘图入口已变化，请检查适配器")
    return pipeline, sheets


def build(argv):
    from easyboard.design.spec import DesignSpec

    if not argv or argv[0].startswith("-"):
        raise ValueError("build 后先写 spec.json")
    spec = DesignSpec.load(Path(argv[0]))
    stages = [
        a.split("=", 1)[1] if "=" in a else argv[i + 1]
        for i, a in enumerate(argv)
        if a == "--stage" or a.startswith("--stage=")
    ]
    if stages not in (["board"], ["schematic"]) or spec.layout == "manual":
        raise ValueError(
            "仅支持显式 --stage board 或 schematic 的自动排版。局改、布局和布线另走专用入口"
        )
    from ebx_cli import dispatch

    return dispatch(["build", *argv, "--no-route"])


@contextmanager
def routing_disabled():
    """Refuse an implicit route=True even if an upstream command changes its defaults."""
    import easyboard.pipeline as pipeline
    from easyboard import sim
    from easyboard.design import pcb_place
    from ebxlib import placement, simulation
    from functools import partial

    def require_off(fn):
        @wraps(fn)
        def checked(*args, **kwargs):
            if kwargs.get("route") is not False or kwargs.get("stage") == "route":
                raise RuntimeError("上游请求自动布线，已阻止构建")
            return fn(*args, **kwargs)

        return checked

    from easyboard.eda.cli import Session

    invoke, run_sim = Session.invoke, pipeline.run_sim

    @wraps(invoke)
    def diagnostic(self, script, *args, **kwargs):
        try:
            if script == "schematic_check":
                if args:
                    args = (dict(args[0], pngWidth=4096), *args[1:])
                else:
                    kwargs["args"] = dict(kwargs["args"], pngWidth=4096)
                data = args[0] if args else kwargs["args"]
                check = str(Path(__file__).with_name("ebxlib") / "page.js")
                before = invoke(self, check, dict(pageUuid=data["pageUuid"], activate=True), 120000)
                result = invoke(self, script, *args, **kwargs)
                after = invoke(self, check, dict(pageUuid=data["pageUuid"], activate=False), 120000)
                if (
                    before != after
                    or result.get("ready") is not True
                    or result.get("consistent", {}).get("ok") is not True
                ):
                    raise ValueError("原理图导出时图页变化或数据未同步")
                result["ebxSheet"] = before
                return result
            return invoke(self, script, *args, **kwargs)
        except Exception as exc:
            if script in ("pcb_import", "pcb_prepare") or any(
                token in str(exc).lower() for token in ("timeout", "timed out", "超时")
            ):
                print(
                    f"EBX {script} 未确认完成。禁止重放写入，先核对会话和备份，空闲后用 "
                    "easyboard ebx recover PROJECT BOARD recovery.json 后台回读。"
                    "仅确认未写入后才可重试。需要可见诊断时显式加 --show。",
                    file=sys.stderr,
                )
            raise

    original = pipeline.build, pipeline.modify
    run_electrical = pipeline.run_electrical
    planners = pipeline.plan_pcb, pcb_place.plan_pcb
    models = sim.build_model, sim.simulate
    try:
        Session.invoke = diagnostic
        pipeline.run_electrical = electrical.guarded(run_electrical)
        pipeline.run_sim = partial(simulation.run_sim, run_sim)
        pipeline.build, pipeline.modify = map(require_off, original)
        pipeline.plan_pcb, pcb_place.plan_pcb = (partial(placement.compact, fn) for fn in planners)
        sim.build_model = partial(simulation.model, models[0])
        sim.simulate = partial(simulation.simulate, models[1])
        yield
    finally:
        Session.invoke, pipeline.run_sim = invoke, run_sim
        sim.build_model, sim.simulate = models
        pipeline.plan_pcb, pcb_place.plan_pcb = planners
        pipeline.build, pipeline.modify = original
        pipeline.run_electrical = run_electrical


def visual_template(plan, files):
    paths = [Path(p).resolve(strict=True) for p in files]
    names = [p["name"] for p in plan["pages"]]
    if not names or len(names) != len(set(names)):
        raise ValueError("图页名称缺失或重复")
    result = {}
    for name in names:
        matching = [p for p in paths if "-" + name + "_" in p.name]
        if len(paths) == len(names) == 1 and paths[0].name == "schematic.png":
            matching = paths
        if len(matching) != 1 or any(str(matching[0]) == r["image"] for r in result.values()):
            raise ValueError(f"{name} 不能唯一对应 PNG，请逐页核对并用 ebx visual 建立对应关系")
        image = matching[0]
        result[name] = dict(image=str(image), sha256=native_hash(image), ok=False, notes="")
    if len(paths) != len(names):
        raise ValueError("导出的 PNG 数量与计划页数不一致")
    if len(names) > 1:
        result[names[0]]["pagination"] = ""
    return result


def schematic_key(source):
    # The actual board name can be populated after creating the project.
    return native.fingerprint(
        {
            k: source.get(k)
            for k in ("parts", "nets", "blocks", "schematic", "pinNames", "noConnect")
        }
    )


def reviewed_run(directory, snapshot, spec_path, board):
    root = Path(directory)
    plan = read(root / "ebx-plan.json")
    if not plan.get("visualRequired") or not plan.get("exportHashes"):
        raise ValueError("需要本次构建实际导出的图页记录，离线计划不能代替看图")
    if not snapshot.get("projectUuid") or plan.get("projectUuid") != snapshot["projectUuid"]:
        raise ValueError("图页与 PCB 工程 UUID 不一致，需同版导出与快照")
    if not snapshot.get("schematicUuid") or plan.get("schematicUuid") != snapshot["schematicUuid"]:
        raise ValueError("图页与目标板关联的原理图 UUID 不一致")
    if not spec_path:
        raise ValueError("整板写入需 --spec 核对同版原理图")
    source = read(spec_path)
    if (
        schematic_key(source) != plan.get("schematicKey")
        or source.get("project", {}).get("board", board) != board
    ):
        raise ValueError("规格或板名与图页不一致")
    issues = review(plan, read(root / "ebx-visual.json"))
    if issues:
        raise ValueError(" / ".join(issues))
    return electrical.plan_names(plan)


def styled_zones(invoke, session, payload, pages):
    grouped = {}
    for z in payload["zones"]:
        name = z["pageName"]
        ids = [p["uuid"] for p in pages if p["name"] == name]
        expected = {"plain": 1, "bluegray": 3}.get(z.get("zoneStyle"))
        if (
            len(ids) != 1
            or not ids[0]
            or len(z.get("rectangles", [])) != expected
            or not z.get("texts")
        ):
            raise ValueError(f"{name} 图页或分区图元不完整")
        grouped.setdefault(ids[0], []).append(z)
    data = dict(
        projectId=payload["projectId"], pages=[dict(uuid=k, items=v) for k, v in grouped.items()]
    )
    script = str(Path(__file__).with_name("ebxlib") / "zones.js")
    result = invoke(session, script, data, 120000 + 120000 * len(grouped))
    if (
        not result.get("persisted", {}).get("ok")
        or len(result["zones"]) != len(payload["zones"])
        or not all(r.get("ok") for r in result["zones"])
    ):
        raise ValueError("分区写入或保存未确认，先回读，禁止重复写入")
    return result


@contextmanager
def enhanced_planner(spec_path=None, approval=None):
    from easyboard.design import sch_draw

    pipeline, sheets = upstream()
    original = pipeline.plan_drawing, sch_draw.plan_drawing
    from easyboard.eda.cli import Session

    invoke, export = Session.invoke, pipeline.schematic_check
    calls, pages, devices = [], [], {}
    source = read(spec_path) if spec_path else {}
    sheets.zone_style.selection(source)  # Reject bad options before creating the project.
    rendered = False
    live_geometry = False

    @wraps(invoke)
    def enhanced(session, script, args=None, timeout_ms=120000):
        nonlocal rendered, live_geometry
        if approval and script in ("create_project", "add_board", "prepare_pages", "sch_refresh"):
            approval.current()
            if not live_geometry or (script in ("prepare_pages", "sch_refresh") and not calls):
                raise ValueError("缺少实时符号或排版复核，停止创建或写入图页")
        if script == "draw_zones":
            if not calls or rendered:
                raise ValueError("缺少 EBX 排版计划或重复绘制")
            result = styled_zones(invoke, session, args, pages)
            calls[-1]["projectUuid"] = args["projectId"]
            rendered = True
            return result
        result = invoke(session, script, args, timeout_ms)
        if script == "resolve_parts":
            devices.update(result)
        if script == "symbol_geometry" and approval:
            approval.verify_geometry(result, devices)
            live_geometry = True
        if script in ("prepare_pages", "sch_refresh"):
            pages[:] = result["pages"]
            if calls:
                calls[-1]["schematicUuid"] = (args or {}).get("schematicUuid")
        return result

    @wraps(export)
    def screenshots(sess, run_dir, page, name):
        if calls and not rendered:
            raise ValueError("未执行 EBX 分区绘制，不能通过图面检查")
        result = export(sess, run_dir, page, name)
        if calls and "ebxSheet" in result:
            if result["ebxSheet"] != {
                "uuid": calls[-1]["schematicUuid"],
                "count": len(result["imageFiles"]),
            }:
                raise ValueError("导出图页数量或关联原理图不符")
        if calls:
            plan = dict(
                calls[-1],
                visualRequired=True,
                schematicKey=schematic_key(source),
                exportHashes=sorted(native_hash(file) for file in result["imageFiles"]),
            )
            dest = Path(run_dir) / "ebx-visual.json"
            print(f"[EBX] 待模型逐页看图，核对标题、备注、标签与连线。记录 {dest}", file=sys.stderr)
            for image in result["imageFiles"]:
                print("[EBX] PNG", image, file=sys.stderr)
            try:
                template = visual_template(plan, result["imageFiles"])
            except (ValueError, OSError) as exc:
                print(f"[EBX] 图面待核，{exc}", file=sys.stderr)
                result["ebxVisual"] = dict(status="unmapped", reason=str(exc))
            else:
                plan["pageHashes"] = {name: r["sha256"] for name, r in template.items()}
                save(dest, template)
                from ebxlib.overview import contact

                contact([entry["image"] for entry in template.values()], Path(run_dir))
                result["ebxVisual"] = dict(status="pending", record=str(dest))
            save(Path(run_dir) / "ebx-plan.json", plan)
            print(
                "[EBX] 主模型须打开全部 PNG 看图，填写实际观察后在运行目录执行 "
                "easyboard ebx audit ebx-plan.json --visual ebx-visual.json；未核图不能交付。",
                file=sys.stderr,
            )
        return result

    def checked(*args, **kwargs):
        plan = sheets.plan(
            *args,
            **kwargs,
            source=source,
            devices=devices,
            variant=approval.variant if approval else 0,
        )
        if approval:
            approval.verify_plan(plan)
            plan["draftApproval"] = approval.proof
        with redirect_stdout(sys.stderr):
            problems = review(plan)
        if problems:
            raise ValueError(" / ".join(problems))
        if plan["pagination"]["explicitPages"]:
            print("[EBX] 规格 pages 强制每块一页，普通功能分区请使用 zones。", file=sys.stderr)
        if len(plan["pages"]) > 1:
            print(
                "[EBX] 多页候选，请检查 zoneFill、空白和分组，首条视觉记录填写 pagination。",
                file=sys.stderr,
            )
        calls.append(plan)
        return plan

    Session.invoke, pipeline.schematic_check = enhanced, screenshots
    pipeline.plan_drawing = sch_draw.plan_drawing = checked
    try:
        yield calls
    finally:
        Session.invoke, pipeline.schematic_check = invoke, export
        pipeline.plan_drawing, sch_draw.plan_drawing = original


def run(argv):
    if argv[:1] == ["build"]:
        return build(argv[1:])
    cli = argparse.ArgumentParser(
        description="EBX · 原理图排版、分层和增量布线。build SPEC --stage schematic|board [EasyBoard 参数]"
    )
    sub = cli.add_subparsers(dest="cmd", required=True)
    for cmd, args in {
        "doctor": "",
        "ready": "",
        "target": "spec",
        "check": "spec directory",
        "export": "project board directory",
        "audit-images": "directory",
        "text": "project output",
        "recover": "project board output",
        "visual": "plan directory output",
        "plan": "spec symbols output",
        "preview": "spec directory",
        "precheck": "spec directory",
        "audit": "plan",
        "snapshot": "project board output",
        "stack": "snapshot job",
        "route": "snapshot job output",
        "verify": "snapshot job patch",
        "apply": "project board snapshot job patch archive",
    }.items():
        p = sub.add_parser(cmd)
        for arg in args.split():
            p.add_argument(arg)
        if cmd in ("stack", "route", "verify", "apply"):
            p.add_argument("--spec", help="绑定同版 spec.json 中的板厂叠层与铜层数")
        if cmd in ("target", "check"):
            p.add_argument("--runs", default="runs")
        if cmd == "check":
            p.add_argument("--plan", help="同版 ebx-plan.json，核对图中命名信号")
        if cmd == "recover":
            p.add_argument("--show", action="store_true")
        if cmd == "preview":
            p.add_argument(
                "--symbols", help="原生 symbol_geometry 步骤，省略时由 CLI 无头读取器件库"
            )
        if cmd in ("preview", "plan"):
            p.add_argument("--parts", help="同版 resolve_parts 步骤，用于分区主器件型号")
        if cmd == "audit":
            p.add_argument("--visual", help="逐页复审记录")
        if cmd == "apply":
            p.add_argument("--write", action="store_true", required=True)
            scope = p.add_mutually_exclusive_group(required=True)
            scope.add_argument("--review-dir", help="整板任务的本次图页复审目录，配合 --spec")
            scope.add_argument(
                "--pcb-only", action="store_true", help="只改已有 PCB，未生成或修改原理图"
            )
    a = cli.parse_args(argv)
    problems = []
    if a.cmd == "doctor":
        p, _ = upstream()
        print(
            "Python",
            sys.executable,
            "EasyBoard",
            p.__file__,
            "CLI",
            shutil.which("lceda-pro") or shutil.which("easyeda-pro") or "PATH 未找到",
        )
        from easyboard.sim import find_ngspice

        print("增强排版接口可用。未启动编辑器。")
        try:
            from PIL import Image
        except ImportError:
            print(
                f'预排复核缺少 Pillow，请为 "{sys.executable}" 安装 Pillow，原理图与整板构建已拦截'
            )
        else:
            print("预排复核已启用，Pillow", Image.__version__, "构建须提供 --preview 已复核目录")
        print("ngspice（可选）", find_ngspice() or "未检测到，将仅做基础直流估算")
    elif a.cmd == "ready":
        from ebxlib import editor

        client = editor.connect()
        print("EDA 已连接", client.executable, client.run(["mode", "query"]))
    elif a.cmd == "check":
        plan = read(a.plan) if a.plan else None
        if plan is not None and plan.get("schematicKey") != schematic_key(read(a.spec)):
            raise ValueError("规格与排版计划不一致")
        electrical.check(
            Path(a.spec).resolve(strict=True), Path(a.runs), Path(a.directory).resolve(), plan
        )
    elif a.cmd == "target":
        from easyboard import cli as upstream_cli
        from ebxlib import projects, editor

        spec = upstream_cli.DesignSpec.load(a.spec)
        result = projects.resolve(
            editor.connect(), Path(a.spec), Path(a.runs), spec, upstream_cli.default_project_root()
        )
        print(json.dumps(dict(path=str(result["path"]), **result["expected"]), ensure_ascii=False))
    elif a.cmd == "export":
        from ebxlib import views

        with routing_disabled():
            views.export(Path(a.project).resolve(strict=True), a.board, Path(a.directory).resolve())
    elif a.cmd == "audit-images":
        from ebxlib import views

        problems.extend(views.audit(Path(a.directory)))
        if not problems:
            print("图片与人工或模型复审记录一致，仍须核对网表、DRC 和独立审查。")
    elif a.cmd == "text":
        from ebxlib.lettering import inspect_saved

        pages = inspect_saved(Path(a.project).resolve(strict=True))
        save(a.output, pages)
        for key, value in pages.items():
            print(key, len(value["boxes"]), "文字框", len(value["collisions"]), "疑似重叠")
            problems.extend(value["pending"])
            if value["collisions"]:
                problems.append(f"{key} 请对照 PNG 复核疑似重叠")
    elif a.cmd == "recover":
        project = Path(a.project).resolve(strict=True)
        if project.suffix.lower() != ".eprj3":
            raise ValueError("需本地 .eprj3 路径")
        with native.session(project, a.board, visible=a.show) as pair:
            data = native.capture(*pair)
            save(a.output, data)
            print("仅回读，未重放导入。请核对位号、焊盘网络与原备份。器件数", len(data["pads"]))
    elif a.cmd == "precheck":
        from easyboard.design.spec import DesignSpec
        from ebxlib import preflight

        preflight.Approval(a.directory, Path(a.spec), DesignSpec.load(Path(a.spec)))
        print("预排复核记录与当前规格和图页一致。正式构建使用 --preview", a.directory)
    elif a.cmd in ("plan", "preview"):
        from easyboard.design.lint import floating_pins
        from easyboard.design.spec import DesignSpec

        _, sheets = upstream()
        s = DesignSpec.load(Path(a.spec))
        from ebxlib import overview, preflight

        if a.cmd == "preview":
            folder = Path(a.directory).resolve()
            if folder.exists():
                raise ValueError("预览目录已存在，请选新目录")
            if not importlib.util.find_spec("PIL"):
                raise ValueError(
                    "预排复核需要 Pillow，请在 easyboard ebx doctor 所示的 Python 环境安装"
                )
        from easyboard.cli import read_part_records

        source = read(a.spec)
        devices = read_part_records(a.parts, s) if a.parts else None
        if (
            a.cmd == "preview"
            and devices is None
            and sheets.zone_style.selection(source) == "bluegray"
        ):
            if a.symbols:
                cache = Path(a.symbols).with_name("draft-parts.json")
                if cache.is_file() and read(cache) is not None:
                    devices = read_part_records(cache, s)
                elif (
                    any(b.get("subtitle") is None for b in source.get("blocks", [])) or not s.blocks
                ):
                    raise ValueError(
                        "蓝灰自动副标题需同时提供 --parts 同版器件记录，或省略 --symbols 让 CLI 读取两份数据"
                    )
            else:
                devices = {}
        step = (
            read(a.symbols)
            if a.symbols
            else overview.symbols(s, devices=devices if not a.parts else None)
        )
        geo = preflight.geometry(s, step)
        problems = [q["message"] for q in floating_pins(s, geo) if q["level"] == "error"]
        if not problems:
            if a.cmd == "preview":
                folder.mkdir(parents=True, exist_ok=False)
                save(folder / "symbol_geometry.json", step)
                if s.layout == "pages":
                    print("当前规格强制每块一页，仅在用户明确分册时保留 pages。")
                    try:
                        alt = sheets.plan(s, geo, "zones", s.blocks, source=source, devices=devices)
                    except ValueError as exc:
                        print("合页候选受限", exc)
                    else:
                        if not review(alt):
                            candidate = folder / "zones"
                            candidate.mkdir()
                            save(candidate / "draft.json", alt)
                            print("同版符号按 zones 预计页数", len(alt["pages"]))
                            overview.preview(alt, candidate)
            plan = sheets.plan(s, geo, s.layout, s.blocks, source=source, devices=devices)
            problems = review(plan)
            if a.cmd == "preview":
                print("排版", plan["pagination"])
                if not problems:
                    preflight.emit(folder, source, step, devices, plan)
            else:
                save(a.output, plan)
    elif a.cmd == "visual":
        save(a.output, visual_template(read(a.plan), Path(a.directory).glob("*.png")))
    elif a.cmd == "audit":
        plan = read(a.plan)
        problems = review(plan, read(a.visual) if a.visual else None)
        if not a.visual:
            print("仅统计计划几何，实际图页待视觉复核")
            if plan.get("visualRequired"):
                problems.append("交付检查需 --visual 和逐页实际观察记录")
    elif a.cmd == "snapshot":
        project = Path(a.project).resolve(strict=True)
        if project.suffix.lower() != ".eprj3":
            raise ValueError("需本地 .eprj3 路径")
        save(a.output, native.snapshot(project, a.board))
    else:
        snap, job = read(a.snapshot), read(a.job)
        if a.spec:
            from easyboard.design.spec import DesignSpec

            spec = DesignSpec.load(Path(a.spec))
            if spec.copper_layers != len(job["layers"]):
                raise ValueError("规格和工单铜层数冲突")
            if spec.stackup_name:
                if job.setdefault("stackup", spec.stackup_name) != spec.stackup_name:
                    raise ValueError("规格和工单板厂叠层冲突")
        info = layers.physical(snap, job)
        for warning in info["warnings"]:
            print("待核", warning, file=sys.stderr)
        if a.cmd == "stack":
            print(json.dumps(info, ensure_ascii=False))
            stack, planes, problems = layers.check(snap, job)
            print(stack, planes)
        elif a.cmd == "route":
            patch = router.propose(snap, job)
            save(a.output, patch)
            problems = patch["errors"]
            print(
                "完成",
                len(patch["completed"]),
                "待处理",
                len(patch["remaining"]),
                "工单外多端网焊盘（不等于未连）",
                len(patch["outsideJob"]),
                "展开节点",
                patch["nodes"],
            )
        elif a.cmd == "verify":
            problems = native.verify(snap, job, read(a.patch))
        else:
            if a.review_dir:
                named = reviewed_run(a.review_dir, snap, a.spec, a.board)
            else:
                print("[EBX] 仅 PCB 范围，未验收原理图。", file=sys.stderr)
            problems = native.apply(
                Path(a.project).resolve(strict=True),
                a.board,
                snap,
                job,
                read(a.patch),
                Path(a.archive).resolve(),
                review_pcb=True,
                schematic=(spec, named) if a.review_dir else None,
            )
    for q in problems:
        print(q, file=sys.stderr)
    return int(bool(problems))


if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        if (
            args
            and args[0]
            in (
                "doctor",
                "ready",
                "target",
                "preview",
                "precheck",
                "check",
                "export",
                "plan",
                "build",
                "snapshot",
                "apply",
                "recover",
                "stack",
                "route",
                "verify",
            )
            and not importlib.util.find_spec("easyboard")
        ):
            exe = shutil.which("easyboard")
            root = Path(exe).resolve().parent.parent if exe else Path.home() / ".easyboard"
            envs = [
                root / "Scripts" / "python.exe",
                root / "venv" / "Scripts" / "python.exe",
                root / "venv" / "bin" / "python",
                root / "bin" / "python",
            ]
            py = os.getenv("EBX_PYTHON") or next((str(p) for p in envs if p.is_file()), None)
            if not py or os.getenv("EBX_REEXEC"):
                raise ValueError("找不到 EasyBoard Python，请设置 EBX_PYTHON 指向安装它的解释器")
            sys.exit(
                subprocess.call(
                    [py, "-B", str(Path(__file__).resolve()), *args],
                    env=dict(os.environ, EBX_REEXEC="1"),
                )
            )
        sys.exit(run(args))
    except (
        OSError,
        ValueError,
        ImportError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RuntimeError,
    ) as e:
        sys.exit(f"EBX 停止，请检查输入和实际保存状态。{e}")
