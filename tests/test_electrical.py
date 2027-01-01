"""Synthetic native responses. No editor access."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "easyboard" / "scripts"))
import ebx
from easyboard import pipeline
from easyboard.design.spec import DesignSpec
from ebxlib import electrical, native, editor, projects
from test_ebx import schematic

IDS = dict(
    projectUuid="proj", boardName="Board1", pcbUuid="pcb", schematicUuid="sch", pageUuid="p1"
)


class Electrical(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = schematic()[0]
        self.spec = DesignSpec.from_dict(self.cfg)
        self.raw = []
        self.netlist = {"components": {}}
        self.pads = {}
        for p in self.spec.parts:
            pins = {
                pin.split(".")[1]: net
                for net, ends in self.spec.nets.items()
                for pin in ends
                if pin.split(".")[0] == p.ref
            }
            self.netlist["components"][p.ref] = {
                "props": {"Designator": p.ref, "Supplier Part": p.lcsc},
                "pins": pins,
            }
            self.pads[p.ref] = dict(lcsc=p.lcsc, pads=[dict(num=k, net=n) for k, n in pins.items()])

    def export(self, *args):
        return dict(consistent={"ok": True}, netlistText=json.dumps(self.netlist), drc=self.raw)

    def build(self):
        log = pipeline.RunLog(self.root, "fake")
        self.dir = log.dir
        self.report = {}
        with (
            patch.object(pipeline, "schematic_check", side_effect=self.export),
            patch.object(pipeline, "run_datasheet"),
            patch.object(pipeline, "run_derating"),
            patch.object(pipeline, "run_sim"),
            ebx.routing_disabled(),
        ):
            return pipeline.run_electrical(
                None, log, self.report, self.spec, IDS, {}, {}, {}, set(self.spec.nets)
            )

    def test_block_errors_before_next_stage(self):
        original = pipeline.run_electrical
        self.raw = [
            dict(type="fatalError", rule="R", primitives=[1, 2, 3]),
            dict(type="error", rule="S"),
        ]
        with self.assertRaisesRegex(pipeline.StepFailed, "DRC"):
            self.build()
        self.assertIs(pipeline.run_electrical, original)
        evidence = ebx.read(self.dir / "ebx-electrical.json")
        self.assertEqual(evidence["drc"]["errors"], 2)
        self.assertEqual(evidence["drc"]["byRule"]["fatalerror:R"], 3)
        self.assertEqual(evidence["details"], self.raw)
        self.assertTrue(evidence["netlist"]["ok"])
        self.assertEqual(ebx.read(self.dir / "netlist.enet"), self.netlist)

    def test_unknown_never_clean(self):
        for value in [
            None,
            True,
            False,
            {"error": "timeout"},
            {},
            [{}],
            [None],
            [dict(type="new")],
            [dict(type="warn", primitives="bad")],
        ]:
            with self.subTest(value=value):
                self.assertEqual(electrical.classify(value)["status"], "unknown")
        self.raw = {"error": "timeout"}
        with self.assertRaisesRegex(pipeline.StepFailed, "待核"):
            self.build()

    def test_warning_not_silent_or_fatal(self):
        self.raw = [dict(type="warn", rule="SHOWDANDLING", primitives=[{}, {}])]
        self.assertEqual(self.build(), self.netlist)
        self.assertEqual(self.report["ebxElectrical"]["status"], "review")
        self.assertTrue(self.report["netlist"]["ok"])
        self.assertEqual(electrical.classify([])["status"], "clear")

    def test_pin_map_cannot_hide_conflict(self):
        part = self.netlist["components"]["D1"]
        entries = {n: dict(number=n, net=net) for n, net in part.pop("pins").items()}
        part["pinInfoMap"] = dict(dup=dict(entries["1"]), **entries)
        self.assertTrue(electrical.compare(self.netlist, self.spec, set())["ok"])
        part["pinInfoMap"]["dup"]["net"] = "WRONG"
        with self.assertRaisesRegex(pipeline.StepFailed, "网表"):
            self.build()
        self.assertTrue(self.report["netlist"]["conflictingPins"])

    def session(self):
        return Mock(invoke=Mock(side_effect=[IDS, dict(uuid="sch", count=1), self.export()]))

    def test_duplicate_pin_empty_net_is_not_a_no_connect(self):
        part = self.netlist["components"]["D1"]
        for first, second in (("", "VCC"), ("VCC", "")):
            part["pinInfoMap"] = {
                "a": dict(number="2", net=first),
                "b": dict(number="2", net=second),
            }
            self.assertTrue(electrical.pin_conflicts(self.netlist))

    def test_plan_named_signal_and_identity(self):
        plan = dict(
            projectUuid="proj", schematicUuid="sch", pages=[dict(flags=[dict(net="USB_DP_RAW")])]
        )
        info = dict(projectUuid="proj", sheets=[IDS])
        self.assertEqual(electrical.select_sheet(info, "", {}, plan), IDS)
        with self.assertRaises(ValueError):
            electrical.select_sheet(info, "", {}, dict(plan, schematicUuid="other"))
        with self.assertRaises(ValueError):
            electrical.select_sheet(dict(info, sheets=[IDS, IDS]), "", {}, plan)
        for part in self.netlist["components"].values():
            part["pins"].update({"1": "OTHER", "6": "OTHER"})
        self.assertIn(
            "USB_DP_RAW", electrical.compare(self.netlist, self.spec, set())["connectivityOnly"]
        )
        self.assertFalse(
            electrical.compare(self.netlist, self.spec, electrical.plan_names(plan))["ok"]
        )

    def test_cli_check_no_images_or_writes(self):
        spec = self.root / "spec.json"
        ebx.save(spec, self.cfg)
        out = self.root / "result"
        session = Mock(
            invoke=Mock(
                side_effect=[
                    dict(projectUuid="proj", sheets=[dict(schematicUuid="sch", pageUuid="p1")]),
                    dict(uuid="sch"),
                    self.export(),
                ]
            )
        )
        target = dict(path=self.root / "custom" / "x.eprj3", prior={})
        with (
            patch.object(editor, "connect"),
            patch.object(projects, "locate", return_value=target),
            patch.object(editor, "opened", return_value=nullcontext(session)),
        ):
            self.assertEqual(ebx.run(["check", str(spec), str(out)]), 0)
            with self.assertRaises(FileExistsError):
                ebx.run(["check", str(spec), str(out)])
        self.assertEqual(session.invoke.call_count, 3)
        self.assertIsNone(ebx.read(out / "ebx-electrical.json")["pcbMismatches"])

    def test_copper_fails_before_write(self):
        proj = self.root / "local" / "offline.eprj3"
        (proj.parent / "pcb").mkdir(parents=True)
        proj.touch()
        meta = dict(pcbUuid="pcb")
        snapshot = dict(meta=meta, projectUuid="proj", schematicUuid="sch", pads=self.pads)
        for reason in ("drc", "pcb", "schematic"):
            self.raw = []
            self.pads["D1"]["pads"][0]["net"] = "WRONG" if reason == "pcb" else "USB_DP_RAW"
            if reason == "drc":
                self.raw = [dict(type="error", rule="X")]
            if reason == "schematic":
                self.netlist["components"]["D1"]["pins"]["1"] = "CHANGED"
            session = self.session()
            with (
                self.subTest(reason=reason),
                patch.object(native, "session", return_value=nullcontext((session, meta))),
                patch.object(native, "capture") as copper,
                self.assertRaisesRegex(ValueError, "未写入"),
            ):
                native.apply(
                    proj,
                    "Board1",
                    snapshot,
                    {},
                    dict(lines=[1]),
                    self.root / reason,
                    schematic=(self.spec, set()),
                )
            copper.assert_not_called()
            self.assertEqual(session.invoke.call_count, 3)
            self.assertTrue(ebx.read(self.root / reason / "ebx-electrical.json")["blockers"])

    def test_copper_reactivates_and_checks_pcb_after_live_netlist(self):
        from test_ebx import fixture
        from ebxlib import router

        before, job = fixture()
        before.update(
            projectUuid="proj",
            schematicUuid="sch",
            meta={"pcbUuid": "pcb"},
            pours=[],
            regions=[],
            otherCopper=[],
            arcs=[],
            arcNets=[],
            graphics=0,
        )
        plan = router.propose(before, job)
        session = self.session()
        proj = self.root / "proj" / "offline.eprj3"
        (proj.parent / "pcb").mkdir(parents=True)
        proj.touch()
        # Exercise the real PCB comparison and refuse a changed board after reading the sheet.
        before["pads"] = self.pads
        changed = dict(before, graphics=1)
        with (
            patch.object(native, "session", return_value=nullcontext((session, before["meta"]))),
            patch.object(native, "capture", return_value=changed) as capture,
        ):
            with self.assertRaisesRegex(ValueError, "变化"):
                native.apply(
                    proj,
                    "Board1",
                    before,
                    job,
                    plan,
                    self.root / "write",
                    schematic=(self.spec, set()),
                )
        capture.assert_called_once()
        self.assertEqual(session.invoke.call_count, 3)
        self.assertFalse((self.root / "write" / "created.json").exists())

    def test_uuid_and_stable_board(self):
        with self.assertRaisesRegex(ValueError, "已变化"):
            electrical.live(self.session(), dict(IDS, pcbUuid="wrong"), self.spec, self.root)
        result = electrical.live(
            self.session(), IDS, self.spec, self.root, pcb=dict(pads=self.pads)
        )
        self.assertEqual(result["pcbMismatches"], [])
        self.assertFalse(result["blockers"])

    @unittest.skipUnless(shutil.which("node"), "requires node")
    def test_native_order(self):
        subprocess.run(
            [
                "node",
                "-e",
                r"""
