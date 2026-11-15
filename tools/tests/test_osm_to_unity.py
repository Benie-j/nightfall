#!/usr/bin/env python3
"""Tests de regression du convertisseur OSM vers Unity."""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "tools" / "osm_to_unity.py"
SPEC = importlib.util.spec_from_file_location("osm_to_unity", MODULE_PATH)
osm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(osm)


class OsmToUnityTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "schema_version": 1,
            "origin": {"lat": 5.35, "lon": -4.07},
            "buildings": [
                {
                    "osm_id": 101,
                    "footprint": [
                        [0, 0], [10, 0], [10, -8],
                        [0, -8], [0, 0]
                    ],
                    "levels": 2,
                    "height_m": 6.5,
                    "height_is_estimated": True,
                    "tags": {
                        "building": "residential",
                        "name": "Maison test"
                    }
                },
                {
                    "osm_id": 102,
                    "footprint": [[0, 0], [1, 1], [0, 0]],
                    "tags": {"building": "yes"}
                }
            ],
            "roads": [
                {
                    "osm_id": 201,
                    "path": [[0, 0], [5, -5]],
                    "tags": {
                        "highway": "residential",
                        "width": "7 m"
                    }
                },
                {
                    "osm_id": 202,
                    "path": [[0, 0]],
                    "tags": {"highway": "path"}
                }
            ],
            "places": [
                {
                    "osm_id": 301,
                    "position": [12.345, -6.789],
                    "tags": {"name": "Ecole test", "amenity": "school"}
                },
                {
                    "osm_id": 302,
                    "path": [[1.0, -2.0]],
                    "tags": {"shop": "supermarket"}
                },
                {
                    "osm_id": 303,
                    "tags": {"name": "Sans position"}
                }
            ]
        }

    def test_rejects_unknown_schema(self):
        with self.assertRaises(SystemExit):
            osm.convert({
                "schema_version": 2,
                "origin": {"lat": 0, "lon": 0}
            })

    def test_buildings(self):
        result = osm.convert(self.source)
        self.assertEqual(len(result["buildings"]), 1)
        b = result["buildings"][0]
        self.assertEqual(b["osm_id"], 101)
        self.assertEqual(b["kind"], "residential")
        self.assertEqual(b["name"], "Maison test")
        self.assertEqual(b["levels"], 2)
        self.assertTrue(b["height_estimated"])
        self.assertEqual(
            b["pts"],
            [0.0, 0.0, 10.0, 0.0, 10.0, 8.0, 0.0, 8.0]
        )

    def test_roads(self):
        result = osm.convert(self.source)
        self.assertEqual(len(result["roads"]), 1)
        road = result["roads"][0]
        self.assertEqual(road["width"], 7.0)
        self.assertEqual(road["pts"], [0.0, 0.0, 5.0, 5.0])

    def test_places(self):
        result = osm.convert(self.source)
        self.assertEqual(len(result["places"]), 2)
        self.assertEqual(result["places"][0]["kind"], "school")
        self.assertEqual(result["places"][0]["x"], 12.35)
        self.assertEqual(result["places"][0]["z"], 6.79)
        self.assertEqual(result["places"][1]["kind"], "supermarket")
        self.assertEqual(result["places"][1]["z"], 2.0)

    def test_metadata(self):
        result = osm.convert(self.source)
        self.assertEqual(result["schema_version"], 1)
        self.assertIn("OpenStreetMap", result["source"])
        self.assertIn("ODbL", result["license"])
        self.assertIn("siporex_x", result)
        self.assertIn("ficgayo_z", result)


class OsmToUnityRobustnessTests(unittest.TestCase):
    def base(self):
        return {"schema_version": 1, "origin": {"lat": 5.35, "lon": -4.07}, "buildings": [], "roads": [], "places": []}

    def test_json_has_no_nan_and_is_strict(self):
        import json
        src = self.base()
        src["roads"].append({"osm_id": 1, "path": [[0, 0], [5, -5]], "tags": {"highway": "residential", "width": "nan"}})
        src["roads"].append({"osm_id": 2, "path": [[0, 0], [5, -5]], "tags": {"highway": "residential", "width": "inf"}})
        out = osm.convert(src)
        json.dumps(out, allow_nan=False)   # leve ValueError s'il reste NaN/inf
        self.assertEqual([r["width"] for r in out["roads"]], [6.0, 6.0])

    def test_invalid_numbers_are_sanitised(self):
        src = self.base()
        src["buildings"].append({"osm_id": 5, "levels": -3, "height_m": float("nan"), "height_is_estimated": False,
                                 "footprint": [[0, 0], [10, 0], [10, -8], [0, -8], [0, 0]], "tags": {"building": "yes"}})
        b = osm.convert(src)["buildings"][0]
        self.assertEqual(b["levels"], 0)
        self.assertEqual(b["height_m"], 0.0)
        self.assertTrue(b["height_estimated"])

    def test_drops_self_intersecting_tiny_and_non_finite(self):
        src = self.base()
        bow = [[0, 0], [10, 10], [10, 0], [0, 10], [0, 0]]          # noeud papillon
        tiny = [[0, 0], [0.5, 0], [0.5, -0.5], [0, -0.5], [0, 0]]    # 0,25 m2
        bad = [[0, 0], [float("inf"), 0], [10, -8], [0, -8], [0, 0]]
        for i, fp in enumerate((bow, tiny, bad)):
            src["buildings"].append({"osm_id": i, "footprint": fp, "tags": {"building": "yes"}})
        out = osm.convert(src)
        self.assertEqual(out["buildings"], [])
        self.assertEqual(out["conversion_dropped"]["buildings_dropped"], 3)

    def test_duplicate_consecutive_points_removed(self):
        src = self.base()
        src["buildings"].append({"osm_id": 9, "footprint": [[0, 0], [0, 0], [10, 0], [10, -8], [0, -8], [0, 0]],
                                 "tags": {"building": "yes"}})
        self.assertEqual(len(osm.convert(src)["buildings"][0]["pts"]), 8)

    def test_skips_construction_roads_and_known_widths(self):
        src = self.base()
        src["roads"] = [
            {"osm_id": 1, "path": [[0, 0], [5, 0]], "tags": {"highway": "construction"}},
            {"osm_id": 2, "path": [[0, 0], [5, 0]], "tags": {"highway": "steps"}},
        ]
        roads = osm.convert(src)["roads"]
        self.assertEqual([r["osm_id"] for r in roads], [2])
        self.assertEqual(roads[0]["width"], 2.0)

    def test_attribution_defaults_to_copyright_text(self):
        self.assertEqual(osm.convert(self.base())["attribution"], "\u00a9 OpenStreetMap contributors")

    def test_write_atomic_creates_missing_directory(self):
        import json, tempfile, os
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a", "b", "out.json")
            osm.write_atomic(path, {"x": 1})
            with open(path) as f:
                self.assertEqual(json.load(f), {"x": 1})
            self.assertFalse(os.path.exists(path + ".tmp"))


