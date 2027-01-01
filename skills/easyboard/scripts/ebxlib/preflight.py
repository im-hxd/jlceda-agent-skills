"""Offline, fail-closed binding between a draft review and an EBX schematic write."""

import hashlib
import json
import re
import sys
from pathlib import Path

from . import overview, sheets

REVIEW = "draft-review.json"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def save(path, value):
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)


def inputs(source, step, devices, plan, variant):
    return dict(
        spec=digest(source),
        symbols=digest(step),
        devices=digest(devices),
        plan=digest(plan),
        variant=variant,
    )


def emit(folder, source, step, devices, plan, variant=0, history=()):
    """The only generated decisions are pending, including after a rejected round."""
    save(folder / "draft.json", plan)
    save(folder / "draft-parts.json", devices)
    overview.preview(plan, folder, review=True)
    pages = []
    for i, page in enumerate(plan["pages"], 1):
        image = folder / f"map-{i:02d}.png"
        pages.append(
            dict(
                name=page["name"],
                image=image.name,
                sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                code="",
                ok=None,
                notes="",
            )
        )
    record = dict(
        inputs=inputs(source, step, devices, plan, variant),
        history=list(history),
        pages=pages,
        pagination="",
    )
    save(folder / REVIEW, record)
    print(
        f"[EBX] 主模型逐页查看 map-*.png，填写 {folder / REVIEW}。code 填图中 PAGE CODE，notes 写明位号或区名及观察，"
        "多页说明 pagination。不合理填 ok=false 后执行 easyboard ebx precheck SPEC 预排目录 自动重排。"
        "通过后构建须带 --preview 预排目录。",
        file=sys.stderr,
    )


def geometry(spec, step):
    if step.get("name") != "symbol_geometry" or step.get("ok") is not True:
        raise ValueError("需要成功的 symbol_geometry 步骤")
    return {part.ref: step["output"][part.lcsc] for part in spec.parts}


def concrete(note, page):
    if not isinstance(note, str) or not note.strip():
        return False
    # Require one actual page landmark and an observation beyond the landmark.
    anchors = [p["ref"] for p in page["parts"]] + [z["heading"] for z in page["zones"]]
    for anchor in anchors:
        match = re.search(r"(?<![A-Za-z0-9])" + re.escape(anchor) + r"(?![A-Za-z0-9])", note)
        if match and len(re.findall(r"\w", note[: match.start()] + note[match.end() :])) >= 4:
            return True
    return False


def validate_pages(folder, record, plan):
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("预排复核需要 Pillow，先检查 easyboard ebx doctor 所示的 Python") from exc
    items = record.get("pages")
    pages = plan["pages"]
    if not isinstance(items, list) or not pages or len(items) != len(pages):
        raise ValueError("预排记录未覆盖全部图页")
    codes = [str(t.get("code", "")).strip() for t in items if isinstance(t, dict)]
    if len(codes) != len(pages) or any(not re.fullmatch(r"[1-9][0-9]{4}", s) for s in codes):
        raise ValueError("预排待复核，主模型须逐页看图并填写图中五位 PAGE CODE 到 code")
    notes = set()
    rejected = False
    for i, (entry, page, render) in enumerate(
        zip(items, pages, overview.maps(plan, codes), strict=True), 1
    ):
        file = folder / f"map-{i:02d}.png"
        if (
            not isinstance(entry, dict)
            or entry.get("name") != page["name"]
            or entry.get("image") != file.name
            or not file.is_file()
            or entry.get("sha256") != hashlib.sha256(file.read_bytes()).hexdigest()
        ):
            raise ValueError(f"{file.name} 缺失、内容或页序发生变化，请重新预排")
        with Image.open(file) as img:
            if (
                img.format != "PNG"
                or img.size != render.size
                or img.mode != render.mode
                or img.tobytes() != render.tobytes()
            ):
                raise ValueError(f"{file.name} 与当前渲染不一致，请先核对本页 PAGE CODE 和预排版本")
        note = entry.get("notes")
        if type(entry.get("ok")) is not bool or not concrete(note, page) or note.strip() in notes:
            raise ValueError(
                f"{file.name} 待复核，主模型须实际看图，逐页填写不同的 notes（本页位号或区名与观察）和布尔 ok"
            )
        notes.add(note.strip())
        rejected |= not entry["ok"]
    if (
        not rejected
        and len(pages) > 1
        and (not isinstance(record.get("pagination"), str) or not record["pagination"].strip())
    ):
        raise ValueError("多页预排须填写 pagination，说明合页评估或用户指定的分页要求")
    return rejected


def score(plan):
    pages = plan["pages"]
    sequence = [
        int(z["number"])
        for p in pages
        for z in sorted(p["zones"], key=lambda z: (-z["y"] - z["height"], z["x"]))
    ]
    jumps = sum(abs(a - b) for a, b in zip(sequence, sequence[1:]))
    fill = [p["metrics"]["zoneFill"] for p in pages]
    return len(pages), jumps, max(fill) - min(fill)


