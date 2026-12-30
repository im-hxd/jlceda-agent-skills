"""Command adapter for one installed EasyBoard CLI. Never starts the original launcher."""

import inspect
import sys
from contextlib import contextmanager
from pathlib import Path

import ebx

NEXT = (
    "先核对实际图页与摆位，再用 easyboard ebx snapshot PROJECT BOARD before.json，"
    "按实际物理层和网络编写 job.json，运行 easyboard route before.json job.json patch.json。"
    "复核后才可用 easyboard ebx apply ... --write。"
)
HANDLERS = ("cmd_build", "cmd_plan_pages", "cmd_plan", "cmd_reroute")


def note(message):
    print("[EBX]", message, file=sys.stderr, flush=True)


def compatible(cli):
    # The upstream parser binds handler globals each time main() is called.
    src = "".join(inspect.getsource(cli.main).split())
    if any(f"fn={name})" not in src for name in HANDLERS) or "returna.fn(a)" not in src:
        raise RuntimeError("EasyBoard 命令分派已变化，停止调用，请更新 EBX 适配器")
    if "route=nota.no_route" not in "".join(inspect.getsource(cli.cmd_build).split()):
        raise RuntimeError("无法确认上游关闭布线的接口")
    ebx.upstream()


def denied(_):
    note("已拦截上游整板自动布线，未启动编辑器。" + NEXT)
    return 2


@contextmanager
def guarded(cli):
    original = {key: getattr(cli, key) for key in HANDLERS}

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
        if DesignSpec.load(Path(a.spec), project_name=getattr(a, "project", None)).layout == "manual":
            raise ValueError("手工坐标请使用限定范围的原生编辑，禁止自动重排")
        handler = original["cmd_plan_pages" if stage == "plan-pages" else "cmd_build"]
        with ebx.enhanced_planner() as calls:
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
        note("build 强制关闭上游布线，plan 只做摆位，reroute 不可用。增强命令见 easyboard ebx --help。")
    with guarded(cli), ebx.routing_disabled():
        return cli.main(argv)


def main():
    try:
        return dispatch(sys.argv[1:])
    except Exception as exc:
        note(f"停止，未回退到原版。请核对工程状态。{exc}")
        return 2
