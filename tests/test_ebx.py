"""Synthetic fixtures only. No editor calls, projects or downloaded part libraries."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "easyboard" / "scripts"))
import ebx
from easyboard.design.spec import DesignSpec
from ebxlib import layers, native, router, sheets


def schematic(count=2):
    refs = [f"D{i}" for i in range(1, count + 1)]
    nets = {
        n: [f"{r}.{k}" for r in refs for k in ks]
        for n, ks in [("USB_DP_RAW", [1, 6]), ("USB_DN_RAW", [3, 4]), ("VBUS", [5]), ("GND", [2])]
    }
    config = dict(
        project={"name": "offline"},
        parts=[dict(ref=r, lcsc="C100") for r in refs],
        blocks=[dict(name="Protection", refs=refs)],
        nets=nets,
    )
    pins = [
        dict(
            pinName=str(i + 1),
            pinNumber=str(i + 1),
            x=-45 if i < 3 else 45,
            y=y,
            side="left" if i < 3 else "right",
        )
        for i, y in enumerate([10, 0, -10, -10, 0, 10])
    ]
    sym = dict(
        pins=pins,
        fullBBox=dict(minX=-45, minY=-20, maxX=45, maxY=20),
        bodyBBox=dict(minX=-35, maxX=35, minY=-20, maxY=20),
    )
    return config, sym


class Sheets(unittest.TestCase):
    def test_dense(self):
        cfg, sym = schematic(7)
        spec = DesignSpec.from_dict(cfg)
        plan = sheets.plan(spec, {q.ref: sym for q in spec.parts})
        self.assertFalse(ebx.review(plan))
        self.assertEqual(len(plan["pages"]), 1)
        a = plan["pages"][0]
        self.assertEqual(a["sheetSize"], "A4")
        self.assertGreater(len({q["y"] for q in a["parts"]}), 1)
        self.assertEqual(len(a["flags"]), 14)
        self.assertEqual(len(a["wires"]), 42)
        for w in a["wires"]:
            if w.get("net") and w["line"][0][0] > w["line"][1][0]:
                self.assertGreater(w["line"][0][0] - w["line"][1][0], 2 * sheets.span(w["net"]))

    def test_direct_wire(self):
        cfg, _ = schematic()
        cfg["nets"] = {"VCC": ["D1.1"], "MID": ["D1.2", "D2.1"], "GND": ["D2.2"]}
        cfg["nets"]["VCC"].append("D3.1")
        cfg["nets"]["GND"].append("D3.2")
        cfg["parts"].append({"ref": "D3", "lcsc": "C100"})
        cfg["blocks"][0]["refs"].append("D3")
        sym = dict(
            fullBBox=dict(minX=-20, minY=-5, maxX=20, maxY=5),
            bodyBBox=dict(minX=-10, minY=-5, maxX=10, maxY=5),
            pins=[
                dict(pinNumber="1", x=-20, y=0, side="left"),
                dict(pinNumber="2", x=20, y=0, side="right"),
            ],
        )
        spec = DesignSpec.from_dict(cfg)
        plan = sheets.plan(spec, {p.ref: sym for p in spec.parts})
        self.assertFalse(ebx.review(plan))
        self.assertEqual(len(plan["pages"][0]["wires"]), 5)
        self.assertFalse(any(w.get("net") == "MID" for w in plan["pages"][0]["wires"]))

    def test_explicit_pages(self):
        cfg, sym = schematic()
        cfg["blocks"] = [dict(name=p["ref"], refs=[p["ref"]]) for p in cfg["parts"]]
        spec = DesignSpec.from_dict(cfg)
        geo = {"D1": sym, "D2": sym}
        self.assertEqual(len(sheets.plan(spec, geo, mode="pages")["pages"]), 2)
        self.assertEqual(len(sheets.plan(spec, geo)["pages"]), 1)

    def test_visual(self):
        cfg, sym = schematic()
        plan = sheets.plan(DesignSpec.from_dict(cfg), {"D1": sym, "D2": sym})
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "x_1-P1_x.png"
            image.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            f, v = str(Path(tmp) / "p.json"), str(Path(tmp) / "v.json")
            ebx.save(f, plan)
            self.assertFalse(ebx.run(["visual", f, tmp, v]))
            record = ebx.read(v)
            self.assertTrue(ebx.review(plan, record))
            record["P1"].update(ok=True, notes="fixture only")
            self.assertTrue(ebx.review(plan, record))
            plan.update(
                visualRequired=True, schematicUuid="fixture", exportHashes=[ebx.native_hash(image)]
            )
            self.assertFalse(ebx.review(plan, record))
            image.write_bytes(image.read_bytes() + b"x")
            self.assertTrue(ebx.review(plan, record))

    def test_audit(self):
        pages = [
            dict(name=n, parts=[], metrics=dict(overlaps=k, wiresThroughParts=0))
            for n, k in [("P1", 0), ("P2", 1)]
        ]
        self.assertIn("P2", ebx.review({"pages": pages})[0])
        self.assertTrue(ebx.review({"pages": pages[:1]}, {}))

    def test_offline_and_build_dispatch(self):
        cfg, sym = schematic()
        import easyboard.pipeline as mod

        original = mod.plan_drawing
        with tempfile.TemporaryDirectory() as tmp:
            files = [str(Path(tmp) / f"{n}.json") for n in ("spec", "symbols", "out")]
            ebx.save(files[0], cfg)
            ebx.save(files[1], dict(name="symbol_geometry", ok=True, output={"C100": sym}))
            self.assertFalse(ebx.run(["plan", *files]))

            def mock(args):
                self.assertIn("--no-route", args)
                self.assertEqual(
                    ebx.read(files[-1])["pages"][0]["zones"],
                    mod.plan_drawing(DesignSpec.from_dict(cfg), dict(D1=sym, D2=sym))["pages"][0][
                        "zones"
                    ],
                )
                return 0

            with patch("easyboard.cli.main", side_effect=mock):
                self.assertFalse(ebx.run(["build", files[0], "--stage", "board"]))
            self.assertIs(mod.plan_drawing, original)


def fixture():
    def pad(x, y, net, layer=1):
        return {"pads": [dict(num="1", x=x, y=y, w=30, h=30, rot=0, net=net, layer=layer)]}

    a = dict(
        copper=[1, 2, 15, 16],
        outline=[0, 0, 600, 400],
        lines=[],
        vias=[],
        fills=[],
        physicalStackup={"layers": [dict(layerId=l, zIndex=i) for i, l in enumerate([1, 15, 16, 2])]},
        pads=dict(
            U1=pad(60, 200, "DATA"),
            U2=pad(540, 200, "DATA"),
            C1=pad(320, 60, "GND"),
            C2=pad(320, 320, "3V3"),
        ),
    )
    job = dict(
        layers=["TOP", "GND", "PWR", "BOTTOM"],
        powerNets=["3V3"],
        grid=5,
        clearance=7,
        edge=12,
        via=[12, 24],
        planes=[dict(L=2, net="GND"), dict(L=3, net="3V3")],
        links=[{"from": "U1.1", "to": "U2.1", "net": "DATA", "width": 8}],
    )
    return a, job


class Copper(unittest.TestCase):
    def test_role(self):
        a, j = fixture()
        self.assertTrue(layers.check(a, j)[2])
        a["fills"] = [dict(layer=l, net="GND", polygon=[[1, 1]]) for l in (15, 16)]
        with self.assertRaisesRegex(ValueError, "L3"):
            router.propose(a, j)
        a["fills"][1]["net"] = "3V3"
        self.assertFalse(layers.check(a, j)[2])
        self.assertFalse(router.propose(a, j)["pours"])

    def test_detour(self):
        a, j = fixture()
        j["keepouts"] = [[230, 120, 370, 280]]
        plan = router.propose(a, j)
        self.assertFalse(plan["errors"])
        self.assertGreater(len(plan["lines"]), 1)
        self.assertEqual(set(q[1] for q in plan["lines"]), {1})
        self.assertTrue(native.verify(a, j, plan))
        self.assertEqual(a["lines"], [])

    def test_via_and_fanout(self):
        a, j = fixture()
        a["pads"]["U2"]["pads"][0]["layer"] = 2
        j["links"].append({"net": "3V3", "from": "C2.1", "plane": 3, "width": 16})
        plan = router.propose(a, j)
        self.assertEqual(len(plan["vias"]), 2)
        self.assertFalse(plan["errors"])
        self.assertEqual([q["layer"] for q in plan["pours"]], [15, 16])

    def test_conflicts(self):
        a, j = fixture()
        j["links"][0]["to"] = "C2.1"
        self.assertTrue(router.propose(a, j)["remaining"])
        j["links"][0]["to"] = "U2.1"
        j["nodes"] = 2
        self.assertTrue(router.propose(a, j)["errors"])
        j["layers"][2] = "GND"
        with self.assertRaises(ValueError):
            router.propose(a, j)

    def test_apply_guard_and_reopen(self):
        from contextlib import nullcontext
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
        )
        plan = router.propose(a, j)
        saved = dict(
            a,
            fills=[dict(q, polygon=[[1, 1]]) for q in plan["pours"]],
            lines=[
                dict(zip(("net", "layer", "x0", "y0", "x1", "y1", "width"), line))
                for line in plan["lines"]
            ],
        )
        cli = Mock()
        cli.invoke.side_effect = [{"lines": ["id"]}, {"drc": {"errors": 0}}]
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(native, "session", side_effect=lambda *_: nullcontext((cli, a["meta"]))),
            patch.object(native, "capture", side_effect=[a, a, saved]),
        ):
            proj = Path(root) / "local" / "demo.eprj3"
            (proj.parent / "pcb").mkdir(parents=True)
            proj.touch()
            with self.assertRaisesRegex(ValueError, "变化"):
                native.apply(proj, "demo", a, dict(j, nodes=75000), plan, Path(root) / "stale")
            cli.invoke.assert_not_called()
            dst = Path(root) / "archive"
            self.assertFalse(native.apply(proj, "demo", a, j, plan, dst))
            self.assertTrue((dst / "backup" / "demo.eprj3").is_file())
            self.assertTrue((dst / "saved.json").is_file())
            self.assertEqual(cli.invoke.call_count, 2)

    def test_multi_pad(self):
        a, j = fixture()
        a["pads"]["U3"] = {"pads": [dict(num="1", x=80, y=60, w=20, h=20, net="DATA", layer=1)]}
        j["links"] = [dict(net="DATA", pins=["U1.1", "U2.1", "U3.1"], width=8)]
        plan = router.propose(a, j)
        self.assertEqual(len(plan["completed"]), 2)
        self.assertEqual(plan["completed"][0]["to"], "U3.1")

    def test_blocked_plane(self):
        a, j = fixture()
        j["links"][0]["L"] = [2]
        self.assertTrue(router.propose(a, j)["errors"])
        j["links"][0]["L"] = [1]
        j["keepouts"] = [[260, 0, 340, 400]]
        self.assertTrue(router.propose(a, j)["errors"])

    def test_merge_readback(self):
        lines = [dict(net="A", layer=1, x0=x, x1=y, y0=0, y1=0, width=8) for x, y in [(0, 10), (10, 30)]]
        self.assertTrue(native.covered(["A", 1, 0, 0, 30, 0, 8], lines))
        lines[-1]["x0"] = 15
        self.assertFalse(native.covered(["A", 1, 0, 0, 30, 0, 8], lines))

    def test_split_plane(self):
        a, j = fixture()
        a["pads"]["C3"] = {"pads": [dict(num="1", x=80, y=60, w=20, h=20, net="VBAT", layer=1)]}
        j["powerNets"].append("VBAT")
        j["planes"][1]["rect"] = [300, 12, 588, 388]
        j["planes"].append(dict(L=3, net="VBAT", rect=[12, 12, 290, 388]))
        self.assertEqual(len(router.propose(a, j)["pours"]), 3)
        j["planes"][-1]["rect"][2] = 310
        with self.assertRaises(ValueError):
            router.propose(a, j)


if __name__ == "__main__":
    unittest.main()
