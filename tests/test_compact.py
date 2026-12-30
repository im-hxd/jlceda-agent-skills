"""Offline EBX regression checks. No EDA sessions or project writes."""
from pathlib import Path
import sys
import unittest
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/easyboard/scripts"))

import ebx
from easyboard import pipeline, sim
from easyboard.design import pcb_place, sch_draw
from easyboard.design.spec import DesignSpec
from ebxlib import router, sheets, simulation


class Geometry(unittest.TestCase):
    def test_quadrant_noise(self):
        pad = dict(num="B9", w=29.921, h=59.055, layer=1, x=150, y=150, net="VBUS")
        data = dict(pads={"J1": {"pads": [pad]}}, outline=[0, 0, 500, 500], lines=[], vias=[])
        job = dict(grid=5, edge=12, clearance=6, via=[12, 25])
        for angle in [-90, -90.00000000000001, 270.000000000001, 0, 180, 359.99999999999994, 45, 89.99]:
            pad["rot"] = angle
            w, h = router.Grid(data, job, {1: "TOP", 2: "BOTTOM"}).pads["J1.B9"][-2:]
            if angle in (45, 89.99):
                self.assertEqual(w, h)
                self.assertGreater(w, 66)
            elif angle < 0 or round(angle) == 270:
                self.assertEqual((w, h), (59.055, 29.921))
            else:
                self.assertEqual((w, h), (29.921, 59.055))

    def test_adjacent_flags(self):
        for ref, side, pins in [
            ("J1", "right", [("A12", -30, "GND"), ("A9", -20, "VBUS"), ("B5", -10, "CC2"),
                             ("A5", 0, "CC1"), ("B9", 10, "VBUS"), ("B12", 20, "GND")]),
            ("U1", "left", [("3", -10, "5V"), ("2", 0, "GND"), ("1", 10, "5V")]),
            ("U2", "left", [("10", -45, "LED_USER"), ("9", -35, "3V3"), ("7", -15, "GND")]),
        ]:
            d = sch_draw.Draw(ref)
            sheets.terminals(d, [((ref, n), (0, y, side), net) for n, y, net in pins])
            self.assertEqual(len(d.wires), len(pins))
            flags = {(f["x"], f["y"]): f["net"] for f in d.flags}
            expected = {y: net for _, y, net in pins}
            for wire in d.wires:
                path = wire["line"]
                net = wire.get("net") or flags[tuple(path[-1])]
                self.assertEqual(expected.pop(path[0][1]), net)
                for (x, y), (X, Y) in zip(path, path[1:]):
                    self.assertTrue((x == X) != (y == Y))
            for i, a in enumerate(d.rects):
                for b in d.rects[i+1:]:
                    if a[4] != b[4]:
                        self.assertFalse(sheets.hit(a, b), (a, b))

    def test_compact_page(self):
        sizes = [(410, 265), (310, 265), (355, 265), (740, 270), (355, 270), (390, 140)]
        plan = sheets.pack([[(w, h, [])] for w, h in sizes], 1120, 590, False)
        self.assertEqual([q[0] for q in plan], [1] * 6)
        placed = []
        for _, x, y, w, h, _ in plan:
            self.assertTrue(x + w <= 1120 and (y+h <= 590 or (x+w <= 400 and y+h <= 770)))
            rect = (x, y, x + w, y + h)
            self.assertFalse(any(sheets.hit(rect, b) for b in placed))
            placed.append(rect)
        wide = [[(900, 350, [])]] * 2
        self.assertEqual(sheets.pack(wide, 1120, 590, False)[-1][0], 2)


