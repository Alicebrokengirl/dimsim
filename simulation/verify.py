"""Final acceptance checks for the exported OpenFOAM runs (no extra dependencies)."""
import argparse
import csv
import itertools
import math
from pathlib import Path
import unittest

from device import series
from model import CASES, RESULTS, air_at, change_percent, grid, load_results, read_config, scene, time_average
from isaac_app import Playback

CFG = read_config()
REFINED = None


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_results(CFG)

    def test_variable_isolation(self):
        for cases, changed in ((("near","far"), "distance"), (("off","near"), "on")):
            a, b = (CFG["scenarios"][case] for case in cases)
            self.assertEqual({k for k in a if a[k] != b[k]}, {changed})
        self.assertEqual(CFG["node_b"][2], 1.5)
        for case in CASES:
            self.assertLess(scene(CFG,case)["box"][1][1],-(CFG["door"]["width"]/2+.5))
        self.assertLess(CFG["node_b"][1], -CFG["door"]["width"]/2)

    def test_exports_and_geometry(self):
        self.assertEqual(set(self.data), set(CASES))
        xs, ys, zs = grid(CFG)
        step = CFG["timing"]["sample"]
        expected = list(range(0, CFG["timing"]["duration"]+1, step))
        for case, data in self.data.items():
            with self.subTest(case=case):
                geom = scene(CFG, case)
                self.assertEqual(data["geometry"], geom)
                self.assertEqual(data["grid"], dict(x=xs, y=ys, z=zs))
                self.assertTrue(all(air_at(geom[key], geom, CFG) for key in ("node_a", "node_b")))
                self.assertEqual([f["t"] for f in data["frames"]], expected)
                mask = [air_at((x,y,z), geom, CFG) for z,y,x in itertools.product(zs,ys,xs)]
                for f in data["frames"]:
                    self.assertEqual([v is not None for v in f["field"]], mask)
                    for v in (f["a"], f["b"], *f["field"]):
                        if v is not None:
                            self.assertTrue(math.isfinite(v) and 0 <= v <= 1)
                with (RESULTS / f"{case}.csv").open(newline="", encoding="utf-8") as file:
                    rows = csv.reader(file)
                    next(rows)
                    self.assertEqual([tuple(map(float,line)) for line in rows],
                                     [(f["t"], f["a"], f["b"]) for f in data["frames"]])

    def test_background_and_switch(self):
        for case, data in self.data.items():
            frames = data["frames"] if case == "off" else data["frames"][:1]
            for f in frames:
                self.assertEqual((f["a"], f["b"]), (0,0))
                self.assertTrue(all(v is None or v == 0 for v in f["field"]))
            self.assertEqual(data["budget"][0]["injected"], 0)
        self.assertEqual(self.data["off"]["budget"][-1]["inventory"], 0)

    def test_scalar_budget(self):
        for d in self.data.values():
            for b in d["budget"]:
                if b["injected"] > 0:
                    self.assertLess(abs(b["inventory"]+b["escaped"]-b["injected"])/b["injected"], 0.01)

    def test_device_workflow_and_wifi_replay(self):
        near = self.data["near"]["frames"]
        peak = max(f["b"] for k in ("near","far") for f in self.data[k]["frames"])
        connected = series("near", near, peak)
        outage = series("near", near, peak, wifi_demo=True)
        off = series("off", self.data["off"]["frames"], peak)
        far = series("far", self.data["far"]["frames"], peak)
        self.assertTrue(all(not x.running and x.led == 0 for x in off))
        self.assertTrue(any(x.led == 2 for x in connected+far))
        self.assertEqual([x.led for x in connected], [x.led for x in outage])
        self.assertEqual([x.pending for x in outage[2:5]], [2,4,6])
        self.assertFalse(any(x.advice for x in outage[2:5]))
        self.assertEqual(outage[5].replayed, 6)
        self.assertEqual(outage[-1].delivered, 2*len(outage))

    def test_weighted_mean_and_zero_denominator(self):
        frames = [{"t": 0, "b": 0}, {"t": 3, "b": 3}, {"t": 5, "b": 5}]
        self.assertAlmostEqual(time_average(frames, "b", 1, 4), 2.5)
        self.assertIsNone(change_percent(0, 1))

    def test_nearer_trial_exposes_entry_more(self):
        start, end = (CFG['timing'][key] for key in ('average_from','duration'))
        near, far = (time_average(self.data[k]['frames'],'b',start,end) for k in ('near','far'))
        self.assertGreater(near,far)

    def test_grid_sensitivity(self):
        if REFINED is None:
            self.skipTest("provide --refined work/sequence-fine after the second OpenFOAM run")
        fine = load_results(CFG, REFINED)
        before, after = "near", "far"
        start, end = (CFG["timing"][key] for key in ("average_from", "duration"))
        comparisons = []
        for data in (self.data, fine):
            a,b = (time_average(data[k]["frames"], "b", start, end) for k in (before, after))
            comparisons.append((b-a)/max(a,b))
        self.assertGreater(fine[before]["cells"], self.data[before]["cells"])
        self.assertGreater(fine[after]["cells"], self.data[after]["cells"])
        self.assertLess(abs(comparisons[0]-comparisons[1]), .12, comparisons)

    def test_space_sequence_needs_two_runs(self):
        p = Playback(40)
        for n in (0,1):
            p.advance(); p.advance()
            self.assertEqual((p.step,p.running),(n,True))
            p.tick(100)
            self.assertEqual((p.step,p.t,p.running),(n,40,False))
            p.advance()
        self.assertEqual(p.step,2)
        p.advance()
        self.assertEqual((p.step,p.t,p.running),(0,0,False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refined", type=Path)
    args = p.parse_args()
    REFINED = args.refined
    unittest.main(argv=[__file__], verbosity=2)