const assert=require("assert"),AsyncFunction=(async()=>{}).constructor;
const run=new AsyncFunction('eda','__CLI__',require('fs').readFileSync(process.argv[1],"utf8"));
const inspect=new AsyncFunction("eda","__CLI__",require("fs").readFileSync(require("path").join(require("path").dirname(process.argv[1]),"inspect_target.js"),"utf8"));
const calls=[], cli={args:{pageUuid:"page",projectUuid:"project"}};
const eda={dmt_Project:{getCurrentProjectInfo:()=>({uuid:"project"})},
dmt_SelectControl:{getCurrentDocumentInfo:()=>({uuid:"page"})},
sch_Document:{waitForAllDocsConsistent:()=>({ok:true})},
sch_ManufactureData:{getNetlistFile:(_,format)=>{calls.push(format);return {size:4,text:()=>"data"}}},
sch_Drc:{check:(...args)=>{calls.push(args);return []}}};
(async()=>{
 eda.dmt_Project.waitForReady=()=>true;
 eda.dmt_Board={getAllBoardsInfo:()=>[]};
 eda.dmt_Schematic={getAllSchematicsInfo:()=>[{uuid:"sch",page:[{uuid:"page"}]}]};
 const sheets=await inspect(eda,{args:{readOnly:true}});
 assert.strictEqual(sheets.sheets[0].pageUuid,"page");
 assert.deepEqual(await run(eda,cli),{netlistText:"data",drc:[]});
 eda.sch_Document.waitForAllDocsConsistent=()=>({ok:false});
 await assert.rejects(run(eda,cli));
 assert.deepEqual(calls,["JLCEDA",[true,false,true]]);
})().catch(err=>{console.error(err);process.exitCode=1});
""",
                str(Path(electrical.__file__).with_suffix(".js")),
            ],
            check=True,
        )
