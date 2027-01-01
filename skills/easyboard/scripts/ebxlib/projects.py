"""Resolve one local target before EasyBoard chooses a destructive or creative operation."""

from functools import wraps
import hashlib
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from unittest.mock import patch

from . import editor, views

INSPECT = str(Path(__file__).with_name("inspect_target.js"))
KEYS = ("projectUuid", "boardName", "schematicUuid", "pcbUuid")


def identity(ids):
    if any(not ids.get(k) for k in KEYS):
        raise ValueError("板子或关联文档不完整")
    return {k: ids[k] for k in KEYS}


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def record_path(spec, runs):
    key = hashlib.sha256(os.path.normcase(str(spec.resolve())).encode()).hexdigest()
    return runs / ".ebx-targets" / (key + ".json")


def remember(t, ids):
    dest = t["record"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=dest.parent, delete=False, encoding="utf8") as tmp:
        json.dump(
            dict(name=t["name"], path=str(t["path"]), ids=identity(ids)), tmp, ensure_ascii=False
        )
    os.replace(tmp.name, dest)


def history(runs, name):
    # Legacy reports are hints only. Never use a project name alone to choose a board.
    for file in runs.glob("*/report.json"):
        try:
            report = read(file)
            if report.get("project") != name or not report.get("ids"):
                continue
            for step in report.get("steps", []):
                if step.get("name") == "environment":
                    root = (step.get("output") or {}).get("projectRoot")
                    if root:
                        yield Path(root) / name / (name + ".eprj3")
        except (OSError, ValueError, AttributeError, TypeError):
            continue


def locate(spec, runs, name, project, root, sessions):
    record = record_path(spec, runs)
    saved = read(record) if record.exists() else {}
    if saved.get("name") != name:
        saved = {}
    explicit = project.get("path")
    if "path" in project:
        if not isinstance(explicit, str) or not explicit.strip():
            raise ValueError("project.path 应指向现有 .eprj3")
        path = (spec.parent / explicit).resolve(strict=True)
        if path.suffix.lower() != ".eprj3" or not path.is_file():
            raise ValueError("project.path 需指定现有 .eprj3 文件")
        if saved and path != Path(saved["path"]):
            saved = {}
    else:
        candidates = set()
        for s in sessions:
            if s.get("status") == "alive" and s.get("path"):
                entry = Path(s["path"])
                if entry.name.casefold() == (name + ".eprj3").casefold():
                    candidates.add(entry.resolve())
        for folder in (spec.resolve().parent, Path.cwd(), root):
            if folder:
                for f in (folder / (name + ".eprj3"), folder / name / (name + ".eprj3")):
                    if f.is_file():
                        candidates.add(f.resolve())
        candidates.update(p.resolve() for p in history(runs, name) if p.is_file())
        if saved:
            candidates.add(Path(saved["path"]).resolve())
        if len(candidates) > 1:
            raise ValueError(
                "同名工程不唯一，请用 project.path 指定 " + str(sorted(map(str, candidates)))
            )
        path = next(iter(candidates), None)
        if path and not path.is_file():
            raise ValueError("已绑定工程失效，禁止自动重建")
    return dict(path=path, record=record, name=name, prior=saved.get("ids", {}))


def choose(info, board, prior, new_board=False):
    if not info.get("projectUuid") or prior and info["projectUuid"] != prior["projectUuid"]:
        raise ValueError("工程 UUID 不符")
    boards = info["boards"]
    if new_board:
        taken = {b["boardName"].casefold() for b in boards}
        taken.update(n.casefold() for n in info.get("documentNames", []))
        if not board.strip() or any(
            (board + suffix).casefold() in taken for suffix in ("", "_SCH", "_PCB")
        ):
            raise ValueError("新增板必须明确指定未使用的 project.board")
        return {"projectUuid": info["projectUuid"], "boardName": board}
    board = board or prior.get("boardName")
    options = [b for b in boards if not board or b["boardName"] == board]
    if len(options) != 1:
        raise ValueError(
            "请指定唯一已有 project.board，现有 " + str([b["boardName"] for b in boards])
        )
    ids = identity(dict(options[0], projectUuid=info["projectUuid"]))
    if prior and ids["boardName"] == prior["boardName"] and ids != prior:
        raise ValueError("同名板关联的原理图或 PCB 已更换，需重新核对绑定")
    return ids


def resolve(client, specfile, runs, spec, root, target=None):
    project = read(specfile)["project"]
    t = locate(specfile, runs, spec.name, project, root, client.sessions())
    path = t["path"]
    if not path:
        if target != "new-project" or not root:
            raise ValueError(
                "未识别到同名本地工程，请提供 project.path。仅明确新建时用 --target new-project"
            )
        path = (root / spec.name / (spec.name + ".eprj3")).resolve()
        if path.parent.exists():
            raise ValueError("工程目录已存在，不能在其中新建")
        if spec.board_name and spec.board_name != "Board1":
            raise ValueError("新工程首板由编辑器命名，请省略 project.board 后核对返回的实际板名")
        t.update(path=path, expected={"boardName": spec.board_name} if spec.board_name else {})
        return t
    if target == "new-project":
        raise ValueError(f"工程已存在 {path}，禁止另建同名工程")
    if path.parent.name != path.stem:
        raise ValueError("上游构建要求 工程名/工程名.eprj3，无法安全定位此路径，未创建副本")
    with editor.opened(client, path, reuse_user=True) as session:
        info = session.invoke(INSPECT, {})
    t["expected"] = choose(info, spec.board_name, t["prior"], target == "new-board")
    return t


