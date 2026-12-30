"""Real CLI argument parsing and isolated launchers, never open the EDA client."""

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "easyboard" / "scripts"))
import easyboard.cli as cli
import easyboard.pipeline as pipeline
import ebx
import ebx_cli
import ebx_gate as gate
from easyboard.design import sch_draw
from easyboard.design.spec import DesignSpec
from test_ebx import fixture, schematic


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="EBX 空格 ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.spec = self.base / "spec.json"
        self.cfg, self.sym = schematic()
        ebx.save(self.spec, self.cfg)
        self.symbols = self.base / "symbols.json"
        ebx.save(self.symbols, dict(name="symbol_geometry", ok=True, output={"C100": self.sym}))

    def test_upstream_parser_drives_guard(self):
        ebx_cli.compatible(cli)
        original = pipeline.plan_drawing

        def fake(a):
            self.assertTrue(a.no_route)
            if a.stage != "layout":
                plan = pipeline.plan_drawing(
                    DesignSpec.from_dict(self.cfg), dict(D1=self.sym, D2=self.sym)
                )
                self.assertEqual("A4", plan["pages"][0]["sheetSize"])
            return 0

        with (
            patch.object(cli, "cmd_build", side_effect=fake) as build,
            patch.object(cli, "cmd_reroute") as reroute,
            patch.object(cli, "cmd_plan", return_value=0) as plan,
        ):
            with ebx_cli.guarded(cli):
                for args in [
                    ["build", str(self.spec)],
                    ["--cli=editor", "build", "--stage=schematic", str(self.spec)],
                    ["build", str(self.spec), "--stage", "layout"],
                ]:
                    self.assertEqual(0, cli.main(args))
                self.assertEqual(2, cli.main(["build", "--stage=route", str(self.spec)]))
                self.assertEqual(2, cli.main(["reroute", "--project", "test", "--board", "test"]))
                self.assertEqual(0, cli.main(["plan", "spec.json", "--footprints", "unused.json"]))
                self.assertEqual("placement", plan.call_args.args[0].stage)
                self.assertEqual(3, build.call_count)
                reroute.assert_not_called()
            self.assertIs(cli.cmd_build, build)
            self.assertIs(pipeline.plan_drawing, original)

    def test_upstream_cannot_reenable_routing(self):
        with patch.object(pipeline, "modify") as modify, ebx.routing_disabled():
            for options in ({}, {"route": True}, {"route": False, "stage": "route"}):
                with self.assertRaisesRegex(RuntimeError, "自动布线"):
                    pipeline.modify(**options)
            modify.assert_not_called()
            pipeline.modify(route=False, stage="layout")
            modify.assert_called_once()

    def test_no_silent_success(self):
        with patch.object(cli, "cmd_build", return_value=0), ebx_cli.guarded(cli):
            with self.assertRaisesRegex(RuntimeError, "未调用"):
                cli.main(["build", str(self.spec)])

    def test_plan_pages_rejects_bad_geometry(self):
        original = sch_draw.plan_drawing
        args = ["plan-pages", str(self.spec), "--symbols", str(self.symbols)]
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(0, ebx_cli.dispatch(args))
        self.assertIn("overlaps 0", err.getvalue())
        with patch(
            "ebxlib.sheets.plan",
            return_value={"pages": [dict(name="P1", parts=[], metrics={"overlaps": 1})]},
        ):
            self.assertNotEqual(0, ebx_cli.dispatch(args))
        self.assertIs(sch_draw.plan_drawing, original)

    def test_route_uses_ebx(self):
        snap, job = fixture()
        files = [str(self.base / f"{name}.json") for name in ("snapshot", "job", "patch")]
        ebx.save(files[0], snap)
        ebx.save(files[1], job)
        self.assertEqual(0, ebx_cli.dispatch(["route", *files]))
        self.assertTrue(ebx.read(files[2])["lines"])

    def launcher(self):
        entry = self.base / gate.NAME
        if gate.WINDOWS:
            from pip._vendor.distlib.scripts import ScriptMaker

            maker = ScriptMaker(None, str(self.base))
            maker.executable = subprocess.list2cmdline([sys.executable])
            maker.variants = {""}
            maker.make("easyboard = easyboard.cli:main")
        else:
            entry.write_text(f"#!{sys.executable}\nfrom easyboard.cli import main\n", encoding="utf8")
            entry.chmod(0o755)
        return entry

    def test_real_launcher(self):
        entry = self.launcher()
        original = gate.digest(entry)
        gate.manage("install", entry)
        gate.manage("install", entry)
        gate.manage("status", entry)

        def run(*args):
            return subprocess.run([str(entry), *args], cwd=self.base, capture_output=True, timeout=20)

        self.assertIn(b"[EBX]", run("ebx", "doctor").stdout)
        self.assertEqual(0, run("lint", self.spec).returncode)
        self.assertEqual(0, run("plan-pages", self.spec, "--symbols", self.symbols).returncode)
        self.assertEqual(2, run("build", "--stage=route", "missing.json").returncode)
        gate.manage("uninstall", entry)
        self.assertEqual(original, gate.digest(entry))

    def test_install_failure_and_collision(self):
        entry = self.launcher()
        original = gate.digest(entry)
        with patch.object(gate, "probe", side_effect=[None, ValueError("failed")]):
            with self.assertRaisesRegex(ValueError, "failed"):
                gate.manage("install", entry)
        self.assertEqual(original, gate.digest(entry))
        entry.write_bytes(b"unknown")
        with self.assertRaises(ValueError):
            gate.manage("install", entry)
        self.assertEqual(entry.read_bytes(), b"unknown")

    def test_backup_mismatch(self):
        entry = self.launcher()
        with patch.object(gate, "probe"):
            gate.manage("install", entry)
        installed = gate.digest(entry)
        next(self.base.glob("*.bak")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "校验失败"):
            gate.manage("uninstall", entry)
        self.assertEqual(installed, gate.digest(entry))
