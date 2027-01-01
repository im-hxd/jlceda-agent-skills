"""Ordered page breaking for schematic zones. All candidates use existing electrical cells."""

from functools import lru_cache

from easyboard.design.sch_layout import is_ground, is_power


def signals(spec, choices):
    """Ignore shared supply rails. Each signal is counted once per touched section."""
    pins = spec.pins_by_ref()
    excluded = {"power", "ground"}
    return [
        frozenset(
            net
            for d, _, _ in variants[0][2]
            for ref in d.parts
            for net in pins.get(ref, {}).values()
            if not is_ground(net)
            and not is_power(net)
            and spec.net_props.get(net, {}).get("kind") not in excluded
        )
        for variants in choices
    ]


def verify(layout, count, W, H):
    """Reject incomplete or conflicting placements before rendering either draft or native page."""
    if len(layout) != count:
        raise ValueError("分区遗漏")
    by_page = {}
    for page, x, y, w, h, _ in layout:
        if page < 1 or page > len(by_page) + 1:
            raise ValueError("图页序号不连续")
        if (
            min(x, y) < 0
            or min(w, h) <= 0
            or x + w > W
            or y + h > H + (180 if x + w <= W - 720 else 0)
        ):
            raise ValueError(f"P{page} 分区越界或侵入标题栏")
        boxes = by_page.setdefault(page, [])
        if any(
            x < b + 10 and x + w + 10 > a and y < d + 10 and y + h + 10 > c for a, c, b, d in boxes
        ):
            raise ValueError(f"P{page} 分区重叠或间距不足")
        boxes.append((x, y, x + w, y + h))


def rows(choices, width):
    """Shortest feasible row for each contiguous span. Widths need not be equal."""
    result = [[] for _ in choices]
    for i in range(len(choices)):
        narrowest = 0
        heights = set()
        for j in range(i, min(i + 8, len(choices))):
            narrowest += min(w for w, _, _ in choices[j]) + (10 if j > i else 0)
            if narrowest > width:
                break
            heights.update(h for _, h, _ in choices[j])
            # At each possible row height the narrowest fitting variant dominates.
            for limit in sorted(heights):
                items = [
                    min((v for v in group if v[1] <= limit), key=lambda v: v[0], default=None)
                    for group in choices[i : j + 1]
                ]
                if None in items:
                    continue
                used = sum(v[0] for v in items)
                if used + 10 * (j - i) > width:
                    continue
                gap = 20 if used + 20 * (j - i) <= width else 10
                x = 0
                row = []
                for w, h, cells in items:
                    row.append((x, w, h, cells))
                    x += w + gap
                result[i].append((j + 1, limit, row))
                break
    return result


def spans(choices, W, H):
    """Enumerate page breaks, keeping the least occupied height at every prefix."""
    full = rows(choices, W)
    left = rows(choices, W - 720)
    for first in range(len(choices)):
        paths = {first: (-10, [])}
        for i in range(first, len(choices)):
            if i not in paths:
                break
            bottom, placed = paths[i]
            y = bottom + 10
            for table, limit in ((full, H), (left, H + 180)):
                for j, h, row in table[i]:
                    if y + h > limit or j in paths and y + h >= paths[j][0]:
                        continue
                    paths[j] = (y + h, placed + [(x, y, w, t, c) for x, w, t, c in row])
        for end, (_, items) in paths.items():
            if end != first:
                yield first, end, items


def balance(choices, W, H, baseline, nets=None):
    """Minimize page count first, then reading jumps, uneven loads and split signals."""
    n = len(choices)
    if n < 2 or n > 48:
        return baseline
    order = sorted(range(n), key=lambda i: (baseline[i][0], baseline[i][2], baseline[i][1]))
    if max(q[0] for q in baseline) == 1 and order == list(range(n)):
        return baseline
    capacity = W * H + max(0, W - 720) * 180
    # Compare intrinsic content, independent of subsequent frame stretching.
    loads = [min(w * h for w, h, _ in group) / capacity for group in choices]
    nets = nets or [frozenset()] * n

    @lru_cache(None)
    def cost(ids):
        load = sum(loads[i] for i in ids)
        extra = len(set().union(*(nets[i] for i in ids)))
        # Across all pages the first occurrence of each net is constant.
        return load**2 + 0.035 * extra + (0.20 if len(ids) == 1 and load < 0.36 else 0)

    pages = max(q[0] for q in baseline)
    original = sum(
        cost(tuple(i for i, v in enumerate(baseline) if v[0] == p)) for p in range(1, pages + 1)
    )
    best = {0: ((0, 0.0), [])}
    for i, j, items in spans(choices, W, H):
        if i not in best:
            continue
        (count, total), path = best[i]
        key = (count + 1, total + cost(tuple(range(i, j))))
        if j not in best or key < best[j][0]:
            best[j] = key, path + [(count + 1, *q) for q in items]
    if n not in best:
        return baseline
    (count, loss), result = best[n]
    if count < pages or count == pages and (order != list(range(n)) or loss + 1e-8 < original):
        return result
    return baseline
