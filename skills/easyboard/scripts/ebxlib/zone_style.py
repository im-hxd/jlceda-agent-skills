"""Native schematic frames, plain by default with an opt-in blue-gray band. All dimensions are schematic units."""

import re
from math import ceil
from unicodedata import east_asian_width

from easyboard.design.sch_layout import is_power, is_ground

BAND = 24
BADGE = 29
PAD = 10
LINE = 14


def selection(source):
    mode = ((source or {}).get("schematic") or {}).get("zoneStyle", "plain")
    if mode not in ("plain", "bluegray"):
        raise ValueError("schematic.zoneStyle 只支持 plain 或 bluegray")
    return mode


def plain_title(style):
    title = f"{style['number']}  {style['heading']}"
    return title + ("    " + style["subtitle"] if style["subtitle"] else "")


def width(value, size):
    return ceil(
        size * sum(1.05 if east_asian_width(c) in "WF" else 0.94 if c in "MW@%" else 0.65 for c in value)
    )


def metadata(spec, blocks, source=None, devices=None):
    """Resolve only known manufacturer numbers and local rail names. Never invent notes."""
    mode = selection(source)
    lookup = {
        frozenset(map(str, b["refs"])): b for b in (source or {}).get("blocks", []) if b.get("refs")
    }
    codes = {p.ref: p.lcsc for p in spec.parts}
    pins = spec.pins_by_ref()
    for index, (name, refs) in enumerate(blocks, 1):
        b = lookup.get(frozenset(refs), {})
        # Only strip an existing ordinal, never a rating such as "12 V" or "24.5 V".
        title = re.sub(
            rf"^\s*{index:02d}(?:[、:：]|\.(?!\d)|\s+)(?!\s*(?:[mMkK]?[VvAaWw]|[kMG]?Hz)\b)", "", name
        ).strip()
        if not title or len(title.splitlines()) != 1:
            raise ValueError(f"无效分区标题 {name}")
        sub = b.get("subtitle") if mode == "bluegray" else b.get("subtitle", "")
        if sub is None and mode == "bluegray":
            main = b.get("mainRef")
            if main is not None and main not in refs:
                raise ValueError(f"{name} 主器件 {main} 不属于此区")
            candidates = [main] if main else [r for r in refs if re.match(r"^(U|IC)\d", r, re.I)]
            model = next(
                (
                    m
                    for r in candidates
                    if (m := (devices or {}).get(codes[r], {}).get("manufacturerPart"))
                ),
                "",
            )
            rails = []
            for ref in refs:
                for net in pins.get(ref, {}).values():
                    if net in rails or is_ground(net):
                        continue
                    if is_power(net) or spec.net_props.get(net, {}).get("kind") == "power":
                        rails.append(net)
            sub = str(model) if model else " / ".join(rails[:2])
        notes = b.get("notes", [])
        if isinstance(notes, str):
            notes = notes.splitlines()
        if (
            not isinstance(sub, str)
            or "\n" in sub
            or not isinstance(notes, list)
            or len(sub.splitlines()) > 1
            or not all(isinstance(t, str) for t in notes)
        ):
            raise ValueError(f"{name} subtitle 需单行文字，notes 需文字或文字数组")
        yield dict(
            zoneStyle=mode,
            number=f"{index:02d}",
            heading=title,
            subtitle=sub.strip(),
            notes=[line.strip() for t in notes for line in t.splitlines() if line.strip()],
        )


def min_width(style):
    if style["zoneStyle"] == "plain":
        return 2 * PAD + width(plain_title(style), 10)
    sub = style["subtitle"]
    return BADGE + 2 * PAD + width(style["heading"], 11) + (PAD + width(sub, 8.2) if sub else 0)


def wrap(notes, available):
    result = []
    for text in notes:
        line = ""
        for ch in text:
            if width(line + ch, 8) > available:
                result.append(line)
                line = ""
            line += ch
        result.append(line)
    return result


def footer(style, w):
    count = len(wrap(style["notes"], w - 2 * PAD))
    return ceil((count * LINE + 6) / 10) * 10 if count else 0


def zone(name, style, x, top, w, h):
    """Use top-left rectangle anchors and middle-aligned text in the native canvas."""
    y = top - h
    mid = top - BAND / 2
    plain = style["zoneStyle"] == "plain"
    if plain:
        rects = [[x, top, w, h, "#000000", "none"]]
        texts = [[x + PAD, mid, plain_title(style), 10, "#000000", False, 2]]
    else:
        rects = [
            [x, top, w, h, "#8BAAB9", "none"],
            [x, top, w, BAND, "#CFDFE7", "#EAF2F6"],
            [x, top, BADGE, BAND, "#1A536C", "#1A536C"],
        ]
        texts = [
            [x + BADGE / 2, mid, style["number"], 10, "#FFFFFF", True, 5],
            [x + BADGE + PAD, mid, style["heading"], 11, "#163E56", True, 2],
        ]
        if style["subtitle"]:
            texts.append([x + w - PAD, mid, style["subtitle"], 8.2, "#35647A", False, 8])
    lines = wrap(style["notes"], w - 2 * PAD)
    for i, t in enumerate(lines):
        texts.append(
            [
                x + PAD,
                y + PAD + (len(lines) - 1 - i) * LINE,
                t,
                8,
                "#000000" if plain else "#39556A",
                False,
                2,
            ]
        )
    return dict(
        title=name,
        **style,
        x=x,
        y=y,
        width=w,
        height=h,
        titleAt=texts[0 if plain else 1][:2],
        rectangles=rects,
        texts=texts,
    )


def validate(page):
    """Check decoration text bounds and reserved strips against all electrical objects."""
    for z in page["zones"]:
        x, y, w, h = (z[k] for k in ("x", "y", "width", "height"))
        top = y + h
        boxes = []
        for a, b, text, size, _, _, align in z["texts"]:
            length = width(text, size)
            left = a - {2: 0, 5: length / 2, 8: length}[align]
            box = (left, b - size / 2, left + length, b + size / 2)
            if (
                left < x
                or box[2] > x + w
                or box[1] < y
                or box[3] > top
                or any(
                    box[0] < r[2] and r[0] < box[2] and box[1] < r[3] and r[1] < box[3] for r in boxes
                )
            ):
                raise ValueError(f"{z['title']} 分区文字越界或重叠 {text}")
            boxes.append(box)
        bottom = y + footer(z, w)
        for a, b, c, d, owner in page["rects"]:
            if a < x + w and c > x and b < top and d > y and (d > top - BAND or b < bottom):
                raise ValueError(f"{z['title']} 标题或备注区域与 {owner} 冲突")