class PlacesTests(unittest.TestCase):
    def base(self, *places):
        return {"schema_version": 1, "origin": {"lat": 5.35, "lon": -4.07}, "buildings": [], "roads": [], "places": list(places)}

    def test_classification(self):
        cases = [
            ({"amenity": "school"}, "school"), ({"amenity": "kindergarten"}, "school"), ({"amenity": "pharmacy"}, "pharmacy"),
            ({"amenity": "fuel"}, "fuel"), ({"amenity": "restaurant"}, "restaurant"), ({"amenity": "pub"}, "restaurant"),
            ({"amenity": "bus_station", "public_transport": "station"}, "transport"), ({"public_transport": "platform"}, "transport"),
            ({"amenity": "marketplace"}, "shop"), ({"shop": "kiosk"}, "shop"),
            ({"amenity": "place_of_worship"}, "other"), ({"tourism": "hotel"}, "other"), ({}, "other"),
        ]
        for tags, expected in cases:
            self.assertEqual(osm.classify_place(tags)[2], expected, tags)

    def test_shop_fuel_is_not_a_filling_station(self):
        # Dans l'export reel, shop=fuel = "Depot de Gaz" (bouteilles) : jamais une station-service.
        self.assertEqual(osm.classify_place({"shop": "fuel", "name": "Depot de Gaz"})[2], "shop")

    def test_ids_type_key_kind_are_kept(self):
        out = osm.convert(self.base(
            {"osm_id": 7, "type": "node", "position": [10.0, -20.0], "tags": {"amenity": "school", "name": "EPP"}},
            {"osm_id": 7, "type": "way", "path": [[0, 0], [10, 0], [10, -10], [0, -10], [0, 0]], "tags": {"shop": "mall", "name": "M"}}))
        a, b = out["places"]
        self.assertEqual((a["osm_id"], a["osm_type"], a["key"], a["kind"], a["category"], a["name"]), (7, "node", "amenity", "school", "school", "EPP"))
        self.assertEqual((b["osm_id"], b["osm_type"], b["key"], b["kind"], b["category"]), (7, "way", "shop", "mall", "shop"))
        self.assertEqual(out["place_categories"], {"school": 1, "shop": 1})

    def test_way_point_is_not_the_first_vertex(self):
        square = [[0, 0], [10, 0], [10, -10], [0, -10], [0, 0]]
        (x, z), method = osm.representative_point(square)
        self.assertEqual(method, "centroid")
        self.assertEqual((round(x, 3), round(z, 3)), (5.0, -5.0))
        out = osm.convert(self.base({"osm_id": 1, "type": "way", "path": square, "tags": {"shop": "x"}}))
        self.assertEqual((out["places"][0]["x"], out["places"][0]["z"]), (5.0, 5.0))   # z inverse pour Unity

    def test_concave_polygon_point_is_inside(self):
        # Un grand "U" : son centroide tombe dans le vide, le point retenu doit rester dans le polygone.
        u = [[0, 0], [30, 0], [30, -30], [20, -30], [20, -10], [10, -10], [10, -30], [0, -30], [0, 0]]
        c = osm._centroid(u[:-1])
        self.assertFalse(osm._in_ring(c, u[:-1]), "le test suppose un centroide hors polygone")
        (x, z), method = osm.representative_point(u)
        self.assertEqual(method, "interior")
        self.assertTrue(osm._in_ring((x, z), u[:-1]))

    def test_open_way_uses_midline(self):
        (x, z), method = osm.representative_point([[0, 0], [10, 0], [10, 10]])
        self.assertEqual(method, "midline")
        self.assertEqual((round(x, 3), round(z, 3)), (10.0, 0.0))   # 10 m sur 20 m : au coude

    def test_degenerate_paths(self):
        self.assertIsNone(osm.representative_point([]))
        self.assertIsNone(osm.representative_point([[float("nan"), 0]]))
        self.assertEqual(osm.representative_point([[3, 4]]), ((3, 4), "point"))

    def test_place_without_position_is_dropped_and_counted(self):
        out = osm.convert(self.base({"osm_id": 9, "tags": {"name": "?"}}))
        self.assertEqual((out["places"], out["conversion_dropped"]["places_dropped"]), ([], 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
