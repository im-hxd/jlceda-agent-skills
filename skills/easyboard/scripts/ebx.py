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

from ebxlib import layers, native, router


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
                or not entry.get("notes", "").strip()
            ):
                problems.append(f"{name} 未完成实际图面复审")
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
    from easyboard.cli import main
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
    with routing_disabled(), enhanced_planner() as calls:
        result = main(["build", *argv, "--no-route"])
        if not result and not calls and not any(x in ("--help", "-h") for x in argv):
            raise ValueError("上游未调用增强排版，需核查工程")
        return result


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
            return invoke(self, script, *args, **kwargs)
        except Exception as exc:
            if script in ("pcb_import", "pcb_prepare") or any(
                token in str(exc).lower() for token in ("timeout", "timed out", "超时")
            ):
                print(
                    f"EBX {script} 未确认完成。禁止重放写入，先核对会话和备份，空闲后用 "
                    "easyboard ebx recover PROJECT BOARD recovery.json 可见回读。"
                    "仅确认未写入时用 --show 恢复原步骤。",
                    file=sys.stderr,
                )
            raise

    original = pipeline.build, pipeline.modify
    planners = pipeline.plan_pcb, pcb_place.plan_pcb
    models = sim.build_model, sim.simulate
    try:
        Session.invoke = diagnostic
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


@contextmanager
def enhanced_planner():
    from easyboard.design import sch_draw

    pipeline, sheets = upstream()
    original = pipeline.plan_drawing, sch_draw.plan_drawing
    calls = []

    def checked(*args, **kwargs):
        plan = sheets.plan(*args, **kwargs)
        with redirect_stdout(sys.stderr):
            problems = review(plan)
        if problems:
            raise ValueError(" / ".join(problems))
        calls.append(True)
        return plan

    pipeline.plan_drawing = sch_draw.plan_drawing = checked
    try:
        yield calls
    finally:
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
        "text": "project output",
        "recover": "project board output",
        "visual": "plan directory output",
        "plan": "spec symbols output",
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
        if cmd == "audit":
            p.add_argument("--visual", help="逐页复审记录")
        if cmd == "apply":
            p.add_argument("--write", action="store_true", required=True)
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
        print("ngspice（可选）", find_ngspice() or "未检测到，将仅做基础直流估算")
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
        with native.session(project, a.board, visible=True) as pair:
            data = native.capture(*pair)
            save(a.output, data)
            print("仅回读，未重放导入。请核对位号、焊盘网络与原备份。器件数", len(data["pads"]))
    elif a.cmd == "plan":
        from easyboard.design.lint import floating_pins
        from easyboard.design.spec import DesignSpec

        _, sheets = upstream()
        s = DesignSpec.load(Path(a.spec))
        step = read(a.symbols)
        if step.get("name") != "symbol_geometry" or step.get("ok") is not True:
            raise ValueError("需要成功的 symbol_geometry 步骤文件")
        geo = {p.ref: step["output"][p.lcsc] for p in s.parts}
        problems = [q["message"] for q in floating_pins(s, geo) if q["level"] == "error"]
        if not problems:
            plan = sheets.plan(s, geo, s.layout, s.blocks)
            save(a.output, plan)
            problems = review(plan)
    elif a.cmd == "visual":
        template = {}
        for page in read(a.plan)["pages"]:
            name = page["name"]
            files = [p.resolve() for p in Path(a.directory).glob("*.png") if "-" + name + "_" in p.name]
            if len(files) != 1:
                raise ValueError(f"{name} 导出图不唯一，请按文档手工建立图页对应关系")
            template[name] = dict(image=str(files[0]), sha256=native_hash(files[0]), ok=False, notes="")
        save(a.output, template)
    elif a.cmd == "audit":
        problems = review(read(a.plan), read(a.visual) if a.visual else None)
        if not a.visual:
            print("仅统计计划几何，实际图页待视觉复核")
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
                "展开节点",
                patch["nodes"],
            )
        elif a.cmd == "verify":
            problems = native.verify(snap, job, read(a.patch))
        else:
            problems = native.apply(
                Path(a.project).resolve(strict=True),
                a.board,
                snap,
                job,
                read(a.patch),
                Path(a.archive).resolve(),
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
            in ("doctor", "plan", "build", "snapshot", "apply", "recover", "stack", "route", "verify")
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
