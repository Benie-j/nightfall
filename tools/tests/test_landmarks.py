#!/usr/bin/env python3
"""Tests de tools/check_landmarks.py et de analyze_mesh_cost.py (donnees synthetiques en memoire)."""
import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod


cl, ac, o2u, bym = load("check_landmarks"), load("analyze_mesh_cost"), load("osm_to_unity"), load("build_yopougon_map")


def raw_near(lat_lon, name, kind="node"):
    return {"type": kind, "id": 1, "lat": lat_lon[0], "lon": lat_lon[1], "tags": {"name": name}}


class LandmarkTests(unittest.TestCase):
    def test_fold_ignores_accents_and_case(self):
        self.assertEqual(cl.fold("Siporex après le FEU"), "siporex apres le feu")

    def test_named_feature_distance_is_measured_not_assumed(self):
        # Un element place a ~111 m au nord du repere Ficgayo doit etre mesure a ~111 m (et pas a une valeur fixee).
        lat, lon = o2u.FICGAYO
        raw = {"elements": [raw_near((lat + 0.001, lon), "Garage Test Ficgayo"), raw_near((lat, lon), "Rien")]}
        rep = cl.landmark_report(raw, None)["ficgayo"]
        self.assertEqual(rep["named_features"], 1)
        self.assertAlmostEqual(rep["min_dist_m"], 111.3, delta=0.5)

    def test_accented_and_alt_names_are_found(self):
        lat, lon = o2u.SIPOREX
        raw = {"elements": [{"type": "node", "id": 2, "lat": lat, "lon": lon, "tags": {"alt_name": "SIPOREX 2"}}]}
        self.assertEqual(cl.landmark_report(raw, None)["siporex"]["named_features"], 1)

    def test_way_position_uses_bounds_center(self):
        e = {"type": "way", "id": 3, "bounds": {"minlat": 5.35, "maxlat": 5.352, "minlon": -4.07, "maxlon": -4.068}}
        x, z = cl.element_xz(e)
        ref = o2u.local(5.351, -4.069, bym.LAT0, bym.LON0)
        self.assertAlmostEqual(x, ref[0], places=1); self.assertAlmostEqual(z, ref[1], places=1)


REFERENCE_DOC = ROOT / "docs" / "YOPOUGON_SIPOREX_FICGAYO.md"


@unittest.skipUnless(REFERENCE_DOC.is_file(), "docs/YOPOUGON_SIPOREX_FICGAYO.md absent de cet arbre : comparaison ignoree")
class ReferenceDocTests(unittest.TestCase):
    """Les constantes du code doivent etre celles du document de reference du projet (pas une verite de terrain)."""

    @classmethod
    def setUpClass(cls):
        cls.text = REFERENCE_DOC.read_text(encoding="utf-8")

    def pair(self, label):
        import re
        m = re.search(r"^%s\s*:\s*(-?[0-9.]+)\s*,\s*(-?[0-9.]+)\s*$" % label, self.text, re.M)
        self.assertIsNotNone(m, label)
        return float(m.group(1)), float(m.group(2))

    def test_landmarks_equal_document(self):
        self.assertEqual(self.pair("Siporex"), o2u.SIPOREX)
        self.assertEqual(self.pair("Ficgayo"), o2u.FICGAYO)

    def test_bbox_equals_document(self):
        import re
        v = {k: float(re.search(r"^- %s : (-?[0-9.]+)" % k, self.text, re.M).group(1)) for k in ("sud", "ouest", "nord", "est")}
        self.assertEqual((v["sud"], v["ouest"], v["nord"], v["est"]), (bym.SOUTH, bym.WEST, bym.NORTH, bym.EAST))


class CostAnalysisTests(unittest.TestCase):
    def test_counts_follow_osmworld_rules(self):
        import test_validate_yopougon_unity as tv
        r = ac.analyze(tv.sample(), nav_cell=3.0)
        self.assertEqual(r["buildings_used"], 10)
        self.assertEqual(r["building_vertices"], 10 * 5 * 4)           # 4 murs + toit de 4 points = 5n sommets
        self.assertEqual(r["building_triangles"], 10 * (2 * 4 + 2))
        # zone = reperes (0,0) et (300,0) +/- 200 m -> 700 x 400 m ; cellules de 3 m : ceil(700/3) * ceil(400/3)
        self.assertEqual(r["zone_m"], [700, 400])
        self.assertEqual(r["nav_cells"], 234 * 134)
        self.assertLessEqual(r["poi_meshes_max"], 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
