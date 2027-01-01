"""Offline tests for native zone rendering and the model's PNG handoff."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_ebx import schematic, DesignSpec
import ebx
from easyboard import pipeline
from easyboard.eda.cli import Session
from ebxlib import sheets, zone_style


def sample():
    cfg, sym = schematic()
    cfg["schematic"] = {"zoneStyle": "bluegray"}
    cfg["blocks"] = [
        dict(
            name="01 输入保护与双路供电",
            refs=["D1"],
            subtitle="12 V / USB VBUS",
            notes=["D3、D4 隔离两路输入，防止倒灌", "C1 耐压 35 V"],
        ),
        dict(name="接口保护", refs=["D2"], mainRef="D2"),
    ]
    return cfg, {"D1": sym, "D2": sym}


class Style(unittest.TestCase):
    def test_default_plain(self):
        cfg, geo = sample()
        del cfg["schematic"]
        spec = DesignSpec.from_dict(cfg)
        default = sheets.plan(spec, geo, source=cfg)
        first, second = default["pages"][0]["zones"]
        for z in (first, second):
            self.assertEqual(z["zoneStyle"], "plain")
            self.assertEqual(len(z["rectangles"]), 1)
            self.assertEqual(z["rectangles"][0][-2:], ["#000000", "none"])
            self.assertEqual(z["titleAt"], z["texts"][0][:2])
        self.assertEqual(
            [q[2] for q in first["texts"]],
            ["01  输入保护与双路供电    12 V / USB VBUS", *cfg["blocks"][0]["notes"]],
        )
        self.assertEqual([q[2] for q in second["texts"]], ["02  接口保护"])
        cfg["schematic"] = {"zoneStyle": "plain"}
        self.assertEqual(default, sheets.plan(spec, geo, source=cfg))
        from unittest.mock import Mock

        invoke = Mock(return_value={"persisted": {"ok": True}, "zones": [{"ok": True}] * 2})
        ebx.styled_zones(
            invoke,
            None,
            dict(projectId="project", zones=[dict(z, pageName="P1") for z in [first, second]]),
            [dict(name="P1", uuid="one")],
        )
        invoke.assert_called_once()

    def test_unknown_style_stops_before_build(self):
        cfg, geo = sample()
        cfg["schematic"]["zoneStyle"] = "other"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "spec.json"
            ebx.save(path, cfg)
            with self.assertRaisesRegex(ValueError, "zoneStyle"), ebx.enhanced_planner(path):
                self.fail("bad style reached build")

    def test_layout(self):
        cfg, geo = sample()
        spec = DesignSpec.from_dict(cfg)
        pages = sheets.plan(
            spec, geo, "pages", source=cfg, devices={"C100": dict(manufacturerPart="USBLC6-2SC6")}
        )["pages"]
        first, second = [p["zones"][0] for p in pages]
        self.assertEqual(
            [t[2] for t in first["texts"]],
            ["01", "输入保护与双路供电", "12 V / USB VBUS", *cfg["blocks"][0]["notes"]],
        )
        self.assertEqual([t[2] for t in second["texts"]], ["02", "接口保护", "USBLC6-2SC6"])
        self.assertEqual([r[-1] for r in first["rectangles"]], ["none", "#EAF2F6", "#1A536C"])
        self.assertEqual([t[-1] for t in first["texts"][:3]], [5, 2, 8])
        self.assertEqual(first["rectangles"][1][3], 24)
        self.assertEqual(first["rectangles"][2][2], 29)
        self.assertLess(first["texts"][3][1], min(b[1] for b in pages[0]["rects"]))
        for page in pages:
            self.assertEqual(page["metrics"]["overlaps"], 0)
        altered = deepcopy(pages[0])
        altered["zones"][0]["texts"][2][0] = first["texts"][1][0] + 4
        with self.assertRaisesRegex(ValueError, "重叠"):
            zone_style.validate(altered)
        pages[0]["rects"].append(
            [first["x"] + 5, first["y"], first["x"] + 50, first["y"] + 30, "wire"]
        )
        with self.assertRaisesRegex(ValueError, "冲突"):
            zone_style.validate(pages[0])

    def test_fallback_and_wrapping(self):
        cfg, geo = sample()
        block = cfg["blocks"][0]
        del block["subtitle"]
        block["notes"] = ["设计备注" * 20]
        z = sheets.plan(DesignSpec.from_dict(cfg), geo, source=cfg)["pages"][0]["zones"][0]
        self.assertEqual(z["subtitle"], "VBUS")
        self.assertEqual("".join(t[2] for t in z["texts"][3:]), block["notes"][0])
        self.assertGreater(len(z["texts"]), 4)
        block["mainRef"] = "U9"
        with self.assertRaisesRegex(ValueError, "主器件"):
            sheets.plan(DesignSpec.from_dict(cfg), geo, source=cfg)

    def test_build_refresh_and_visual(self):
        cfg, geo = sample()
        original = Session.invoke
        for action in ("prepare_pages", "sch_refresh"):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                spec = root / "spec.json"
                ebx.save(spec, cfg)
                image = root / "schematic.png"
                image.write_bytes(b"\x89PNG\r\n\x1a\nfixture")

                def fake(session, script, args, timeout):
                    if script == "resolve_parts":
                        return {"C100": {"manufacturerPart": "USBLC6-2SC6"}}
                    if script == action:
                        return {"pages": [dict(name="P1", uuid="actual-page")]}
                    self.assertEqual(Path(script).name, "zones.js")
                    self.assertEqual(args["pages"][0]["uuid"], "actual-page")
                    self.assertEqual(args["pages"][0]["items"][1]["subtitle"], "USBLC6-2SC6")
                    return dict(persisted=dict(ok=True), zones=[dict(ok=True)] * 2)

                with (
                    patch.object(Session, "invoke", fake),
                    patch.object(
                        pipeline, "schematic_check", return_value=dict(imageFiles=[str(image)])
                    ),
                    ebx.enhanced_planner(spec),
                ):
                    session = object.__new__(Session)
                    session.invoke("resolve_parts", {})
                    plan = pipeline.plan_drawing(DesignSpec.load(spec), geo)
                    session.invoke(action, {"schematicUuid": "sch"})
                    payload = dict(
                        projectId="project",
                        zones=[
                            dict(z, pageName=p["name"]) for p in plan["pages"] for z in p["zones"]
                        ],
                    )
                    session.invoke("draw_zones", payload)
                    with self.assertRaisesRegex(ValueError, "重复"):
                        session.invoke("draw_zones", payload)
                    result = pipeline.schematic_check(session, root, "actual-page", "test")
                    self.assertEqual(result["ebxVisual"]["status"], "pending")
                self.assertIs(Session.invoke, original)
                record = ebx.read(root / "ebx-visual.json")
                final = ebx.read(root / "ebx-plan.json")
                self.assertEqual(final["schematicUuid"], "sch")
                self.assertEqual(final["projectUuid"], "project")
                self.assertTrue(ebx.review(final, record))
                self.assertNotEqual(ebx.run(["audit", str(root / "ebx-plan.json")]), 0)
                record["P1"].update(ok=True, notes="Fixture: checked title and notes")
                self.assertFalse(ebx.review(final, record))
                other = deepcopy(final)
                other["pageHashes"]["P1"] = "foreign"
                self.assertTrue(ebx.review(other, record))
                image.write_bytes(image.read_bytes() + b"changed")
                self.assertTrue(ebx.review(final, record))

    def test_voltage_in_heading(self):
        cfg, geo = sample()
        cfg["blocks"][0]["name"] = "12 V 输入保护"
        plan = sheets.plan(DesignSpec.from_dict(cfg), geo, source=cfg)
        self.assertEqual(plan["pages"][0]["zones"][0]["heading"], "12 V 输入保护")

    def test_map_export(self):
        with tempfile.TemporaryDirectory() as td:
            files = [Path(td) / f"SCH_{i}-P{i}_2026.png" for i in (1, 2)]
            for f in files:
                f.write_bytes(b"\x89PNG\r\n\x1a\n" + f.name.encode())
            plan = dict(pages=[dict(name="P1"), dict(name="P2")])
            records = ebx.visual_template(plan, files[::-1])
            self.assertEqual(records["P1"]["image"], str(files[0].resolve()))
            with self.assertRaises(ValueError):
                ebx.visual_template(plan, files[:1])

    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for the JS adapter check")
    def test_editor_adapter(self):
        cfg, geo = sample()
        z = sheets.plan(DesignSpec.from_dict(cfg), geo, source=cfg)["pages"][0]["zones"][0]
        del cfg["schematic"]
        plain = sheets.plan(DesignSpec.from_dict(cfg), geo, source=cfg)["pages"][0]["zones"][0]
        payload = dict(
            projectId="proj", pages=[dict(uuid="one", items=[z]), dict(uuid="two", items=[plain])]
        )
        js = Path(zone_style.__file__).with_name("zones.js")
        subprocess.run(
            ["node", str(Path(__file__).with_name("mock_zones.js")), str(js)],
            input=json.dumps(payload),
            text=True,
            check=True,
        )
