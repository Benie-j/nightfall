#!/usr/bin/env python3
"""CONTRAT STATIQUE entre OsmWorld.cs et les scripts Python (analyse de TEXTE).
Ce n'est ni une compilation ni une execution C# : il detecte seulement une derive de constantes ou la disparition
des garde-fous attendus. Le comportement reel dans Unity n'est pas teste ici.
"""
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import validate_yopougon_unity as val  # noqa: E402

OSM = ROOT / "UnityProject" / "Assets" / "Nightfall" / "Scripts" / "World" / "OsmWorld.cs"
MISSION = ROOT / "UnityProject" / "Assets" / "Nightfall" / "Scripts" / "Missions" / "MissionController.cs"


def const(src, name):
    m = re.search(r"\b%s\s*=\s*([0-9.]+)f?\b" % re.escape(name), src)
    assert m, "constante C# introuvable : " + name
    return float(m.group(1))


@unittest.skipUnless(OSM.is_file(), "OsmWorld.cs absent de cet arbre : test ignore")
class CSharpContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = OSM.read_text(encoding="utf-8")

    def test_numeric_bounds_match_python_validator(self):
        pairs = {"MaxHeight": val.MAX_HEIGHT, "MaxLevels": val.MAX_LEVELS, "MinRoadWidth": val.MIN_ROAD_WIDTH,
                 "MaxRoadWidth": val.MAX_ROAD_WIDTH, "MaxPois": val.MAX_POIS, "MaxRelocate": val.RELOCATE_MAX,
                 "RelocateCandidates": val.RELOCATE_K, "MaxAbsCoord": val.MAX_ABS, "MinSpawnPoints": 8}
        for name, expected in pairs.items():
            self.assertEqual(const(self.src, name), float(expected), name)

    def test_categories_match_python(self):
        for c in val.CATEGORIES:
            self.assertIn('case "%s":' % c, self.src, c)
        enum = re.search(r"enum PoiCategory\s*\{([^}]*)\}", self.src).group(1)
        names = [n.split("=")[0].strip().lower() for n in enum.split(",")]
        self.assertEqual(names, ["other"] + list(val.CATEGORIES))

    def test_json_classes_declare_every_field_written_by_python(self):
        place = re.search(r"class OsmPlaceJson \{([^}]*)\}", self.src).group(1)
        for f in ("osm_id", "osm_type", "key", "kind", "category", "name", "x", "z"):
            self.assertRegex(place, r"\b%s\b" % f)

    def test_validation_guards_present(self):
        for token in ("RequireSaneMesh(\"Routes\"", "RequireSaneMesh(\"Batiments_\"", "RequireSaneMesh(\"Lieux_\"",
                      "!(height > 0f)", "!(Mathf.Abs(area) >= 1f)", "!(len >= 0.05f)", "Resources.UnloadAsset",
                      "b.height_m > MaxHeight", "r.width > MaxRoadWidth", "b.levels > MaxLevels", "void OnDestroy()"):
            self.assertIn(token, self.src, token)

    def test_no_per_place_gameobject(self):
        body = self.src[self.src.index("void BuildPlaces("):self.src.index("static void AddMarker(")]
        self.assertEqual(len(re.findall(r"new GameObject\(", body)), 1)       # un seul, dans la boucle PAR CATEGORIE
        self.assertIn("for (int c = 1; c < PoiCategoryCount; c++)", body)
        loop_over_places = body[:body.index("for (int c = 1;")]
        self.assertNotIn("new GameObject", loop_over_places)
        self.assertNotIn("CreatePrimitive", body)

    def test_fallback_architecture_is_preserved(self):
        self.assertIn("return null;", self.src[self.src.index("public static OsmWorld Create("):self.src.index("public static bool TryLoadMap(")])
        self.assertIn("InvalidOperationException", self.src)


@unittest.skipUnless(MISSION.is_file(), "MissionController.cs absent de cet arbre : test ignore")
class MissionContractTests(unittest.TestCase):
    def test_mission_one_only_and_citygenerator_fallback(self):
        src = MISSION.read_text(encoding="utf-8")
        self.assertIn("if (def.Number == 1)", src)
        self.assertIn("osm = OsmWorld.Create(transform);", src)
        self.assertNotIn("OsmWorld.Available", src)
        self.assertIn("city = cityGo.AddComponent<CityGenerator>();", src)
        self.assertIn("var streamer = gameObject.AddComponent<SectorStreamer>();", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
