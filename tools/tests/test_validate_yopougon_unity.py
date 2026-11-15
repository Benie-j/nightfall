#!/usr/bin/env python3
"""Tests de tools/validate_yopougon_unity.py (donnees synthetiques en memoire)."""
import copy
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("validate_yopougon_unity", ROOT / "tools" / "validate_yopougon_unity.py")
val = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(val)


def sample():
    buildings = [{"osm_id": 1000 + i, "kind": "yes", "name": "", "levels": 1, "height_m": 0.0, "height_estimated": True,
                  "pts": [i * 3.0 + 10, 5.0, i * 3.0 + 12, 5.0, i * 3.0 + 12, 7.0, i * 3.0 + 10, 7.0]} for i in range(10)]
    roads = [{"osm_id": 2000 + i, "highway": "residential", "name": "", "width": 6.0,
              "pts": [0.0, 10.0 * i, 300.0, 10.0 * i]} for i in range(6)]
    return {"schema_version": 1, "source": "OpenStreetMap", "attribution": "\u00a9 OpenStreetMap contributors",
            "license": "ODbL", "siporex_x": 0.0, "siporex_z": 0.0, "ficgayo_x": 300.0, "ficgayo_z": 0.0,
            "buildings": buildings, "roads": roads, "places": [{"osm_id": 1, "osm_type": "node", "key": "amenity", "kind": "school", "category": "school", "name": "", "x": 1.0, "z": 2.0}]}


def check(m, **kw):
    p = dict(min_buildings=5, min_roads=3, min_spawn=2, min_pois=1)
    p.update(kw)
    return val.validate_unity_map(m, **p)


class ValidatorTests(unittest.TestCase):
    def test_valid_sample(self):
        errors, _, stats = check(sample())
        self.assertEqual(errors, [])
        self.assertGreaterEqual(stats["spawn_points_estimated"], 2)

    def mutated(self, fn):
        m = copy.deepcopy(sample()); fn(m); return check(m)[0]

    def test_detects_problems(self):
        cases = {
            "schema": lambda m: m.update(schema_version=2),
            "attribution": lambda m: m.update(attribution="OSM"),
            "license": lambda m: m.update(license="MIT"),
            "nan": lambda m: m["roads"][0]["pts"].__setitem__(0, float("nan")),
            "odd pts": lambda m: m["roads"][0]["pts"].append(1.0),
            "huge coordinate": lambda m: m["buildings"][0]["pts"].__setitem__(0, 99999.0),
            "same landmarks": lambda m: m.update(ficgayo_x=0.0, ficgayo_z=0.0),
            "dup id": lambda m: m["roads"][1].update(osm_id=m["roads"][0]["osm_id"]),
            "bad width": lambda m: m["roads"][0].update(width=0.0),
            "bad levels": lambda m: m["buildings"][0].update(levels=-1),
            "missing array": lambda m: m.pop("roads"),
            "huge height": lambda m: m["buildings"][0].update(height_m=1000.0),
            "inf height": lambda m: m["buildings"][0].update(height_m=float("inf")),
            "levels 61": lambda m: m["buildings"][0].update(levels=61),
            "road width 61": lambda m: m["roads"][0].update(width=61.0),
            "place nan": lambda m: m["places"][0].update(x=float("nan")),
            "place bad type": lambda m: m["places"][0].update(osm_type="relation"),
            "place bad category": lambda m: m["places"][0].update(category="hospital"),
            "place missing id": lambda m: m["places"][0].pop("osm_id"),
            "place dup": lambda m: m["places"].append(dict(m["places"][0])),
        }
        for name, fn in cases.items():
            self.assertTrue(self.mutated(fn), "non detecte : " + name)

    def test_same_id_for_node_and_way_places_is_allowed(self):
        m = sample()
        m["places"].append(dict(m["places"][0], osm_type="way"))
        self.assertEqual(check(m)[0], [])

    def test_poi_minimum_and_stats(self):
        errors, _, stats = check(sample(), min_pois=1)
        self.assertEqual(errors, [])
        self.assertEqual(stats["pois_in_zone"], {"school": 1})
        self.assertTrue(check(sample(), min_pois=5)[0])

    def test_landmark_inside_building_is_relocated_to_road(self):
        m = sample()
        m["buildings"].append({"osm_id": 9, "kind": "yes", "name": "", "levels": 1, "height_m": 0.0, "height_estimated": True,
                               "pts": [-10.0, -5.0, 10.0, -5.0, 10.0, 5.0, -10.0, 5.0]})
        self.assertEqual(val.inside_any_building(m["buildings"], 0.0, 0.0), 9)
        ok, rx, rz, moved, dist = val.relocate_landmark(m, 0.0, 0.0)
        self.assertTrue(ok and moved)
        self.assertIsNone(val.inside_any_building(m["buildings"], rx, rz))
        self.assertLessEqual(dist, val.RELOCATE_MAX)
        errors, warnings, stats = check(m)
        self.assertEqual(errors, [])
        self.assertTrue(stats["landmark_siporex"]["relocated"])
        self.assertTrue(any("deplace" in w for w in warnings))

    def test_landmark_inside_building_without_reachable_road_is_an_error(self):
        m = sample()
        m["buildings"].append({"osm_id": 9, "kind": "yes", "name": "", "levels": 1, "height_m": 0.0, "height_estimated": True,
                               "pts": [-10.0, -5.0, 10.0, -5.0, 10.0, 5.0, -10.0, 5.0]})
        m["roads"] = [dict(r, pts=[500.0, 500.0 + 10 * i, 800.0, 500.0 + 10 * i]) for i, r in enumerate(m["roads"])]
        self.assertFalse(val.relocate_landmark(m, 0.0, 0.0)[0])
        self.assertTrue(any("aucun point de route" in e for e in check(m, min_spawn=0)[0]))

    def test_clear_landmark_is_not_moved(self):
        self.assertEqual(val.relocate_landmark(sample(), 0.0, 0.0)[:4], (True, 0.0, 0.0, False))

    def test_minimum_counts(self):
        m = sample()
        self.assertTrue(check(m, min_buildings=50)[0])
        self.assertTrue(check(m, min_roads=50)[0])
        self.assertTrue(check(m, min_spawn=500)[0])

    def test_strict_loader_rejects_nan_constant(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            with open(p, "w") as f:
                f.write('{"a": NaN}')
            with self.assertRaises(ValueError):
                val.load_strict(p)


if __name__ == "__main__":
    unittest.main(verbosity=2)
