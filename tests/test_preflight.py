"""No EDA process, real project or external device library is used."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_ebx import DesignSpec, ebx, schematic
import ebx_cli
from ebxlib import editor, preflight, sheets
from easyboard import pipeline
from easyboard.eda.cli import Session


class Preflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spec = self.root / "spec.json"
        self.folder = self.root / "draft 01"
        self.file = self.folder / preflight.REVIEW
        self.cfg, self.sym = schematic(4)
        self.cache = self.root / "cache.json"
        ebx.save(self.cache, dict(name="symbol_geometry", ok=True, output={"C100": self.sym}))
        connection = patch.object(
            editor, "connect", side_effect=AssertionError("must stay offline")
        )
        codes = patch(
            "ebxlib.overview.page_codes", side_effect=lambda n: [str(12345 + i) for i in range(n)]
        )
        codes.start()
        self.addCleanup(codes.stop)
        self.connection = connection.start()
        self.addCleanup(connection.stop)

    def preview(self):
        ebx.save(self.spec, self.cfg)
        self.assertEqual(
            ebx.run(["preview", str(self.spec), str(self.folder), "--symbols", str(self.cache)]), 0
        )
        result = ebx.read(self.file)
        for i, item in enumerate(result["pages"]):
            self.assertEqual(item["code"], "")
            item["code"] = str(12345 + i)
        return result

    def write(self, record, path=None):
        (path or self.file).write_text(json.dumps(record), encoding="utf8")

    def approve(self, record, ok=True):
        for i, item in enumerate(record["pages"], 1):
            item.update(ok=ok, notes=f"D{i} 的分区横向留白与标题对齐")
        self.write(record)

    def check(self, folder=None):
        return ebx.run(["precheck", str(self.spec), str(folder or self.folder)])

    def test_all_build_entries_stop_before_connection(self):
        ebx.save(self.spec, self.cfg)
        for prefix in ([], ["ebx"], ["--cli=fake"]):
            for args in (
                [],
                ["--stage=board", "--target", "new-project"],
                ["--stage", "schematic", "--target", "modify"],
            ):
                if prefix == ["ebx"] and not args:
                    continue
                with self.assertRaisesRegex(ValueError, "--preview"):
                    ebx_cli.dispatch([*prefix, "build", str(self.spec), *args])
        self.connection.assert_not_called()

    def test_pending_blank_wrong_ref_and_stale_spec(self):
        r = self.preview()
        for flag, note in [(None, ""), ("true", "D1 已核对"), (True, ""), (True, "D12 区域很清晰")]:
            r["pages"][0].update(ok=flag, notes=note)
            self.write(r)
            with self.assertRaisesRegex(ValueError, "待复核"):
                ebx_cli.dispatch(["build", str(self.spec), "--preview=" + str(self.folder)])
        self.approve(r)
        self.assertEqual(self.check(), 0)
        self.cfg["blocks"][0]["name"] = "另一区"
        self.write(self.cfg, self.spec)
        with self.assertRaisesRegex(ValueError, "变化"):
            self.check()

    def test_reject_pages_and_reorder(self):
        self.cfg["schematic"] = dict(layout="pages")
        self.cfg["blocks"] = [dict(name=f"Channel {i}", refs=[f"D{i}"]) for i in range(1, 5)]
        record = self.preview()
        self.approve(record)
        with self.assertRaisesRegex(ValueError, "pagination"):
            self.check()
        record["pagination"] = "用户要求每路独立一页"
        self.write(record)
        self.assertEqual(self.check(), 0)
        record["pages"].reverse()
        self.write(record)
        with self.assertRaisesRegex(ValueError, "页序"):
            self.check()
        record["pages"].pop()
        self.write(record)
        with self.assertRaisesRegex(ValueError, "全部图页"):
            self.check()

    def test_image_and_digest_cannot_both_be_replaced(self):
        from PIL import Image

        record = self.preview()
        self.approve(record)
        file = self.folder / "map-01.png"
        Image.new("RGB", (120, 120)).save(file)
        with self.assertRaisesRegex(ValueError, "变化"):
            self.check()
        record["pages"][0]["sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
        self.write(record)
        with self.assertRaisesRegex(ValueError, "渲染"):
            self.check()

    def test_reflow_is_fresh_persisted_and_used_by_build(self):
        self.cfg["blocks"] = [dict(name=f"支路{i}", refs=[f"D{i}"]) for i in range(1, 5)]
        record = self.preview()
        self.approve(record, False)
        with self.assertRaisesRegex(ValueError, "已自主重排"):
            ebx_cli.dispatch(["build", str(self.spec), "--preview", str(self.folder)])
        candidate = self.folder / "reflow"
        new = ebx.read(candidate / preflight.REVIEW)
        self.assertNotEqual(record["inputs"]["plan"], new["inputs"]["plan"])
        self.assertEqual(record["inputs"]["spec"], new["inputs"]["spec"])
        self.assertIsNone(new["pages"][0]["ok"])
        with self.assertRaisesRegex(ValueError, "待复核"):
            self.check(candidate)
        self.approve(record)
        with self.assertRaisesRegex(ValueError, "退回"):
            self.check()
        new["pages"][0].update(ok=True, code="12345", notes="D1 至 D4 分组顺序合理")
        self.write(new, candidate / preflight.REVIEW)
        spec = DesignSpec.load(self.spec)
        gate = preflight.Approval(candidate, self.spec, spec)
        with ebx.enhanced_planner(self.spec, gate):
            plan = pipeline.plan_drawing(spec, {q.ref: self.sym for q in spec.parts})
        self.assertEqual(plan.pop("draftApproval"), gate.proof)
        self.assertEqual(preflight.digest(plan), new["inputs"]["plan"])
        self.assertEqual(ebx.read(self.spec), self.cfg)

    def test_single_zone_can_change_whitespace_without_splitting(self):
        self.cfg, self.sym = schematic(7)
        self.approve(self.preview(), False)
        with self.assertRaisesRegex(ValueError, "已自主重排"):
            self.check()
        old = ebx.read(self.folder / "draft.json")
        new = ebx.read(self.folder / "reflow/draft.json")
        self.assertEqual(old["blocks"], new["blocks"])
        self.assertNotEqual(old["pages"][0]["parts"], new["pages"][0]["parts"])

    def test_bad_code_or_uninformative_note(self):
        record = self.preview()
        self.approve(record)
        record["pages"][0]["code"] = "89272"
        self.write(record)
        with self.assertRaisesRegex(ValueError, "PAGE CODE"):
            self.check()
        record["pages"][0].update(code="12345", notes="D1 yes")
        self.write(record)
        with self.assertRaisesRegex(ValueError, "待复核"):
            self.check()

    def test_cached_bluegray_reuses_model(self):
        self.cfg.update(schematic=dict(zoneStyle="bluegray"))
        self.cfg["blocks"][0]["mainRef"] = "D1"
        ebx.save(self.cache.with_name("draft-parts.json"), {"C100": {"manufacturerPart": "Demo"}})
        self.approve(self.preview())
        gate = preflight.Approval(self.folder, self.spec, DesignSpec.load(self.spec))
        gate.verify_geometry({"C100": self.sym}, {"C100": {"manufacturerPart": "Demo"}})
        with self.assertRaisesRegex(ValueError, "实际排版"):
            gate.verify_geometry({"C100": self.sym}, {"C100": {"manufacturerPart": "Other"}})

    def test_native_calls_require_validated_geometry_and_current_record(self):
        record = self.preview()
        self.approve(record)
        gate = preflight.Approval(self.folder, self.spec, DesignSpec.load(self.spec))
        with (
            patch.object(Session, "invoke", return_value={"C100": self.sym}) as api,
            ebx.enhanced_planner(self.spec, gate),
        ):
            for command in ("create_project", "add_board", "prepare_pages", "sch_refresh"):
                with self.assertRaisesRegex(ValueError, "实时符号"):
                    Session.invoke(object(), command, {})
            api.assert_not_called()
            Session.invoke(object(), "symbol_geometry", {})
            with self.assertRaisesRegex(ValueError, "排版复核"):
                Session.invoke(object(), "sch_refresh", {})
            self.approve(record, False)
            with self.assertRaisesRegex(ValueError, "已变化"):
                Session.invoke(object(), "create_project", {})
            self.assertEqual(api.call_count, 1)

    def test_exhausted_candidates_stop(self):
        self.approve(self.preview(), False)
        with patch.object(sheets, "alternate", side_effect=ValueError("no candidate")):
            with self.assertRaisesRegex(ValueError, "blocks"):
                self.check()
        self.assertTrue((self.folder / "rejected.json").exists())
        with self.assertRaisesRegex(ValueError, "退回"):
            self.check()

    def test_live_symbol_drift(self):
        self.approve(self.preview())
        spec = DesignSpec.load(self.spec)
        gate = preflight.Approval(self.folder, self.spec, spec)
        self.sym["pins"][0]["x"] -= 10
        with (
            patch.object(Session, "invoke", return_value={"C100": self.sym}),
            ebx.enhanced_planner(self.spec, gate),
        ):
            with self.assertRaisesRegex(ValueError, "实时符号"):
                Session.invoke(object(), "symbol_geometry", {})
            with self.assertRaises(ValueError):
                pipeline.plan_drawing(spec, {q.ref: self.sym for q in spec.parts})

    def test_plan_geometry_or_cache_damaged(self):
        self.approve(self.preview())
        for name in ("draft.json", "symbol_geometry.json", "draft-parts.json"):
            path = self.folder / name
            saved = path.read_bytes()
            self.write({"bad": True}, path)
            with self.assertRaisesRegex(ValueError, "变化"):
                self.check()
            path.write_bytes(saved)