def reflow(folder, spec, source, step, devices, plan, history):
    """Rank distinct alternatives without relaxing hard constraints or self-approving."""
    dest = folder / "reflow"
    if dest.exists():
        raise ValueError(f"本轮已退回，请查阅 {dest} 或修改 blocks 后在新目录预排")
    geom = geometry(spec, step)
    history = [*history, digest(plan["pages"])]
    candidates = []
    for variant in range(1, 9):
        if variant >= 6 and (
            spec.layout == "pages" or not 2 <= plan["pagination"]["sections"] <= 9
        ):
            break
        try:
            trial = sheets.plan(
                spec,
                geom,
                spec.layout,
                spec.blocks,
                source=source,
                devices=devices,
                variant=variant,
            )
        except ValueError:
            continue
        if len(trial["pages"]) > len(plan["pages"]) or digest(trial["pages"]) in history:
            continue
        if any(
            p["metrics"]["overlaps"] or p["metrics"]["wiresThroughParts"] for p in trial["pages"]
        ):
            continue
        candidates.append((score(trial), variant, trial))
    if not candidates:
        save(folder / "rejected.json", {"history": history})
        raise ValueError(
            "没有新的等页或更少页方案。主模型按观察调整 blocks，再用原 symbol_geometry.json 在新目录预排，禁止直接放行"
        )
    _, variant, next_plan = min(candidates, key=lambda item: (item[0], item[1] == 5, item[1]))
    dest.mkdir()
    save(dest / "symbol_geometry.json", step)
    emit(dest, source, step, devices, next_plan, variant, history)
    raise ValueError(f"已自主重排至 {dest}，新方案须重新逐页看图。未写工程")


class Approval:
    def __init__(self, folder, spec_path, spec):
        if not folder:
            raise ValueError(
                "缺少 --preview 目录。先执行 easyboard ebx preview SPEC draft-01，主模型看图并填写 draft-review.json 后再构建"
            )
        root = Path(folder).resolve(strict=True)
        if (root / "rejected.json").exists():
            raise ValueError("此预排已退回，请调整 blocks 后重新预排")
        if (root / "reflow").exists():
            raise ValueError("此预排已退回，请使用重新复核的 reflow 目录")
        self.spec = spec
        self.path = Path(spec_path)
        source = read(self.path)
        if not (root / REVIEW).is_file():
            raise ValueError("缺少 draft-review.json，请用最新版 ebx preview 重新预排并看图")
        record = read(root / REVIEW)
        self.variant = record["inputs"]["variant"]
        if type(self.variant) is not int or self.variant not in range(9):
            raise ValueError("无效预排方案")
        step = read(root / "symbol_geometry.json")
        devices = read(root / "draft-parts.json")
        plan = read(root / "draft.json")
        self.keys = inputs(source, step, devices, plan, self.variant)
        if record["inputs"] != self.keys:
            raise ValueError("规格、几何、器件或预排计划已变化，须重新预排复核")
        self.geom = digest(geometry(spec, step))
        expected = sheets.plan(
            spec,
            geometry(spec, step),
            spec.layout,
            spec.blocks,
            source=source,
            devices=devices,
            variant=self.variant,
        )
        self.verify_plan(expected)
        if validate_pages(root, record, plan):
            reflow(root, spec, source, step, devices, plan, record["history"])
        self.root = root
        self.proof = dict(review=digest(record), plan=self.keys["plan"], variant=self.variant)

    def current(self):
        """Do not let a concurrent edit or rejection pass during editor startup."""
        if (
            digest(read(self.path)) != self.keys["spec"]
            or digest(read(self.root / REVIEW)) != self.proof["review"]
            or (self.root / "rejected.json").exists()
            or (self.root / "reflow").exists()
        ):
            raise ValueError("预排复核或规格已变化，停止写入并重新核实")

    def verify_geometry(self, symbols, devices):
        spec = self.spec
        if digest({p.ref: symbols[p.lcsc] for p in spec.parts}) != self.geom:
            raise ValueError("实时符号几何已变化，须重新预排复核")
        source = read(self.path)
        if digest(source) != self.keys["spec"]:
            raise ValueError("规格已变化，须重新预排复核")
        if sheets.zone_style.selection(source) == "bluegray":
            self.verify_plan(
                sheets.plan(
                    spec,
                    {p.ref: symbols[p.lcsc] for p in spec.parts},
                    spec.layout,
                    spec.blocks,
                    source=source,
                    devices=devices,
                    variant=self.variant,
                )
            )

    def verify_plan(self, plan):
        if digest(read(self.path)) != self.keys["spec"] or digest(plan) != self.keys["plan"]:
            raise ValueError("当前规格或实际排版与预排复核不一致，请按最新符号和型号重新预排")
        if any(
            p["metrics"]["overlaps"] or p["metrics"]["wiresThroughParts"] for p in plan["pages"]
        ):
            raise ValueError("预排存在重叠或穿件")
