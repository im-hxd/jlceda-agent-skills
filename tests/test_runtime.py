"""No installed editor, network, or real design data. Exercise the original CLI parser."""

import base64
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
import ebx_cli
from ebxlib import editor, projects, views
from easyboard import cli, pipeline
from easyboard.eda.cli import Session
from test_ebx import schematic

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
IDS = dict(projectUuid="proj", boardName="Board1", pcbUuid="pcb", schematicUuid="sch")
INFO = dict(projectUuid="proj", boards=[IDS])


class Runtime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.proj = self.root / "offline" / "offline.eprj3"
        self.proj.parent.mkdir()
        self.proj.touch()
        self.spec = self.root / "spec.json"
        self.spec.write_text(json.dumps(schematic()[0]), encoding="utf8")
        self.runs = self.root / "runs"
        self.cli = Mock(executable="fake")
        self.cli.sessions.return_value = []
        self.cli.session.side_effect = lambda **kw: nullcontext(
            Mock(keep_open=False, invoke=Mock(side_effect=self.invoke))
        )
        self.events = []
        self.blank = True

    def invoke(self, script, args=None, *extra):
        if script == projects.INSPECT:
            return self.blank if args.get("blank") else INFO
        if script == "create_project":
            self.proj.parent.mkdir()
            self.proj.touch()
            self.events.append(script)
            return dict(IDS, pageUuid="p1")
        if script == "find_board":
            self.assertEqual(args["board"], "Board1")
            return dict(IDS, pageUuid="p1")
        if script == "pcb_pads":
            return dict(outline=None, pads={}, graphics=0, lines=[], vias=[])
        if str(script).endswith("capture.js"):
            Path(args["imagePath"]).write_bytes(PNG)
            return dict(size=len(PNG), pcbUuid="pcb")
        raise AssertionError(script)

    def test_ready(self):
        with (
            patch("easyboard.eda.diagnose._running", return_value=False) as running,
            patch.object(editor, "launch") as launch,
            patch("time.sleep"),
        ):
            self.cli.run.return_value = {"connected": True}
            self.assertIs(editor.ready(self.cli), self.cli)
            running.assert_not_called()
            self.cli.run.side_effect = [{"connected": False}, {"connected": True}]
            editor.ready(self.cli)
            launch.assert_called_once_with("fake")
            self.cli.run.side_effect = None
            self.cli.run.return_value = {"connected": False}
            running.return_value = True
            with self.assertRaises(RuntimeError):
                editor.ready(self.cli, timeout=0)
            self.cli.run.return_value = dict(connected=True, versionMatch=False)
            with self.assertRaises(ValueError):
                editor.ready(self.cli)
            launch.assert_called_once()
            self.assertTrue(all(c.args[0] == ["doctor"] for c in self.cli.run.call_args_list))

    def test_sessions(self):
        with editor.opened(self.cli, self.proj):
            pass
        self.cli.session.assert_called_once_with(path=str(self.proj), headless=True)
        item = dict(status="alive", path=str(self.proj), origin="user", sessionId="mine")
        self.cli.sessions.return_value = [item]
        with editor.opened(self.cli, self.proj, reuse_user=True) as s:
            self.assertEqual(s.id, "mine")
        with self.assertRaises(ValueError), editor.opened(self.cli, self.proj):
            pass
        item["origin"] = "cli"
        with self.assertRaises(ValueError), editor.opened(self.cli, self.proj, reuse_user=True):
            pass
        self.cli.run.assert_not_called()

    def test_discovery(self):
        def find(project, live=[]):
            return projects.locate(self.spec, self.runs, "offline", project, None, live)

        t = find({})
        self.assertEqual(t["path"], self.proj)
        other = self.root / "other" / self.proj.name
        other.parent.mkdir()
        other.touch()
        live = [dict(status="alive", path=str(other))]
        with self.assertRaises(ValueError):
            find({}, live)
        self.assertEqual(find(dict(path=str(other)), live)["path"], other)
        projects.remember(t, IDS)
        self.assertEqual(find({})["prior"], IDS)
        self.proj.unlink()
        with self.assertRaises(ValueError):
            find({})

    def test_identity(self):
        two = dict(INFO, boards=[IDS, dict(IDS, boardName="B")])
        self.assertEqual(projects.choose(two, "", IDS), IDS)
        for info, board, prior, new in [
            (two, "", {}, False),
            (INFO, "Board1", {}, True),
            (INFO, "", dict(IDS, pcbUuid="different"), False),
            (INFO, "", dict(IDS, projectUuid="different"), False),
        ]:
            with self.assertRaises(ValueError):
                projects.choose(info, board, prior, new)

    def modify(self, spec, client, runs, **kw):
        self.assertFalse(kw["route"])
        self.assertFalse(kw["relayout"])
        self.assertFalse(kw["show"])
        self.assertEqual(spec.board_name, "Board1")
        self.assertIsNone(client.claim(str(self.proj)))
        folder = runs / kw["stage"]
        folder.mkdir(parents=True)
        with client.session(path=str(self.proj), headless=True) as s:
            ids = s.invoke("find_board", dict(board=spec.board_name))
            if kw["stage"] == "schematic":
                sym = schematic()[1]
                pipeline.plan_drawing(spec, dict(D1=sym, D2=sym))
            self.events.append(kw["stage"])
        (folder / "report.json").write_text(json.dumps(dict(ids=ids)))
        return dict(runDir=str(folder), ids=ids, ok=True)

    def approved(self):
        folder = self.root / "reviewed"
        if not folder.exists():
            cfg, sym = schematic()
            cache = self.root / "sym.json"
            ebx.save(cache, dict(name="symbol_geometry", ok=True, output={"C100": sym}))
            with patch("ebxlib.overview.page_codes", return_value=["12345"]):
                self.assertEqual(
                    ebx.run(["preview", str(self.spec), str(folder), "--symbols", str(cache)]), 0
                )
            path = folder / "draft-review.json"
            review = ebx.read(path)
            review["pages"][0].update(ok=True, code="12345", notes="D1 与 D2 同区且间距足够")
            path.write_text(json.dumps(review), encoding="utf8")
        return str(folder)

    def run_build(self, *extra, direct=False):
        from functools import wraps

        @wraps(pipeline.modify)
        def modify(*args, **kwargs):
            return self.modify(*args, **kwargs)

        with (
            patch.object(editor, "connect", return_value=self.cli),
            patch.object(cli, "default_project_root", return_value=self.root),
            patch.object(pipeline, "modify", modify),
            patch("easyboard.digest.digest", return_value="ok"),
        ):
            args = [
                "build",
                str(self.spec),
                "--runs",
                str(self.runs),
                *([] if "layout" in extra else ["--preview", self.approved()]),
                *extra,
            ]
            return ebx_cli.dispatch(["ebx", *args] if direct else args)

    def test_layout_only_does_not_require_preview(self):
        self.assertEqual(self.run_build("--stage", "layout"), 0)
        self.assertEqual(self.events, ["layout"])
        self.assertFalse((self.root / "reviewed").exists())

    def test_direct_schematic_build(self):
        self.assertEqual(self.run_build("--stage", "schematic", direct=True), 0)
        self.assertEqual(self.events, ["schematic"])

    def test_real_parser_blank(self):
        self.assertEqual(self.run_build(), 0)
        self.assertEqual(self.events, ["schematic", "layout"])
        self.assertTrue((self.runs / "layout" / "pcb-native.png").is_file())
        self.assertTrue(views.audit(self.runs / "layout"))

    def test_explicit_new_reopens_actual_board_for_capture(self):
        from functools import wraps

        self.proj.unlink()
        self.proj.parent.rmdir()

        @wraps(pipeline.build)
        def create(spec, client, runs, **kw):
            self.assertFalse(kw["route"])
            self.assertEqual(kw["target_mode"], "new-project")
            runs.mkdir(exist_ok=True)
            with client.session(path=None, headless=True) as session:
                ids = session.invoke("create_project", {})
                sym = schematic()[1]
                pipeline.plan_drawing(spec, dict(D1=sym, D2=sym))
            return dict(runDir=str(runs), ids=ids, ok=True)

        with patch.object(pipeline, "build", create):
            self.assertEqual(self.run_build("--target", "new-project"), 0)
        self.assertEqual(self.events, ["create_project"])
        self.assertTrue((self.runs / "pcb-native.png").is_file())

    def test_guarded_creation(self):
        with self.assertRaisesRegex(ValueError, "不可见"):
            self.run_build("--keep-open")
        with self.assertRaisesRegex(ValueError, "新增板"):
            projects.choose(dict(INFO, documentNames=["B_SCH"]), "B", {}, True)
        with self.assertRaisesRegex(ValueError, "新增板"):
            self.run_build("--target", "new-board", "--stage", "schematic")
        self.assertFalse(self.events)

    def test_no_overwrite(self):
        self.blank = False
        with self.assertRaisesRegex(ValueError, "已有原理图"):
            self.run_build()
        with self.assertRaisesRegex(ValueError, "已存在"):
            self.run_build("--target", "new-project")
        self.proj.unlink()
        with self.assertRaisesRegex(ValueError, "未识别"):
            self.run_build()
        self.assertFalse(self.events)

    def test_native_exports(self):
        out = self.root / "export"

        def send(self, script, args, timeout):
            if script.endswith("page.js"):
                return dict(uuid="sch", count=1)
            path = Path(args["imagePath"])
            path.write_bytes(PNG)
            return {
                "ready": True,
                "consistent": {"ok": True},
                "image": {"size": len(PNG)},
                "width": args["pngWidth"],
            }

        with patch.object(Session, "invoke", send), ebx.routing_disabled():
            result = pipeline.schematic_check(
                Session(self.cli, None, True, False), self.root, "page", "title"
            )
            self.assertEqual(result["width"], 4096)

        def sch(s, d, page, name):
            p = d / "sheet.png"
            p.write_bytes(PNG)
            return dict(imageFiles=[str(p)], ebxSheet=dict(uuid="sch", count=1))

        with (
            patch.object(editor, "connect", return_value=self.cli),
            patch.object(pipeline, "schematic_check", sch),
        ):
            views.export(self.proj, "Board1", out)
            with self.assertRaises(FileExistsError):
                views.export(self.proj, "Board1", out)
        self.assertEqual(len(views.audit(out)), 2)
        for file in out.glob("*-visual.json"):
            data = projects.read(file)
            for row in data.values():
                row.update(ok=True, notes="synthetic observation")
            file.write_text(json.dumps(data))
        self.assertFalse(views.audit(out))
        (out / "sheet.png").write_bytes(PNG + b"changed")
        with self.assertRaises(ValueError):
            views.audit(out)

    @unittest.skipUnless(shutil.which("node"), "requires node")
    def test_js_control(self):
        subprocess.run(
            [
                "node",
                "-e",
                r"""
const fs=require('fs'),assert=require('assert'),AsyncFunction=(async()=>{}).constructor;
const script=name=>new AsyncFunction('eda','__CLI__',fs.readFileSync(process.argv[1]+'/'+name+'.js','utf8'));
const calls=[], c={openDocument:id=>id,activateDocument:id=>calls.push(id),waitForDocumentReady:()=>true,
  zoomToAllPrimitives:()=>calls.push("zoom"),getCurrentRenderedAreaImage:tab=>({size:12})};
const api={getAllPrimitiveId:()=>[]};
const eda={dmt_Project:{getCurrentProjectInfo:()=>({uuid:'proj'}),waitForReady:()=>true},
  dmt_Board:{getAllBoardsInfo:()=>[]},dmt_Schematic:{getAllSchematicsInfo:()=>[{uuid:'sch',page:[{uuid:'p'}]}]},
  dmt_EditorControl:c,dmt_SelectControl:{getCurrentDocumentInfo:()=>({uuid:'p'})},
  sch_Document:{waitForAllDocsConsistent:()=>({ok:true})},sch_PrimitiveWire:api,sch_PrimitiveRectangle:api,
  sch_PrimitiveText:api,sch_PrimitiveComponent:{getAll:()=>[{getState_ComponentType:()=>'sheet'}]},
  sys_FileSystem:{saveFileToFileSystem:()=>calls.push('save')}};
(async()=>{
 const args={blank:true,projectUuid:'proj',schematicUuid:'sch',pageUuid:'p',pcbUuid:'p'};
 const inspect=script('inspect_target'),capture=script('capture');
 assert.strictEqual(await inspect(eda,{args}),true);
 api.getAllPrimitiveId=()=>[1];
 assert.strictEqual(await inspect(eda,{args}),false);
 await capture(eda,{args});
 assert.deepEqual(calls.slice(-3),['p','zoom','save']);
 await assert.rejects(capture(eda,{args:{pcbUuid:'wrong'}}));
 assert.strictEqual(calls.filter(x=>x==='save').length,1);
})().catch(e=>{console.error(e);process.exitCode=1});
""",
                str(Path(projects.INSPECT).parent),
            ],
            check=True,
        )
