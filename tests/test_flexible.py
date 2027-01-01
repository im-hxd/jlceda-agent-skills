"""Offline behavior checks for the model-directed flow."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_ebx import ebx, fixture, router, sheets, schematic, DesignSpec
from easyboard.design.sch_draw import Draw


class Layout(unittest.TestCase):
    def test_vertical_bank(self):
        for side in ("top", "bottom"):
            d = Draw("IO")
            pins = [(("U7", str(i)), (10 * i, 0, side), "CAM_DATA_" + str(i)) for i in range(9)]
            sheets.terminals(d, pins)
            self.assertEqual(len(d.wires), 9)
            self.assertEqual(
                {tuple(w["line"][0]): w["net"] for w in d.wires}, {p[:2]: n for _, p, n in pins}
            )
            for w in d.wires:
                self.assertEqual(w["line"][-1][1], w["line"][-2][1])
            for i, a in enumerate(d.rects):
                for b in d.rects[i + 1 :]:
                    if a[4] != b[4]:
                        self.assertFalse(sheets.hit(a, b))

    def test_multi_page_backfill(self):
        variants = [[(w, 570, [])] for w in [640, 640, 460, 460]]
        result = sheets.pack(variants, 1120, 590, False)
        self.assertEqual([r[0] for r in result], [1, 2, 1, 2])
        self.assertEqual(len(set(r[0] for r in sheets.pack(variants, 1120, 590, True))), 4)
        for i, (p, x, y, w, h, _) in enumerate(result):
            for q, X, Y, W, H, _ in result[i + 1 :]:
                self.assertTrue(
                    p != q
                    or not sheets.hit(
                        (x - 10, y - 10, x + w + 10, y + h + 10), (X, Y, X + W, Y + H)
                    )
                )

    def test_explicit_limit(self):
        cfg, sym = schematic()
        cfg["blocks"] = [dict(name=ref, refs=[ref]) for ref in ("D1", "D2")]
        cfg["schematic"] = dict(layout="pages", maxPages=1)
        spec = DesignSpec.from_dict(cfg)
        geo = {q.ref: sym for q in spec.parts}
        with self.assertRaisesRegex(ValueError, "maxPages"):
            sheets.plan(spec, geo, "pages", source=cfg)
        self.assertEqual(len(sheets.plan(spec, geo, "zones", source=cfg)["pages"]), 1)

    def test_visual_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg, _ = schematic()
            cfg["board"] = {"layers": 4}
            spec = root / "spec.json"
            ebx.save(spec, cfg)
            pages = [
                dict(name=f"P{i}", parts=[], metrics=dict(overlaps=0, wiresThroughParts=0))
                for i in (1, 2)
            ]
            images = [root / f"SCH-P{i}_v1.png" for i in (1, 2)]
            for i, path in enumerate(images):
                path.write_bytes(b"\x89PNG\r\n\x1a\nfixture" + bytes([i]))
            plan = dict(
                pages=pages,
                visualRequired=True,
                projectUuid="id",
                schematicUuid="sch",
                schematicKey=ebx.schematic_key(cfg),
                exportHashes=sorted(map(ebx.native_hash, images)),
            )
            record = ebx.visual_template(plan, images)
            for r in record.values():
                r.update(ok=True, notes="duplicate")
            self.assertTrue(ebx.review(plan, record))
            record["P2"]["notes"] = "page two labels"
            self.assertTrue(ebx.review(plan, record))
            record["P1"]["pagination"] = "verified distinct pages"
            ebx.save(root / "ebx-plan.json", plan)
            ebx.save(root / "ebx-visual.json", record)
            args = (root, dict(projectUuid="id", schematicUuid="sch"), spec, "Board1")
            ebx.reviewed_run(*args)
            with self.assertRaises(ValueError):
                ebx.reviewed_run(root, dict(projectUuid="different"), spec, "Board1")
            with self.assertRaises(ValueError):
                ebx.reviewed_run(
                    root, dict(projectUuid="id", schematicUuid="other"), spec, "Board1"
                )
            snapshot, job = fixture()
            snapshot.update(args[1])
            for name, content in (("before", snapshot), ("job", job), ("patch", {})):
                ebx.save(root / (name + ".json"), content)
            cmd = [
                "apply",
                str(root / "fixture.eprj3"),
                "Board1",
                str(root / "before.json"),
                str(root / "job.json"),
                str(root / "patch.json"),
                str(root / "archive"),
                "--write",
            ]
            (root / "fixture.eprj3").touch()
            full = cmd + ["--spec", str(spec), "--review-dir", tmp]
            with patch.object(ebx.native, "apply", return_value=[]) as write:
                self.assertEqual(ebx.run(full), 0)
                self.assertEqual(ebx.run(cmd + ["--pcb-only"]), 0)
                self.assertEqual(write.call_count, 2)
                with self.assertRaises(SystemExit):
                    ebx.run(cmd)
                with self.assertRaises(SystemExit):
                    ebx.run(full + ["--pcb-only"])
                self.assertEqual(write.call_count, 2)
            cfg["nets"] = {}
            ebx.save(root / "other.json", cfg)
            with self.assertRaises(ValueError):
                ebx.reviewed_run(root, args[1], root / "other.json", "Board1")
            images[0].write_bytes(images[0].read_bytes() + b"change")
            with self.assertRaises(ValueError):
                ebx.reviewed_run(*args)
            with patch.object(ebx.native, "apply") as write:
                with self.assertRaises(ValueError):
                    ebx.run(full)
                write.assert_not_called()


class Routing(unittest.TestCase):
    def test_guided(self):
        data, job = fixture()
        job["links"][0]["waypoints"] = [[200, 110, 1], [350, 110, 1]]
        out = router.propose(data, job)
        self.assertFalse(out["errors"])
        self.assertTrue(any(line[4:6] == [200, 110] for line in out["lines"]))
        self.assertEqual(data["lines"], [])
        job["links"][0]["waypoints"] = [[200, 110, 1], [350, 110, 2]]
        out = router.propose(data, job)
        self.assertTrue(out["remaining"])
        self.assertEqual(out["lines"], [])
        self.assertEqual(out["vias"], [])

    def test_class_clearance(self):
        data, job = fixture()
        job["rulesMil"] = {"viaPad": 24, "tracePad": 5}
        g = router.Grid(data, job, {1: "TOP", 2: "BOTTOM"})
        self.assertFalse(g.clear("OTHER", 12, 110, 200, 12))
        self.assertTrue(g.clear("OTHER", 12, 112, 200, 12))
        self.assertFalse(g.clear("OTHER", 1, 85, 200, 4))
        self.assertTrue(g.clear("OTHER", 1, 87, 200, 4))
        job["rulesMil"]["padVia"] = 7
        with self.assertRaises(ValueError):
            router.propose(data, job)

    def test_scope_and_retry(self):
        data, job = fixture()
        for ref, x in (("J1", 60), ("J2", 540)):
            data["pads"][ref] = dict(pads=[dict(x=x, y=130, num=1, w=20, h=20, layer=1, net="BUS")])
        self.assertEqual(router.propose(data, job)["outsideJob"], ["J1.1", "J2.1"])
        job["links"].append({"from": "J1.1", "to": "J2.1", "net": "BUS", "width": 8})
        original = router.Grid.route

        def blocked(grid, link, zones):
            if link["net"] == "BUS" and grid.lines:
                raise ValueError("blocked")
            return original(grid, link, zones)

        with patch.object(router.Grid, "route", blocked):
            first = router.propose(data, job)
            self.assertTrue(first["remaining"])
            job["retryBlocked"] = True
            better = router.propose(data, job)
            self.assertFalse(better["errors"])
            self.assertGreater(better["nodes"], first["nodes"])
            job["nodes"] = better["nodes"] - 1
            limited = router.propose(data, job)
            self.assertTrue(limited["remaining"])
            self.assertLessEqual(limited["nodes"], job["nodes"])