def indicator():
    spec = DesignSpec.from_dict(dict(
        project=dict(name="indicator"), parts=[dict(ref=r, lcsc=c) for r, c in
                                              [("J1", "C1"), ("R1", "C2"), ("D1", "C3")]],
        nets={"IN": ["J1.1", "R1.1"], "LIGHT": ["R1.2", "D1.2"], "GND": ["J1.2", "D1.1"]},
        netProps={"IN": dict(kind="signal", simVoltageV=3.3, simResistanceOhm=25)}))
    parts = {"C1": {}, "C2": {"params": {"Value": "1kΩ"}},
             "C3": {"params": {"Voltage - Forward(Vf)": "2V", "Forward Current": "20mA"}}}
    symbols = {code: {"pins": [dict(pinNumber=str(n), pinName=name) for n, name in enumerate(names, 1)]}
               for code, names in [("C1", ["IN", "GND"]), ("C2", ["1", "2"]), ("C3", ["K", "A"])]}
    return spec, parts, symbols


class Integration(unittest.TestCase):
    def test_polarity_and_source(self):
        spec, parts, symbols = indicator()
        before = deepcopy((spec, symbols))
        original = sim.build_model
        with ebx.routing_disabled():
            model = sim.build_model(spec, parts, symbols=symbols)
            self.assertIn("DD1 light 0 Dd1", model["netlist"])
            self.assertIn(" 0 DC 3.3", model["netlist"])
            self.assertIn(" in 25", model["netlist"])
            self.assertEqual(before, (spec, symbols))
            with self.assertRaises(simulation.ModelError):
                sim.build_model(spec, parts)
            for bad in (float("nan"), "3.3", False):
                spec.net_props["IN"]["simVoltageV"] = bad
                with self.assertRaises(simulation.ModelError):
                    sim.build_model(spec, parts, symbols=symbols)
            spec.net_props["IN"] = dict(kind="signal", voltageV=5)
            unpowered = sim.build_model(spec, parts, symbols=symbols)
            self.assertNotIn("ebx_src", unpowered["netlist"])
            self.assertTrue(any("simVoltageV" in s for s in unpowered["assumptions"]))
        self.assertIs(original, sim.build_model)

    def test_ambiguous_symbol_and_conflicting_drive(self):
        spec, parts, symbols = indicator()
        with ebx.routing_disabled():
            spec.net_props["IN"]["kind"] = "power"
            with self.assertRaises(simulation.ModelError):
                sim.build_model(spec, parts, symbols=symbols)
            spec.net_props.clear()
            symbols["C3"]["pins"][0]["pinName"] = "1"
            with self.assertRaises(simulation.ModelError):
                sim.build_model(spec, parts, symbols=symbols)

    def test_auto_frame(self):
        spec, _, _ = indicator()
        fps = {}
        for ref, pins in spec.pins_by_ref().items():
            fps[ref] = dict(primitiveId=ref, pads=[
                dict(dx=(int(num)-1.5)*60, dy=0, w=22, h=30, rot=0, num=num, net=n, layer=1)
                for num, n in pins.items()])
        original = pcb_place.plan_pcb
        with ebx.routing_disabled():
            plan = pipeline.plan_pcb(spec, fps, (0, 0), "ccw")
            pads = pcb_place.pads_from_plan(fps, plan)
            self.assertTrue(pcb_place.check_pcb(pads, plan["boardMil"], spec, plan)["ok"])
            self.assertTrue(any("EBX" in s for s in plan["notes"]))
            for axis, k in enumerate(("x", "y")):
                for part in pads.values():
                    for p in part["pads"]:
                        box = pcb_place._pad_extent(p)
                        margin = spec.board_margin * pcb_place.MIL + pcb_place.COURTYARD
                        self.assertGreaterEqual(box[axis], margin - .1)
                        self.assertLessEqual(box[axis + 2], plan["boardMil"][axis] - margin + .1)
            spec.board_auto = False
            spec.pcb_placement = {"J1": {"atMm": [4, 5], "rotation": 0}}
            fixed = pcb_place.plan_pcb(spec, fps, (1200, 900), "ccw")
            self.assertEqual(fixed, original(spec, fps, (1200, 900), "ccw"))
        self.assertIs(original, pcb_place.plan_pcb)
