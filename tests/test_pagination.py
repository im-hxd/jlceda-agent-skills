"""Offline schematic preflight, compact geometry and native evidence separation."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_ebx import schematic, DesignSpec, ebx, sheets
from ebxlib import editor, overview


class Preflight(unittest.TestCase):
    def test_offline_compare_does_not_change_pages_or_call_editor(self):
        cfg, sym = schematic()
        cfg.update(
            schematic={"layout": "pages"}, blocks=[dict(name=r, refs=[r]) for r in ("D1", "D2")]
        )
        with tempfile.TemporaryDirectory() as tmp, patch.object(editor, "connect") as connect:
            root = Path(tmp)
            ebx.save(root / "spec.json", cfg)
            ebx.save(
                root / "geometry.json", dict(name="symbol_geometry", ok=True, output={"C100": sym})
            )
            out = root / "preview"
            args = [
                "preview",
                str(root / "spec.json"),
                str(out),
                "--symbols",
                str(root / "geometry.json"),
            ]
            self.assertEqual(ebx.run(args), 0)
            self.assertEqual(ebx.read(root / "spec.json"), cfg)
            plan = ebx.read(out / "draft.json")
            self.assertEqual(len(plan["pages"]), 2)
            self.assertEqual(len(ebx.read(out / "zones/draft.json")["pages"]), 1)
            self.assertFalse(plan.get("visualRequired"))
            if importlib.util.find_spec("PIL"):
                self.assertTrue((out / "overview-01.png").is_file())
                self.assertTrue((out / "zones/map-01.png").is_file())
            with self.assertRaises(ValueError):
                ebx.run(args)
            connect.assert_not_called()

    def test_symbol_geometry_only(self):
        cfg, sym = schematic()
        spec = DesignSpec.from_dict(cfg)
        with patch.object(editor, "connect") as connect:
            session = connect.return_value.session
            invoke = session.return_value.__enter__.return_value.invoke
            invoke.return_value = {"C100": sym}
            self.assertEqual(overview.symbols(spec)["output"], invoke.return_value)
            session.assert_called_once_with(headless=True)
            invoke.assert_called_once_with("symbol_geometry", {"lcsc": ["C100"]}, 180000)
            invoke.return_value = {}
            with self.assertRaisesRegex(ValueError, "几何缺失"):
                overview.symbols(spec)

    def test_named_single_source_wires_for_dense_supply(self):
        d = sheets.sch.Draw("Bank")
        pins = [(("U1", str(i)), (0, i * 10, "right"), "GND") for i in range(18)]
        sheets.terminals(d, pins)
        self.assertEqual(len(d.wires), 18)
        self.assertFalse(d.flags)
        self.assertTrue(all(w.get("net") == "GND" and not w.get("canvas") for w in d.wires))
        self.assertEqual({tuple(w["line"][0]) for w in d.wires}, {(0, i * 10) for i in range(18)})
        self.assertFalse(
            sheets.dense_labels(
                {
                    (True, "U1", "right"): [
                        ((0, 10 * i, "right"), net, str(i))
                        for i, net in enumerate(["GND", "GND", "3V3", "GND", "GND"])
                    ]
                }
            )
        )

    def test_nc_collision_in_final_coordinates(self):
        cfg, sym = schematic()
        p = dict(
            parts=[dict(ref="D1", x=30, y=60, rotation=0)],
            wires=[dict(line=[[75, 60], [135, 60]])],
            flags=[],
        )
        sym["pins"].append(dict(pinNumber="7", x=85, y=0, side="right"))
        spec = DesignSpec.from_dict(cfg)
        for x in (85, 105, 45):
            sym["pins"][-1]["x"] = x
            with self.assertRaisesRegex(ValueError, r"D1.7"):
                sheets.check_unused(p, spec, {"D1": sym})
        sym["pins"][-1]["x"] = 115
        sheets.check_unused(p, spec, {"D1": sym})

    def test_only_verified_outward_pin_exit_excluded(self):
        cfg, sym = schematic()
        spec = DesignSpec.from_dict(cfg)
        sym["pins"][4]["x"] = 30
        page = dict(
            parts=[dict(ref="D1", x=0, y=0, rotation=0)],
            wires=[dict(line=[[30, 0], [70, 0]], net="VBUS"), dict(line=[[-60, 5], [60, 5]])],
            flags=[],
        )
        m = sheets.measures(page, spec, {"D1": sym})
        self.assertEqual(
            (m["pinExitsInsideBounds"], m["wiresThroughParts"], m["connections"]), (1, 1, 6)
        )
        page["wires"][0]["line"][1] = [-70, 0]
        self.assertEqual(sheets.measures(page, spec, {"D1": sym})["wiresThroughParts"], 2)

    def test_small_cells_fill_column_beside_ic(self):
        cells = []
        for width, height in [(230, 370)] + [(120, 100)] * 3:
            cell = sheets.sch.Draw("group")
            cell.rects.append((0, 0, width, height, "U"))
            cells.append(cell)
        w, h, group = next(sheets.options("group", cells, 410, 450, True))
        self.assertLessEqual(w, 410)
        self.assertLessEqual(h, 450)
        self.assertEqual(len(group), 4)
        self.assertEqual(len({x for _, x, _ in group[1:]}), 1)

    def test_matching_and_grid(self):
        variants = [[(w, h, [])] for w, h in [(620, 400), (600, 390), (470, 410), (480, 380)]]
        layout = sheets.arrange(variants, 1120, 590, False)
        self.assertEqual(sorted(v[0] for v in layout), [1, 1, 2, 2])
        for i, (page, x, y, w, h, _) in enumerate(layout):
            self.assertTrue(0 <= x <= 1120 - w and 0 <= y <= 590 - h)
            for q, a, b, c, d, _ in layout[:i]:
                if q == page:
                    self.assertFalse(sheets.hit((x, y, x + w, y + h), (a, b, a + c, b + d)))

    def test_oversized_zone_continues_between_complete_cells_only(self):
        cfg, sym = schematic(2)
        spec = DesignSpec.from_dict(cfg)
        cells = []
        for ref in ("D1", "D2"):
            cell = sheets.sch.Draw("group")
            cell.parts[ref] = {}
            cell.rects.append((0, 0, 300, 200, ref))
            cells.append(cell)
        style = dict(heading="Test", number="01", zoneStyle="plain", notes=["note"], subtitle="")
        args = (spec, {"D1": sym, "D2": sym}, "Test", ["D1", "D2"], style, {}, 400, 300)
        with patch.object(sheets, "clusters", return_value=cells):
            result = sheets.section_options(*args, "zones")
            self.assertEqual([q[1]["notes"] for q in result], [["note"], []])
            self.assertEqual([q[1]["heading"] for q in result], ["Test (1/2)", "Test (2/2)"])
            with self.assertRaises(ValueError):
                sheets.section_options(*args, "pages")


class BalancedPages(unittest.TestCase):
    def test_uniform_blocks_do_not_leave_one_on_final_page(self):
        from collections import Counter

        for count, expected in ((9, [3, 3, 3]), (13, [3, 3, 3, 4])):
            choices = [[(510, 275, [])]] * count
            layout = sheets.arrange(choices, 1120, 590, False)
            self.assertEqual(sorted(Counter(q[0] for q in layout).values()), expected)
            self.assertEqual(layout, sorted(layout, key=lambda q: (q[0], q[2], q[1])))
            sheets.pagination.verify(layout, count, 1120, 590)

    def test_page_break_follows_signal_group(self):
        choices = [[(510, 275, [])]] * 5
        for j in (1, 2):
            signals = [{"SENSE"} if i in (j, j + 1) else set() for i in range(5)]
            layout = sheets.arrange(choices, 1120, 590, False, nets=signals)
            self.assertEqual(layout[j][0], layout[j + 1][0])
            self.assertEqual(max(q[0] for q in layout), 2)
            self.assertEqual(sorted(sum(q[0] == p for q in layout) for p in (1, 2)), [2, 3])

    def test_signal_metric_excludes_supplies(self):
        cfg, sym = schematic(3)
        cfg["blocks"] = [dict(name=r, refs=[r]) for r in ("D1", "D2", "D3")]
        plan = sheets.plan(
            DesignSpec.from_dict(cfg), {f"D{i}": sym for i in range(1, 4)}, mode="pages"
        )
        self.assertEqual(len(plan["pages"]), 3)
        self.assertEqual(plan["pagination"]["signalPageSplits"], 4)

    def test_stacked_cells_remove_last_row_gap(self):
        choices = [[(410, h, [])] for h in [120, 210, 120, 120, 120]]
        layout = sheets.arrange(choices, 1120, 590, False)
        a, b, c, d, e = layout
        self.assertEqual((a[1], c[2] + c[4], d[2]), (c[1], b[2] + b[4], e[2]))
        self.assertLess(a[4], b[4])
        sheets.pagination.verify(layout, 5, 1120, 590)

    def test_frames_align_without_clipping_title(self):
        layout = sheets.align(
            [
                (1, 0, 0, 410, 300, []),
                (1, 430, 0, 410, 120, []),
                (1, 430, 140, 410, 120, []),
                (1, 430, 280, 410, 120, []),
            ],
            1120,
            590,
        )
        self.assertEqual(layout[0][2] + layout[0][4], layout[-1][2] + layout[-1][4])
        for invalid in [
            [(1, 0, 0, 410, 610, [])],
            [(1, 0, 0, 400, 120, []), (1, 400, 0, 400, 120, [])],
        ]:
            with self.assertRaises(ValueError):
                sheets.pagination.verify(invalid, len(invalid), 1120, 590)
        sheets.pagination.verify([(1, 0, 0, 400, 770, [])], 1, 1120, 590)
