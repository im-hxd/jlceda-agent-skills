"""Offline acceptance tests, no editor sessions."""

import io
import unittest
from contextlib import redirect_stderr, nullcontext
from types import SimpleNamespace
from unittest.mock import patch
from test_ebx import fixture
from test_compact import indicator
import ebx
from easyboard import sim, pipeline
from easyboard.eda.cli import Session
from ebxlib import layers, native, router, sheets, lettering, simulation


class Release(unittest.TestCase):
    def test_fill_holes(self):
        sizes = [
            [(210, 360), (290, 300), (360, 240), (630, 180)],
            [(240, 420), (290, 280), (510, 180)],
            [(850, 340), (940, 300)],
            [(300, 210), (490, 150)],
            [(220, 400), (390, 290), (420, 230), (790, 170)],
        ]
        choices = [[(w, h, i) for w, h in row] for i, row in enumerate(sizes)]
        path = sheets.pack(choices, 1120, 590, False)
        boxes = []
        for i, (p, x, y, w, h, idx) in enumerate(path):
            self.assertEqual((p, idx), (1, i))
            self.assertTrue(x + w <= 1120 and (y + h <= 590 or (x + w <= 400 and y + h <= 770)))
            self.assertFalse(
                any(sheets.hit(rect, (x - 10, y - 10, x + w + 10, y + h + 10)) for rect in boxes)
            )
            boxes.append((x, y, x + w, y + h))

    def test_saved_text(self):
        def text(parent, key, value, x, y):
            return dict(parentId=parent, key=key, value=value, x=x, y=y, valueVisible=True, partId="p")

        attr = [
            text("c", "Designator", "U1", 150, 80),
            text("c", "Name", "={MPN}", 120, 80),
            text("w", "NET", "LABEL", 100, 100),
            dict(parentId="c", key="Symbol", value="s"),
            dict(parentId="c", key="MPN", value="LONG_NUMBER"),
        ]
        page = dict(ATTR=attr, COMPONENT=[dict(_id="c", partId="p", x=110, y=100, rotation=90)], TEXT=[])
        result = lettering.inspect_page(page, {"s": dict(ATTR=[text("pin", "Pin Number", "1", 0, 0)])})
        self.assertEqual(len(result["collisions"]), 2)
        self.assertFalse(result["pending"])

    def test_physical(self):
        a, j = fixture()
        j["stackup"] = "JLC04161H-7628"
        self.assertTrue(layers.check(a, j, False)[2])
        rows = [
            dict(
                layerId=k,
                zIndex=i,
                thickness=t / 0.0254,
                layerType="SUBSTRATE" if i % 2 else "COPPER",
                material="FR4",
                permittivity=4.5,
            )
            for i, (k, t) in enumerate(
                zip([1, 361, 15, 362, 16, 363, 2], [0.035, 0.2104, 0.0152, 1.065, 0.0152, 0.2104, 0.035])
            )
        ]
        a["physicalStackup"]["layers"] = rows
        info = layers.physical(a, j)
        self.assertFalse(info["errors"])
        self.assertTrue(info["warnings"])
        j["stackup"] = dict(thicknessMm=1.6, layers=info["layers"])
        self.assertFalse(layers.physical(a, j)["errors"])
        rows[1].update(material="X", permittivity=3.9, thickness=60)
        self.assertGreaterEqual(len(layers.physical(a, j)["errors"]), 4)
        with self.assertRaises(ValueError):
            router.propose(a, j)

    def test_hole(self):
        a, j = fixture()
        j.update(minAnnularMil=6, links=[])
        plan = router.propose(a, j)
        a["fills"] = [dict(q, polygon=[1]) for q in plan["pours"]]
        plan["vias"] = [["GND", 100, 100, 12, 24]]
        v = dict(net="GND", x=100, y=100, d=24, type=0, hole=12)
        a["vias"] = [v]
        self.assertFalse(native.verify(a, j, plan))
        for key, val in (("type", 1), ("hole", 13), ("hole", 11), ("hole", None), ("d", 23.99)):
            a["vias"] = [dict(v, **{key: val})]
            self.assertTrue(native.verify(a, j, plan))
        j["via"] = [12, 22]
        with self.assertRaises(ValueError):
            router.propose(a, j)

    def test_absolute_tolerance(self):
        for offset, ok in ((0.019, True), (0.021, False), (20, False)):
            actual = [dict(net="N", layer=1, width=8, x0=0, y0=offset, x1=1000, y1=offset)]
            self.assertEqual(native.covered(["N", 1, 0, 0, 1000, 0, 8], actual), ok)

    def test_retry_and_next_net(self):
        a, j = fixture()
        j["links"].insert(0, dict(j["links"][0], to="invalid"))
        plan = router.propose(a, j)
        self.assertEqual(len(plan["remaining"]), 1)
        self.assertEqual(len(plan["completed"]), 1)
        self.assertTrue(plan["errors"])
        self.assertEqual(plan["diagnostics"][0]["attempts"], 2)
        j["keepouts"] = [[30, 180, 90, 220]]
        plan = router.propose(a, j)
        self.assertTrue(plan["diagnostics"][-1]["blocked"])

    def test_line_union(self):
        paths = [["N", 1, 0, 0, 10, 10, 8], ["N", 1, 20, 20, 5, 5, 8], ["N", 1, 10, 10, 0, 0, 8]]
        self.assertEqual(router.dedup(paths, []), [paths[0], ["N", 1, 10, 10, 20, 20, 8]])

    def test_designators(self):
        a, j = fixture()
        a["silk"] = {r: dict(side=1, layer=3) for r in a["pads"]}
        plan = router.propose(a, j)
        self.assertFalse(plan["errors"])
        self.assertEqual(len(plan["silk"]), 4)
        a["silk"]["U1"]["layer"] = 4
        self.assertTrue(router.propose(a, j)["errors"])
        j["silk"] = "preserve"
        self.assertFalse(router.propose(a, j)["silk"])

    def test_silk_then_reopen_drc(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import Mock

        a, j = fixture()
        a.update(
            meta=dict(pcbUuid="demo"),
            pours=[],
            regions=[],
            otherCopper=[],
            arcs=[],
            arcNets=[],
            graphics=0,
            silk={r: dict(side=1, layer=3) for r in a["pads"]},
        )
        plan = router.propose(a, j)
        final = dict(
            a,
            lines=[
                dict(zip(("net", "layer", "x0", "y0", "x1", "y1", "width"), q)) for q in plan["lines"]
            ],
            fills=[dict(q, polygon=[1]) for q in plan["pours"]],
            silk={q["ref"]: dict(q, side=1, layer=3, align=5, keyVisible=False) for q in plan["silk"]},
        )
        cli = Mock()
        cli.invoke.side_effect = [{}, dict(saved=True, done=plan["silk"]), {"drc": {"errors": 0}}]
        with (
            TemporaryDirectory() as tmp,
            patch.object(native, "session", side_effect=lambda *_: nullcontext((cli, a["meta"]))),
            patch.object(native, "capture", side_effect=[a, final]),
        ):
            project = Path(tmp) / "demo" / "demo.eprj3"
            (project.parent / "pcb").mkdir(parents=True)
            project.touch()
            self.assertFalse(native.apply(project, "demo", a, j, plan, Path(tmp) / "archive"))
        self.assertEqual(
            [call.args[0] for call in cli.invoke.call_args_list], [native.JS, "pcb_silk", "pcb_inspect"]
        )
        final["silk"]["U1"]["x"] += 1
        self.assertTrue(native.verify(final, j, plan))

    def test_dc_rail(self):
        spec, parts, symbols = indicator()
        spec.nets["GND"].append("R1.2")
        del spec.nets["LIGHT"]
        with (
            patch(
                "easyboard.design.power.power_tree",
                return_value={
                    "rails": {"VIN": {"voltage": 5}, "OUT": {"voltage": 3.3, "typicalMa": 100}}
                },
            ),
            patch.object(
                sim,
                "build_model",
                return_value={
                    "meta": {
                        "regulators": [
                            {"ref": "U1", "kind": "ldo", "in": "VIN", "out": "OUT", "dropout": 0.2}
                        ],
                        "resistors": [{"ref": "R1", "r": 1000}],
                    }
                },
            ),
        ):
            rows = simulation.dc(spec, parts, symbols)["estimates"]
            self.assertAlmostEqual(rows[0]["lossW"], 0.17)
            self.assertAlmostEqual(rows[1]["dropV"], 3.3 * 1000 / 1025)

    def test_timeout_no_replay(self):
        output = io.StringIO()
        with patch.object(Session, "invoke", side_effect=TimeoutError("timed out")) as mock:
            with redirect_stderr(output), ebx.routing_disabled(), self.assertRaises(TimeoutError):
                Session.invoke(None, "pcb_import")
            self.assertEqual(mock.call_count, 1)
            self.assertIn("recover", output.getvalue())

    def test_no_spice(self):
        spec, parts, symbols = indicator()
        result, step = {}, {}
        with patch.object(sim, "find_ngspice", return_value=None), ebx.routing_disabled():
            pipeline.run_sim(
                SimpleNamespace(step=lambda _: nullcontext(step)), result, spec, parts, symbols
            )
            dc = result["dcEstimate"]
            self.assertFalse(dc["simulated"])
            self.assertTrue(step["advisory"])
            self.assertAlmostEqual(dc["estimates"][0]["currentA"], 1.3 / 1025)
            self.assertFalse(simulation.dc(spec, parts)["estimates"])
