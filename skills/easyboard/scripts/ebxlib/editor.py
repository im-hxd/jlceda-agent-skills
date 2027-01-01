"""Lazy, bounded startup. Offline commands never enter this module's connection path."""

import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path


def launch(exe):
    exe = str(exe)
    if sys.platform == "darwin" and ".app/" in exe:
        subprocess.Popen(["open", "-g", "-j", "-a", exe.split(".app/")[0] + ".app"])
        return
    opts = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        opts.update(
            startupinfo=startup,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
        )
    else:
        opts["start_new_session"] = True
    subprocess.Popen([exe], **opts)


def ready(cli, timeout=90):
    from easyboard.eda import diagnose
    from easyboard.eda.cli import EdaError

    deadline = time.monotonic() + timeout

    def connected():
        try:
            reply = cli.run(["doctor"], timeout_s=min(8, max(1, deadline - time.monotonic())))
            if isinstance(reply, dict) and reply.get("connected") is True:
                if reply.get("versionMatch") is False:
                    raise ValueError("EDA 客户端与 CLI 版本不一致，保留会话，停止写入")
                return True
            return False
        except (OSError, EdaError, subprocess.SubprocessError):
            return False

    if connected():
        return cli
    if not diagnose._running(cli.executable):
        print("[EBX] 客户端未运行，尝试后台启动一次。", file=sys.stderr)
        launch(cli.executable)
    while time.monotonic() < deadline:
        time.sleep(min(1.5, max(0, deadline - time.monotonic())))
        if connected():
            return cli
    raise RuntimeError("未连接到 EDA，请检查登录、更新或权限提示。没有重启、改模式或清理会话。")


def connect(executable=None):
    from easyboard.eda.cli import EdaCli

    return ready(EdaCli.find(executable))


def user_session(cli, path, reuse_user):
    active = [
        s
        for s in cli.sessions()
        if s.get("status") == "alive" and s.get("path") and Path(s["path"]).resolve() == path
    ]
    if active:
        if not reuse_user or len(active) != 1 or active[0].get("origin") != "user":
            raise ValueError("工程被占用，保留原会话，不创建副本")
        print("[EBX] 复用同路径用户会话，可能切换编辑器内标签。", file=sys.stderr)
        return active[0]["sessionId"]
    return None


@contextmanager
def opened(cli, path, *, reuse_user=False, visible=False):
    # Never close, steal or silently replace an occupied CLI session.
    from easyboard.eda.cli import Session

    sid = user_session(cli, path, reuse_user)
    if sid:
        with Session(cli, path=str(path), headless=True, keep_open=True, reuse_id=sid) as session:
            yield session
    else:
        with cli.session(path=str(path), headless=not visible) as session:
            yield session


@contextmanager
def live_commands(cli):
    """Only activate on real upstream editor entry points, never on parse/help."""
    from contextlib import ExitStack
    from unittest.mock import patch
    from functools import wraps

    def wrap(fn):
        @wraps(fn)
        def command(args):
            find = cli.EdaCli.find

            def online(*params, **kw):
                client = ready(find(*params, **kw))
                client.claim = lambda path: (
                    user_session(client, Path(path).resolve(), True) if path else None
                )
                return client

            with patch.object(cli.EdaCli, "find", staticmethod(online)):
                return fn(args)

        return command

    with ExitStack() as stack:
        for name in (
            "cmd_sim",
            "cmd_release",
            "cmd_parts",
            "cmd_pins",
            "cmd_boards",
            "cmd_inspect",
            "cmd_datasheet",
            "cmd_review",
        ):
            if hasattr(cli, name):
                stack.enter_context(patch.object(cli, name, wrap(getattr(cli, name))))
        yield
