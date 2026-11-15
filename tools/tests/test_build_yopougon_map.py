#!/usr/bin/env python3
"""Tests de tools/build_yopougon_map.py (donnees SYNTHETIQUES en memoire, uniquement pour les tests)."""
import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
SPEC = importlib.util.spec_from_file_location("build_yopougon_map", ROOT / "tools" / "build_yopougon_map.py")
bym = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bym)

SQUARE = [{"lat": 5.350, "lon": -4.070}, {"lat": 5.350, "lon": -4.0699}, {"lat": 5.3501, "lon": -4.0699},
          {"lat": 5.3501, "lon": -4.070}, {"lat": 5.350, "lon": -4.070}]


def way(wid, tags, geometry):
    return {"type": "way", "id": wid, "tags": tags, "nodes": list(range(len(geometry))), "geometry": geometry}


class BuildTests(unittest.TestCase):
    def raw(self, *elements):
        return {"version": 0.6, "osm3s": {"timestamp_osm_base": "2026-01-01T00:00:00Z"}, "elements": list(elements)}

    def test_geometry_format(self):
        osm = self.raw(way(1, {"building": "yes", "building:levels": "3"}, SQUARE),
                       way(2, {"highway": "residential"}, SQUARE[:2]),
                       {"type": "node", "id": 3, "lat": 5.35, "lon": -4.07, "tags": {"amenity": "school", "name": "E"}})
        r = bym.convert_raw(osm)
        self.assertEqual((len(r["buildings"]), len(r["roads"]), len(r["places"])), (1, 1, 1))
        self.assertEqual(r["buildings"][0]["levels"], 3)
        self.assertTrue(r["buildings"][0]["height_is_estimated"])
        self.assertEqual(r["attribution"], "\u00a9 OpenStreetMap contributors")
        self.assertEqual(r["osm_timestamp"], "2026-01-01T00:00:00Z")

    def test_legacy_nodes_format(self):
        osm = self.raw(*[{"type": "node", "id": i, "lat": g["lat"], "lon": g["lon"]} for i, g in enumerate(SQUARE)],
                       {"type": "way", "id": 9, "tags": {"building": "yes"}, "nodes": [0, 1, 2, 3, 0]},
                       {"type": "way", "id": 10, "tags": {"highway": "path"}, "nodes": [0, 1]})
        # le dernier noeud (id 0) referme l'anneau : on reutilise les ids de SQUARE[0]
        r = bym.convert_raw(osm)
        self.assertEqual(len(r["buildings"]), 1)

    def test_open_or_incomplete_building_dropped(self):
        open_ring = SQUARE[:4]
        holes = SQUARE[:2] + [None] + SQUARE[3:]
        osm = self.raw(way(1, {"building": "yes"}, open_ring), way(2, {"building": "yes"}, holes),
                       way(3, {"highway": "path"}, SQUARE[:2]))
        r = bym.convert_raw(osm)
        self.assertEqual(r["buildings"], [])
        self.assertEqual(r["skipped"]["building_open_or_incomplete"], 2)

    def test_height_and_level_parsing(self):
        self.assertEqual(bym.parse_metres("12"), 12.0)
        self.assertEqual(bym.parse_metres("12,5 m"), 12.5)
        for bad in ("nan", "inf", "-3", "0", "10;12", "abc", None, "1e3"):
            self.assertIsNone(bym.parse_metres(bad), bad)
        self.assertEqual(bym.parse_levels("2"), 2)
        for bad in ("0", "-1", "2;3", "x", "99", None):
            self.assertIsNone(bym.parse_levels(bad), bad)

    def test_projection_center_and_north(self):
        self.assertEqual(bym.local_xy(bym.LAT0, bym.LON0), [0.0, 0.0])
        x, z = bym.local_xy(bym.LAT0 + 0.001, bym.LON0 + 0.001)
        self.assertGreater(x, 0)      # est = +x
        self.assertLess(z, 0)         # nord = -z (convention Godot de l'intermediaire)

    def test_rejects_invalid_exports(self):
        for bad in ({}, {"elements": []}, {"elements": [1]}, [],
                    {"remark": "runtime error: Query timed out", "elements": [way(1, {"building": "yes"}, SQUARE)]}):
            with self.assertRaises(bym.RawDataError):
                bym.validate_raw(bad)
        with self.assertRaises(bym.RawDataError):   # seuils de quantite
            bym.convert_raw(self.raw(way(1, {"building": "yes"}, SQUARE)), min_buildings=2)

    def test_duplicates_are_ignored(self):
        w = way(1, {"building": "yes"}, SQUARE)
        r = bym.convert_raw(self.raw(w, w, way(2, {"highway": "path"}, SQUARE[:2])))
        self.assertEqual(len(r["buildings"]), 1)
        self.assertEqual(r["skipped"]["duplicate"], 1)

    def test_building_with_poi_tag_is_also_a_place(self):
        osm = self.raw(way(1, {"building": "yes", "amenity": "restaurant", "name": "Chez X"}, SQUARE),
                       way(2, {"building": "yes"}, SQUARE), way(3, {"highway": "path"}, SQUARE[:2]))
        r = bym.convert_raw(osm)
        self.assertEqual(len(r["buildings"]), 2)
        self.assertEqual([(p["osm_id"], p["type"]) for p in r["places"]], [(1, "way")])
        self.assertEqual(len(r["places"][0]["path"]), len(SQUARE))

    def test_main_missing_raw_returns_error(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(bym.main(["--raw", os.path.join(d, "absent.json"), "--out", os.path.join(d, "o.json")]), 1)
            self.assertFalse(os.path.exists(os.path.join(d, "o.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
