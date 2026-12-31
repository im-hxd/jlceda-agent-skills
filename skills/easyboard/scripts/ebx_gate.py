"""Install, check or restore the user-owned easyboard console entry point."""

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
NAME = "easyboard.exe" if WINDOWS else "easyboard"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def original_python(path):
    data = path.read_bytes()
    if WINDOWS:
        if not zipfile.is_zipfile(path):
            raise ValueError("无法识别的 Windows 启动器")
        with zipfile.ZipFile(path) as archive:
            script = archive.read("__main__.py")
        head = data.rsplit(b"#!", 1)[-1].splitlines()[0]
    else:
        script = data
        head = data.splitlines()[0].removeprefix(b"#!")
    if b"from easyboard.cli import main" not in script or b"ebx_cli" in script:
        raise ValueError("仅支持 EasyBoard 的 Python 控制台启动器，拒绝覆盖其他程序")
    return Path(head.decode("utf-8").strip().strip('"'))


def make_launcher(target, python):
    # Embed only an absolute path. Updating files in that Skill takes effect on next launch.
    code = (
        "import sys, os\n"
        f"root = {ascii(str(HERE))}\n"
        "if not os.path.isfile(os.path.join(root, 'ebx_cli.py')):\n"
        "    sys.exit('[EBX] Missing ebx_cli.py: ' + root)\n"
        "sys.path.insert(0, root)\n"
        "from ebx_cli import main\n"
        "sys.exit(main())\n"
    )
    if WINDOWS:
        try:
            try:
                from distlib.scripts import ScriptMaker
            except ImportError:
                from pip._vendor.distlib.scripts import ScriptMaker
        except ImportError as e:
            raise ValueError("请用带 pip 的 Python 安装入口") from e
        maker = ScriptMaker(None, str(target.parent))
        maker.executable = subprocess.list2cmdline([str(python)])
        maker.variants = {""}
        maker.script_template = code.replace("%", "%%")
        maker.make("easyboard = ebx_cli:main", {"interpreter_args": ["-I", "-B"]})
    else:
        shell = f'#!/bin/sh\nexec {shlex.quote(str(python))} -I -B -c {shlex.quote(code)} "$@"\n'
        target.write_text(shell, encoding="utf8")
        target.chmod(0o755)


def probe(path):
    subprocess.run([str(path), "ebx", "doctor"], check=True, timeout=30)


def manage(action, path, python=None):
    path = path.absolute()
    if path.name.lower() != NAME or path.is_symlink() or not path.is_file():
        raise ValueError("请用 --entry 指定本用户可写的 EasyBoard 启动文件本体")
    state = path.with_name(path.name + ".ebx.json")
    if state.is_symlink():
        raise ValueError("拒绝使用链接状态文件")
    record = json.loads(state.read_text(encoding="utf8")) if state.exists() else None
    current = digest(path)
    managed = record and current == record["launcher"]
    if managed:
        original = record["original"]
        if len(original) != 64 or any(c not in "0123456789abcdef" for c in original):
            raise ValueError("无效的备份摘要")
    elif action == "install":
        original = current
    else:
        raise ValueError(f"{path} 未接管或启动器已变化，请核对 PATH 和上游更新")
    backup = path.with_name(path.name + "." + original[:16] + ".bak")
    if backup.is_symlink() or (backup.exists() and digest(backup) != original):
        raise ValueError("备份校验失败，拒绝覆盖")
    if managed:
        if not backup.is_file():
            raise ValueError("缺少原版备份")
        if action == "uninstall":
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                restored = Path(tmp) / NAME
                shutil.copy2(backup, restored)
                if digest(restored) != original or digest(path) != current:
                    raise ValueError("文件已变化，停止恢复")
                os.replace(restored, path)
            state.unlink()
            print("已恢复原版", path, original)
            return
        if action == "status" or (record["scripts"] == str(HERE) and not python):
            print("入口", path, "备份", backup)
            probe(path)
            if record["scripts"] != str(HERE):
                raise ValueError("命令指向另一份 Skill，请从目标目录运行 install")
            return
    source = backup if managed else path
    embedded = original_python(source)
    py = python or os.getenv("EBX_PYTHON") or embedded
    if not Path(py).is_absolute() or not Path(py).is_file():
        raise ValueError("请用 --python 指定已安装 EasyBoard 的 Python 绝对路径")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        candidate = Path(tmp) / NAME
        make_launcher(candidate, py)
        probe(candidate)
        info = dict(original=original, launcher=digest(candidate), scripts=str(HERE), python=str(py))
        staged = Path(tmp) / "state.json"
        staged.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
        if not backup.exists():
            with path.open("rb") as src, backup.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            shutil.copystat(path, backup)
        if digest(backup) != original or digest(path) != current:
            raise ValueError("安装中检测到文件变化，未切换入口")
        rollback = Path(tmp) / "previous"
        shutil.copy2(path, rollback)
        os.replace(candidate, path)
        try:
            probe(path)
            os.replace(staged, state)
        except BaseException:
            os.replace(rollback, path)
            raise
    print("已启用 EBX", path, "原版备份", backup)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "uninstall"))
    parser.add_argument("--entry", default=shutil.which("easyboard"))
    parser.add_argument("--python", help="EasyBoard interpreter for install")
    args = parser.parse_args()
    if not args.entry:
        parser.error("PATH 中未找到 easyboard")
    try:
        manage(args.action, Path(args.entry), args.python)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
    ) as e:
        sys.exit(f"[EBX] {e}")


if __name__ == "__main__":
    main()