def check_blank(session, ids, stage):
    if stage != "layout" and session.invoke(INSPECT, dict(ids, blank=True), 180000) is not True:
        raise ValueError("已有原理图内容。局改请保留原图，授权整图重排后才可 --target modify")
    if stage != "schematic":
        state = session.invoke("pcb_pads", dict(pcbUuid=ids["pcbUuid"], inventory=True))
        if any(state[k] for k in ("pads", "outline", "lines", "vias", "graphics")):
            raise ValueError("已有 PCB 内容，未授权重排，停止")


def run_bound(cli, a, handler, preview=None):
    from easyboard import pipeline

    spec = cli.DesignSpec.load(
        a.spec, project_name=a.project, power_pour=getattr(a, "power_pour", None)
    )
    path = Path(a.spec)
    if a.project and a.project != read(path)["project"]["name"] and "path" in read(path)["project"]:
        raise ValueError("--project 与 project.path 冲突")
    initial = a.stage
    implicit = a.target is None
    if a.keep_open and not a.show:
        raise ValueError("禁止保留不可见占用。需要保留窗口时显式使用 --show")
    if implicit and a.relayout:
        raise ValueError("清除重排须明确 --target modify --relayout")
    if a.target == "new-board" and a.stage != "board":
        raise ValueError("只有整板阶段支持在已有工程内新增板")
    if a.stage == "layout" and a.target not in (None, "modify"):
        raise ValueError("布局只适用于已有板")
    if initial in ("board", "schematic"):
        from .preflight import Approval

        if a.project and a.project != read(path)["project"]["name"]:
            raise ValueError("请在规格中指定实际工程名后重新预排")
        a.ebx_approval = Approval(preview, path, spec)
    client = editor.connect(a.cli)
    t = resolve(client, path, Path(a.runs), spec, cli.default_project_root(), a.target)
    project = t["path"]
    expected = t["expected"]
    spec.name = project.stem
    if expected:
        spec.board_name = expected["boardName"]
    a.target = a.target or "modify"
    a.decide = a.decide or "agent"
    print("[EBX]", a.target, project, expected.get("boardName", ""), file=sys.stderr)
    session_factory = client.session
    active = None
    seen = False

    @contextmanager
    def scoped_session(*args, **kwargs):
        nonlocal active
        with session_factory(*args, **kwargs) as session:
            active = session
            invoke = session.invoke

            def checked(script, *params, **kw):
                nonlocal seen
                if script in ("find_board", "create_project", "add_board"):
                    if (
                        script
                        != {
                            "modify": "find_board",
                            "new-project": "create_project",
                            "new-board": "add_board",
                        }[a.target]
                    ):
                        raise ValueError("上游操作与已绑定目标不符")
                    if script == "add_board":
                        current = choose(invoke(INSPECT, {}), spec.board_name, t["prior"], True)
                        if current != expected:
                            raise ValueError("新增板的工程发生变化")
                    ids = invoke(script, *params, **kw)
                    actual = identity(ids)
                    if any(actual[k] != v for k, v in expected.items()):
                        raise ValueError("实际工程、板名或关联 UUID 与预检不符，停止写入")
                    if implicit and not seen:
                        check_blank(session, ids, initial)
                    expected.update(actual)
                    remember(t, actual)
                    seen = True
                    return ids
                return invoke(script, *params, **kw)

            with patch.object(session, "invoke", checked):
                yield session

    def capture_after(fn):
        @wraps(fn)
        def execute(*args, **kwargs):
            report = fn(*args, **kwargs)
            if report.get("ok") and (not seen or identity(report["ids"]) != expected):
                raise ValueError("构建未核对目标，禁止继续")
            if report.get("ok") and a.stage in ("layout", "board"):
                directory = Path(report["runDir"])
                try:
                    if active and active.keep_open:
                        views.capture_pcb(active, expected, directory)
                    else:
                        with (
                            patch.object(client, "session", session_factory),
                            editor.opened(client, project) as session,
                        ):
                            if (
                                identity(
                                    session.invoke("find_board", {"board": expected["boardName"]})
                                )
                                != expected
                            ):
                                raise ValueError("核图前目标改变")
                            views.capture_pcb(session, expected, directory)
                except Exception as exc:
                    raise RuntimeError(
                        f"布局已执行，原生核图失败，禁止重放写入。用 ebx export 只读补导。{exc}"
                    ) from exc
            return report

        return execute

    def claim(path):
        if not path:
            return None
        if Path(path).resolve() != project:
            raise ValueError("上游工程路径偏离目标")
        return editor.user_session(client, project, True)

    with (
        patch.object(cli.DesignSpec, "load", staticmethod(lambda *args, **kw: spec)),
        patch.object(cli, "default_project_root", lambda: project.parent.parent),
        patch.object(pipeline, "default_project_root", lambda: project.parent.parent),
        patch.object(cli.EdaCli, "find", staticmethod(lambda *args, **kw: client)),
        patch.object(client, "claim", claim),
        patch.object(client, "session", scoped_session),
        patch.object(pipeline, "modify", capture_after(pipeline.modify)),
        patch.object(pipeline, "build", capture_after(pipeline.build)),
    ):
        if implicit and initial == "board":
            # Upstream modify(board) cannot place newly imported parts without clearing.
            a.stage = "schematic"
            with patch.object(a, "show", False):
                code = handler(a)
            if code or not seen:
                return code or 1
            a.stage = "layout"
        return handler(a)


@contextmanager
def targets(cli, preview=None):
    original = cli.cmd_build

    def bound(a):
        if a.stage not in ("board", "schematic", "layout"):
            return original(a)
        return run_bound(cli, a, original, preview)

    with patch.object(cli, "cmd_build", bound):
        yield
