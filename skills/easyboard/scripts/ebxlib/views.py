"""Native editor exports and per-image review receipts. No GUI automation."""

import json
import hashlib
import sys
from pathlib import Path


def digest(path):
    data = path.read_bytes()
    if (
        not data.startswith(b"\x89PNG\r\n\x1a\n")
        or data[12:16] != b"IHDR"
        or data[-8:] != b"IEND\xaeB\x60\x82"
    ):
        raise ValueError(f"原生 PNG 无效或不完整 {path}")
    return hashlib.sha256(data).hexdigest()


def receipt(directory, kind, uid, files):
    entries = {}
    for image in files:
        path = Path(image).resolve(strict=True)
        name = path.relative_to(directory.resolve()).as_posix()
        entries[name] = digest(path)
        print("[EBX] 主模型请实际打开", path, file=sys.stderr)
    if not uid or not entries or len(entries) != len(files):
        raise ValueError("原生图像缺失或重名")
    prefix = directory / f"ebx-{kind}"
    for suffix, value in [
        ("images", dict(uuid=uid, files=entries)),
        ("visual", {key: dict(ok=False, notes="") for key in entries}),
    ]:
        with Path(f"{prefix}-{suffix}.json").open("x", encoding="utf8") as out:
            json.dump(value, out, ensure_ascii=False, indent=2)
    print(
        f'[EBX] 待看图，逐图填写 {prefix}-visual.json 并执行 easyboard ebx audit-images "{directory}"',
        file=sys.stderr,
    )


def capture_pcb(sess, ids, directory):
    path = directory.resolve() / "pcb-native.png"
    if path.exists() or path.is_symlink():
        raise ValueError("请使用新的导出路径")
    uid = ids["pcbUuid"]
    info = sess.invoke(
        str(Path(__file__).with_name("capture.js")),
        dict(pcbUuid=uid, imagePath=path.as_posix()),
        180000,
    )
    if info["pcbUuid"] != uid or info["size"] != path.stat().st_size:
        raise ValueError("PCB 导出目标或文件长度不符")
    receipt(directory, "pcb", uid, [path])


def audit(directory):
    errors = []
    ids = {}
    for name, key in [("export.json", None), ("report.json", "ids"), ("saved.json", "meta")]:
        source = directory / name
        if source.exists():
            obj = json.loads(source.read_text("utf8"))
            ids = obj[key] if key else obj
            break
    for kind in ["pcb", "sch"]:
        prefix = directory / f"ebx-{kind}"
        manifest = Path(f"{prefix}-images.json")
        if kind == "sch" and not manifest.exists() and not (directory / "export.json").exists():
            continue
        images = json.loads(manifest.read_text("utf8"))
        notes = json.loads(Path(f"{prefix}-visual.json").read_text("utf-8-sig"))
        if images["uuid"] != ids.get("pcbUuid" if kind == "pcb" else "schematicUuid"):
            raise ValueError("图片与工程文档 UUID 不匹配")
        if not images["uuid"] or not images["files"] or set(notes) != set(images["files"]):
            raise ValueError("视觉复审条目不完整")
        for name, sha in images["files"].items():
            path = (directory / name).resolve(strict=True)
            row = notes[name]
            if not path.is_relative_to(directory.resolve()) or digest(path) != sha:
                raise ValueError(f"图片已变化 {name}")
            if (
                row.get("ok") is not True
                or not isinstance(row.get("notes"), str)
                or not row["notes"].strip()
            ):
                errors.append(f"待模型实际看图并记录观察 {name}")
    return errors


def export(path, board, directory):
    from . import editor
    from easyboard.pipeline import schematic_check

    if (
        path.suffix.lower() != ".eprj3"
        or not path.is_file()
        or directory.resolve().is_relative_to(path.parent)
    ):
        raise ValueError("需要已存在的本地工程和工程外的新导出目录")
    directory.mkdir(parents=True, exist_ok=False)
    with editor.opened(editor.connect(), path, reuse_user=True) as session:
        ids = session.invoke("find_board", {"board": board})
        if ids["boardName"] != board:
            raise ValueError("目标板不符")
        (directory / "export.json").write_text(json.dumps(ids, ensure_ascii=False), encoding="utf8")
        result = schematic_check(session, directory, ids["pageUuid"], "schematic")
        if result.get("ebxSheet") != {
            "uuid": ids["schematicUuid"],
            "count": len(result["imageFiles"]),
        }:
            raise ValueError("导出图页数量或关联原理图不符")
        receipt(directory, "sch", ids["schematicUuid"], result["imageFiles"])
        capture_pcb(session, ids, directory)
