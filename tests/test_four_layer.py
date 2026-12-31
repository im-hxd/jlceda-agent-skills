"""Four-layer EBX regressions. Synthetic geometry only, no EDA sessions."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from test_ebx import fixture
from ebxlib import layers, router


def four_layer():
    board, job = fixture()
    # Dimensions from the upstream JLC04161H-7628 profile, in editor mil.
    board["physicalStackup"]["layers"] = [
        dict(layerId=lid, zIndex=z, layerType=kind, thickness=mm / 0.0254)
        for lid, z, kind, mm in (
            (1, 1000, "TOP", 0.035),
            (361, 1001, "SUBSTRATE", 0.2104),
            (15, 1001, "SIGNAL", 0.0152),
            (362, 1002, "SUBSTRATE", 1.065),
            (16, 1003, "SIGNAL", 0.0152),
            (363, 1004, "SUBSTRATE", 0.2104),
            (2, 9000, "BOTTOM", 0.035),
        )
    ]
    return board, job


class FourLayer(unittest.TestCase):
    def test_native_tie_independent_of_enumeration(self):
        board, job = four_layer()
        rows = board["physicalStackup"]["layers"]
        for _ in range(2):
            before = deepcopy(board)
            plan = router.propose(board, job)
            self.assertFalse(plan["errors"])
            self.assertIn("zIndex=1001", str(plan["physical"]["warnings"]))
            self.assertEqual(
                [r["layerId"] for r in plan["physical"]["layers"]], [1, 361, 15, 362, 16, 363, 2]
            )
            self.assertEqual([q["layer"] for q in plan["pours"]], [15, 16])
            self.assertEqual(board, before)
            rows[1], rows[2] = rows[2], rows[1]

    def test_other_duplicates_still_block(self):
        for index, z in ((4, 1001), (3, 1001), (5, 1003), (0, 1001)):
            with self.subTest(index=index):
                board, job = four_layer()
                board["physicalStackup"]["layers"][index]["zIndex"] = z
                with self.assertRaisesRegex(ValueError, "物理层序号重复"):
                    router.propose(board, job)
        board, job = four_layer()
        rows = board["physicalStackup"]["layers"]
        rows[1]["zIndex"] = rows[2]["zIndex"] = 1001.5
        with self.assertRaisesRegex(ValueError, "物理层序号重复"):
            router.propose(board, job)

    def test_native_tie_does_not_exempt_stackup_checks(self):
        board, job = four_layer()
        job["stackup"] = "JLC04161H-7628"
        self.assertFalse(router.propose(board, job)["errors"])
        rows = board["physicalStackup"]["layers"]
        # Change two physical layers but keep the total unchanged.
        rows[1]["thickness"] += 0.1
        rows[2]["thickness"] -= 0.1
        with self.assertRaisesRegex(ValueError, "361 thicknessMm.*15 thicknessMm"):
            router.propose(board, job)
        rows[1]["thickness"] = 59.449
        with self.assertRaisesRegex(ValueError, "标称"):
            router.propose(board, job)

    def test_native_tie_does_not_exempt_material_checks(self):
        board, job = four_layer()
        for r in board["physicalStackup"]["layers"][1::2]:
            r.update(material="FR4", permittivity=4.5)
        job["stackup"] = dict(thicknessMm=1.6, layers=layers.physical(board, job)["layers"])
        self.assertFalse(router.propose(board, job)["errors"])
        board["physicalStackup"]["layers"][1].update(material="other", permittivity=3.6)
        with self.assertRaisesRegex(ValueError, "material.*permittivity"):
            router.propose(board, job)

    def test_49_connections_borrow_unused_budget(self):
        board, job = four_layer()
        # One long connection costs 97 nodes. Each short one takes just nine.
        board["outline"][3] = 3500
        for i in range(48):
            net = f"N{i}"
            for ref, x in (("A", 60), ("B", 100)):
                pad = dict(num="1", x=x, y=450 + 60 * i, w=20, h=20, rot=0, net=net, layer=1)
                board["pads"][ref + str(i)] = {"pads": [pad]}
            job["links"].append({"from": f"A{i}.1", "to": f"B{i}.1", "net": net, "width": 8})
        job["nodes"] = 600
        plan = router.propose(board, job)
        self.assertEqual(len(plan["completed"]), 49)
        self.assertFalse(plan["errors"])
        self.assertFalse(plan["remaining"])
        self.assertLessEqual(plan["nodes"], job["nodes"])
        job["nodes"] = plan["nodes"] - 1
        limited = router.propose(board, job)
        self.assertEqual(limited["nodes"], job["nodes"])
        self.assertEqual(len(limited["completed"]), 48)
        self.assertEqual(limited["remaining"], job["links"][-1:])
        self.assertTrue(limited["errors"])

    def test_budget_not_reset_on_reverse_search(self):
        board, job = four_layer()
        job["nodes"] = 10
        original = router.Grid.route

        def fail_once(grid, link, zones):
            if not grid.visits:
                grid.visits += 4
                raise ValueError("blocked")
            return original(grid, link, zones)

        with patch.object(router.Grid, "route", fail_once):
            plan = router.propose(board, job)
        self.assertEqual(plan["nodes"], 10)
        self.assertEqual(plan["diagnostics"][0]["attempts"], 2)
        self.assertTrue(plan["remaining"])

    def test_timeout_preserves_all_unattempted_links(self):
        board, job = four_layer()
        job["seconds"] = 1
        with patch.object(router, "monotonic", side_effect=[0, 2]):
            plan = router.propose(board, job)
        self.assertEqual(plan["nodes"], 0)
        self.assertEqual(plan["remaining"], job["links"])
        self.assertTrue(plan["errors"])
