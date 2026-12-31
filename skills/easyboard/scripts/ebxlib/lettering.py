"""Read saved native page attributes. Font envelopes are estimates, not rendered glyphs."""

import json
import re
from collections import defaultdict
from math import radians, cos, sin
from unicodedata import east_asian_width


def rotate(x, y, angle):
    a = radians(angle or 0)
    return x * cos(a) - y * sin(a), x * sin(a) + y * cos(a)


def envelope(attr, value, part=None):
    size = attr.get("fontSize") or 10
    lines = value.splitlines() or [""]
    width = size * max(
        sum(1 if east_asian_width(c) in "WF" else 0.88 if c in "MW@" else 0.58 for c in line)
        for line in lines
    )
    height = size * len(lines)
    align = (attr.get("align") or "LEFT_BOTTOM").split("_")
    x = -width if "RIGHT" in align else 0 if "LEFT" in align else -width / 2
    y = -height if "TOP" in align else 0 if "BOTTOM" in align else -height / 2
    pts = []
    for u in (x, x + width):
        for v in (y, y + height):
            a, b = rotate(u, v, attr.get("rotation"))
            a, b = a + attr["x"], b + attr["y"]
            if part:
                a, b = rotate(-a if part.get("isMirror") else a, b, part["rotation"])
                a, b = a + part["x"], b + part["y"]
            pts.append((a, b))
    xs, ys = zip(*pts)
    return [round(n, 3) for n in (min(xs), min(ys), max(xs), max(ys))]


def inspect_page(page, symbols):
    attrs = defaultdict(dict)
    boxes, pending, collisions = [], [], []
    for a in page["ATTR"]:
        attrs[a.get("parentId")][a["key"]] = a.get("value")

    def add(a, ref, parent=None):
        if "key" in a and not a.get("valueVisible"):
            return
        value = str(a.get("value") if a.get("value") is not None else "")
        if value.startswith("="):
            value = re.sub(
                r"\{([^{}]+)\}", lambda m: str(attrs[a["parentId"]].get(m[1]) or ""), value[1:]
            )
            if not value:
                pending.append(f"{ref} 未展开属性")
        if not value:
            return
        if a.get("x") is None or a.get("y") is None:
            pending.append(f"{ref} {value} 无定位")
            return
        key = a.get("key", "TEXT")
        label = f"{ref} {key} {value}"
        box = envelope(a, value, parent)
        for old in boxes:
            if all(
                min(old["box"][i + 2], box[i + 2]) - max(old["box"][i], box[i]) > 0.01 for i in (0, 1)
            ):
                collisions.append([old["text"], label])
        boxes.append(dict(text=label, box=box))

    for a in page["ATTR"] + page["TEXT"]:
        add(a, attrs[a.get("parentId")].get("Designator") or "")
    for part in page["COMPONENT"]:
        values = attrs[part["_id"]]
        ref = values.get("Designator")
        if not ref:
            continue
        symbol = symbols.get(values.get("Symbol"))
        if symbol is None:
            pending.append(f"{ref} 缺原生符号")
            continue
        texts = [a for a in symbol["ATTR"] if a.get("key") in ("Pin Number", "Pin Name")]
        local = [a for a in texts if not a.get("partId") or a["partId"] == part.get("partId")]
        if texts and not local:
            pending.append(f"{ref} 未匹配符号子部件")
        for a in local:
            add(a, ref, part)
    if not boxes:
        pending.append("没有可验证文字")
    return dict(boxes=boxes, pending=pending, collisions=collisions)


def inspect_saved(path):
    files = [path] if path.suffix.lower() == ".esch2" else sorted((path.parent / "sch").rglob("*.esch2"))
    result = {}
    for f in files:
        symbols, pages = {}, []
        doc = None
        for line in f.read_text("utf-8-sig").splitlines():
            if "||{" not in line:
                continue
            head, body = line.split("||", 1)
            meta = json.loads(head)
            kind = meta["type"]
            if kind == "DOCHEAD":
                h = json.JSONDecoder().raw_decode(body)[0]
                doc = defaultdict(list)
                if h["docType"] == "SYMBOL":
                    symbols[h["uuid"]] = doc
                elif h["docType"] == "SCH_PAGE":
                    pages.append(doc)
                else:
                    doc = None
            elif doc is not None and kind in ("ATTR", "TEXT", "COMPONENT"):
                doc[kind].append(dict(json.JSONDecoder().raw_decode(body)[0], _id=meta.get("id")))
        if not pages:
            raise ValueError(f"{f.name} 无法识别原生图页")
        for i, page in enumerate(pages):
            result[f"{f.parent.name}/{f.name}#{i + 1}"] = inspect_page(page, symbols)
    if not result:
        raise ValueError("未找到已保存图页")
    return result
