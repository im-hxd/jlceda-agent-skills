"""Command adapter for one installed EasyBoard CLI. Never starts the original launcher."""

import inspect
import ast
import textwrap
import json
import sys
from contextlib import contextmanager
from pathlib import Path

import ebx

NEXT = (
    "先核对实际图页与摆位，再用 easyboard ebx snapshot PROJECT BOARD before.json，"
    "按实际物理层和网络编写 job.json，运行 easyboard route before.json job.json patch.json。"
    "整板写入前复核全部 PNG，使用 easyboard ebx apply ... --spec spec.json --review-dir 本次运行目录 --write。"
)
HANDLERS = ("cmd_build", "cmd_plan_pages", "cmd_plan", "cmd_reroute")


def note(message):
    print("[EBX]", message, file=sys.stderr, flush=True)


def compatible(cli):
    # The upstream parser binds handler globals each time main() is called.
    def nodes(fn):
        return list(ast.walk(ast.parse(textwrap.dedent(inspect.getsource(fn)))))

    main = nodes(cli.main)
    handlers = {
        n.value.id
        for n in main
        if isinstance(n, ast.keyword) and n.arg == "fn" and isinstance(n.value, ast.Name)
    }
    if not set(HANDLERS) <= handlers or not any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "fn"
        for n in main
    ):
        raise RuntimeError("EasyBoard 命令分派已变化，请检查适配器")
    routes = [
        n.value for n in nodes(cli.cmd_build) if isinstance(n, ast.keyword) and n.arg == "route"
    ]
    if not routes or not all(
        isinstance(v, ast.UnaryOp)
        and isinstance(v.op, ast.Not)
        and isinstance(v.operand, ast.Attribute)
        and v.operand.attr == "no_route"
        for v in routes
    ):
        raise RuntimeError("无法确认上游关闭布线的接口")
    ebx.upstream()


def denied(_):
    note("已拦截上游整板自动布线，未启动编辑器。" + NEXT)
    return 2


@contextmanager
def guarded(cli):
    original = {key: getattr(cli, key) for key in (*HANDLERS, "cmd_sim")}

    def estimate(a):
        from easyboard import sim
        from ebxlib import simulation

        if sim.find_ngspice():
            return original["cmd_sim"](a)
        if not a.parts:
            note("无 ngspice，离线估算请提供 --parts 和同版 --symbols")
            return 2
        spec = cli.DesignSpec.load(a.spec)
        parts = cli.read_part_records(a.parts, spec)
        symbols = None
        if a.symbols:
            step = ebx.read(a.symbols)
            if step.get("name") != "symbol_geometry" or step.get("ok") is not True:
                raise ValueError("需要成功的原生符号记录")
            symbols = step["output"]
        print(json.dumps(simulation.dc(spec, parts, symbols), ensure_ascii=False, indent=2))
        note("仅直流估算，未运行仿真")
        return 2

    def draw(a):
        from easyboard.design.spec import DesignSpec

        stage = getattr(a, "stage", "plan-pages")
        if stage == "route":
            return denied(a)
        if stage not in ("board", "schematic", "layout", "plan-pages"):
            raise ValueError("不支持的绘图阶段")
        a.no_route = True
        if stage == "layout":
            note("仅布局，禁用上游布线。")
            return original["cmd_build"](a)
        note(f"{stage} 使用增强排版和逐页几何检查，禁用上游布线。")
        if (
            DesignSpec.load(Path(a.spec), project_name=getattr(a, "project", None)).layout
            == "manual"
        ):
            raise ValueError("手工坐标请使用限定范围的原生编辑，禁止自动重排")
        handler = original["cmd_plan_pages" if stage == "plan-pages" else "cmd_build"]
        with ebx.enhanced_planner(a.spec) as calls:
            code = handler(a)
            if not code and not calls:
                raise RuntimeError("上游未调用增强排版，请检查实际工程状态")
        if not code and stage == "board":
            note("构建到布局为止，布线和交付尚未完成。" + NEXT)
        return code

    def placement(a):
        if a.stage != "placement":
            note("离线 plan 仅生成摆位，铜层和走线请用 easyboard route。")
        a.stage = "placement"
        return original["cmd_plan"](a)

    try:
        cli.cmd_build = cli.cmd_plan_pages = draw
        cli.cmd_sim = estimate
        cli.cmd_plan = placement
        cli.cmd_reroute = denied
        yield
    finally:
        for key, value in original.items():
            setattr(cli, key, value)


def dispatch(argv):
    from easyboard import cli

    if hasattr(cli, "_utf8_console"):
        cli._utf8_console()
    if argv[:1] == ["route"]:
        return ebx.run(argv)
    if argv[:1] == ["ebx"]:
        if argv[1:2] in (["doctor"], ["build"]):
            compatible(cli)
        if argv[1:2] == ["doctor"]:
            print("[EBX] 命令入口已启用", Path(__file__).resolve())
        return ebx.run(argv[1:])
    compatible(cli)
    if "-h" in argv or "--help" in argv:
        note(
            "build 强制关闭上游布线，plan 只做摆位，reroute 不可用。增强命令见 easyboard ebx --help。"
        )
    from ebxlib import projects, editor

    with guarded(cli), ebx.routing_disabled(), projects.targets(cli), editor.live_commands(cli):
        return cli.main(argv)


def main():
    try:
        return dispatch(sys.argv[1:])
    except Exception as exc:
        note(f"停止，未回退到原版。请核对工程状态。{exc}")
        return 2
