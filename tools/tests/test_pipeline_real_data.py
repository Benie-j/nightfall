#!/usr/bin/env python3
"""Pipeline complet brut -> intermediaire -> Unity -> validation sur le VRAI export Overpass.
IGNORE (skip, avec raison) si data/yopougon_siporex_ficgayo_overpass_raw.json est absent.
Les comptes exacts ne sont exiges que si le sha256 du brut est celui de real_data_expected.json."""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import warnings

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "yopougon_siporex_ficgayo_overpass_raw.json"
EXPECTED = json.loads((pathlib.Path(__file__).with_name("real_data_expected.json")).read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT / "tools"))


@unittest.skipUnless(RAW.is_file(), "export Overpass brut absent (data/yopougon_siporex_ficgayo_overpass_raw.json) : tests sur donnees reelles ignores")
class RealPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.inter = os.path.join(cls.tmp.name, "i.json")
        cls.final = os.path.join(cls.tmp.name, "x", "yopougon_unity.json")
        run = lambda *a: subprocess.run([sys.executable] + list(a), cwd=ROOT, capture_output=True, text=True,
                                        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        cls.r1 = run("tools/build_yopougon_map.py", "--raw", str(RAW), "--out", cls.inter)
        cls.r2 = run("tools/osm_to_unity.py", cls.inter, cls.final)
        cls.r3 = run("tools/validate_yopougon_unity.py", cls.final)
        cls.exact = hashlib.sha256(RAW.read_bytes()).hexdigest() == EXPECTED["raw_sha256"]
        with open(cls.final, encoding="utf-8") as f:
            cls.m = json.load(f)
        with open(cls.inter, encoding="utf-8") as f:
            cls.src = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_stages_succeed(self):
        for r in (self.r1, self.r2, self.r3):
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("VALIDE", self.r3.stdout)

    def test_attribution_and_license(self):
        self.assertEqual(self.m["attribution"], "\u00a9 OpenStreetMap contributors")
        self.assertEqual(self.m["license"], "ODbL")

    def test_exact_counts_when_raw_is_the_audited_export(self):
        if not self.exact:
            self.skipTest("brut different de l'export audite (sha256) : comptes exacts non verifies")
        self.assertEqual((len(self.m["buildings"]), len(self.m["roads"]), len(self.m["places"])),
                         (EXPECTED["buildings"], EXPECTED["roads"], EXPECTED["places"]))
        self.assertEqual(self.m["place_categories"], EXPECTED["categories"])
        osm_types = {}
        for p in self.m["places"]:
            osm_types[p["osm_type"]] = osm_types.get(p["osm_type"], 0) + 1
        self.assertEqual(osm_types, EXPECTED["osm_types"])
        if hashlib.sha256(pathlib.Path(self.final).read_bytes()).hexdigest() != EXPECTED["final_sha256_informational"]:
            warnings.warn("sha256 du JSON final different de la preuve (arrondis flottants/plateforme possibles) : comptes identiques")

    def test_requested_categories_are_present(self):
        cats = self.m["place_categories"]
        for c in ("school", "pharmacy", "shop", "fuel", "restaurant", "transport"):
            self.assertGreater(cats.get(c, 0), 0, c)

    def test_way_places_use_a_point_inside_their_polygon(self):
        import osm_to_unity as o2u
        by_id = {p["osm_id"]: p for p in self.src["places"] if p.get("type") == "way"}
        ways = [p for p in self.m["places"] if p["osm_type"] == "way"]
        self.assertGreater(len(ways), 0)
        for p in ways:
            path = by_id[p["osm_id"]]["path"]
            ring = [tuple(q) for q in path[:-1]]
            self.assertTrue(o2u._in_ring((p["x"], -p["z"]), ring), "lieu way %s hors de son polygone" % p["osm_id"])
            self.assertNotEqual((p["x"], p["z"]), (round(path[0][0], 2), round(-path[0][1], 2)), "premier sommet utilise")

    def test_landmarks_inside_buildings_are_relocated(self):
        import validate_yopougon_unity as val
        _, warns, stats = val.validate_unity_map(self.m)
        for name in ("siporex", "ficgayo"):
            s = stats["landmark_" + name]
            self.assertTrue(s["inside_building"] and s["relocated"], name)
            self.assertLess(s["relocation_m"], val.RELOCATE_MAX)

    def test_failed_validation_does_not_write_output(self):
        with tempfile.TemporaryDirectory() as d:
            inter, final = os.path.join(d, "i.json"), os.path.join(d, "o.json")
            with open(inter, "w") as f:
                json.dump({"schema_version": 1, "origin": {"lat": 5.35, "lon": -4.07}, "buildings": [], "roads": [], "places": []}, f)
            r = subprocess.run([sys.executable, "tools/osm_to_unity.py", inter, final], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertFalse(os.path.exists(final))


if __name__ == "__main__":
    unittest.main(verbosity=2)
