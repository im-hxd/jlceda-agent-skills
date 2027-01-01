"""Give a visual model a cheap pre-write map and an index to full native PNGs."""

import sys
from math import ceil
from functools import lru_cache


def symbols(spec, *, devices=None):
    from . import editor

    codes = sorted({p.lcsc for p in spec.parts})
    with editor.connect().session(headless=True) as session:
        if devices is not None:
            devices.update(session.invoke("resolve_parts", dict(lcsc=codes), 180000))
        data = session.invoke("symbol_geometry", dict(lcsc=codes), 180000)
        missing = [
            code
            for code in codes
            if not {"fullBBox", "bodyBBox", "pins"} <= set(data.get(code) or {})
        ]
        if missing:
            raise ValueError(f"符号几何缺失 {missing}")
        return dict(name="symbol_geometry", ok=True, output=data)


def maps(plan, codes=None):
    """Reserve geometry only. No actual circuit representation or native acceptance."""
    from easyboard.design.sch_layout import SHEETS

    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise ValueError("预排复核需要 Pillow，请用 easyboard ebx doctor 所示 Python 安装后重试")

    @lru_cache(None)
    def font(size):
        for path in (
            "msyh.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "DejaVuSans.ttf",
        ):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
        return ImageFont.load_default()

    for i, page in enumerate(plan["pages"], 1):
        w, h = SHEETS[page["sheetSize"]]
        img = Image.new("RGB", (w * 2, h * 2), "white")
        draw = ImageDraw.Draw(img)

        def xy(x, y):
            return (round(x * 2), round((h - y) * 2))

        def rect(x, y, width, height, fill, outline=None):
            draw.rectangle([xy(x, y + height), xy(x + width, y)], fill, outline, width=2)

        rect(20, 20, w - 40, h - 40, None, "#afbdc6")
        rect(w - 740, 25, 715, 175, "#eff3f6")
        draw.text(
            xy(w - 720, 163),
            f"EBX   /   LAYOUT STUDY      {i:02d} / {len(plan['pages']):02d}",
            fill="#334b61",
            font=font(34),
        )
        draw.text(
            xy(w - 720, 108),
            f"{page['sheetSize']}     {len(page['parts'])} parts     {len(page['zones'])} zones     |     NOT A SCHEMATIC",
            fill="#416078",
            font=font(24),
        )
        if codes is not None:
            # Keep the visual check inside the reserved title block, off the actual EDA sheet.
            draw.text(
                xy(w - 720, 65), f"PAGE CODE    {codes[i - 1]}", font=font(40), fill="#123d54"
            )
        for z in page["zones"]:
            x, y, width, height = (z[k] for k in ("x", "y", "width", "height"))
            rect(x, y, width, height, "#fafcfd", "#65819a")
            if z["zoneStyle"] == "bluegray":
                rect(x, y + height - 24, width, 24, "#e5eef4")
            for a, b, text, size, _, _, align in z["texts"]:
                draw.text(
                    xy(a, b),
                    text,
                    font=font(round(2 * size)),
                    fill="#203e58",
                    anchor={2: "lm", 5: "mm", 8: "rm"}[align],
                )
        for part in page["parts"]:
            ref = part["ref"]
            box = next((r for r in page["rects"] if r[4].endswith(":" + ref)), None)
            if not box:
                continue
            x, y, X, Y, _ = box
            rect(x, y, X - x, Y - y, "#d8e5e6", "#537b79")
            draw.text(xy((X + x) / 2, (Y + y) / 2), ref, font=font(16), fill="#184644", anchor="mm")
        for q in page["wires"]:
            draw.line(
                [xy(*p) for p in q["line"]], fill="#386992" if q.get("net") else "#498e72", width=2
            )
        for flag in page["flags"]:
            x, y = xy(flag["x"], flag["y"])
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill="#c2532d")
        yield img


def page_codes(count):
    from random import SystemRandom

    return [str(n) for n in SystemRandom().sample(range(10000, 100000), count)]


def preview(plan, folder, *, review=False):
    codes = page_codes(len(plan["pages"])) if review else None
    for i, img in enumerate(maps(plan, codes), 1):
        img.save(folder / f"map-{i:02d}.png")
    print("[EBX] 仅供分区预览，不计入图面验收", folder, file=sys.stderr)
    contact(sorted(folder.glob("map-*.png")), folder, draft=True)


def contact(files, folder, *, draft=False):
    """Small batches avoid an unbounded bitmap. Never alter or replace the originals."""
    if len(files) < 2:
        return
    try:
        from PIL import Image, ImageDraw

        for start in range(0, len(files), 6):
            batch = files[start : start + 6]
            index = Image.new("RGB", (1440, ceil(len(batch) / 2) * 540), "#e9eff4")
            for i, file in enumerate(batch):
                x, y = (i % 2) * 720, (i // 2) * 540
                with Image.open(file) as image:
                    image.thumbnail((700, 500))
                    index.paste(image, (x + 10, y + 30))
                ImageDraw.Draw(index).text(
                    (x + 12, y + 6),
                    ("DRAFT  " if draft else "") + f"{start + i + 1:02d}   /   {len(files):02d}",
                    fill="#172c42",
                )
            path = folder / f"overview-{1 + start // 6:02d}.png"
            with path.open("xb") as stream:
                index.save(stream, "PNG")
            print(
                "[EBX] 预排总览" if draft else "[EBX] 原生图页总览，仍须逐页看原图",
                path,
                file=sys.stderr,
            )
    except (ImportError, OSError, ValueError) as exc:
        print("[EBX] 总览未生成，直接核对原图", exc, file=sys.stderr)
