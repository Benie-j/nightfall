#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mesure ce que l'export OSM permet (ou non) de dire sur les reperes de jeu Siporex / Ficgayo.

Les coordonnees des reperes (osm_to_unity.SIPOREX / FICGAYO) sont celles de docs/YOPOUGON_SIPOREX_FICGAYO.md, qui ne
cite aucune source de terrain : elles restent une decision de conception. Ce script ne les "justifie" pas : il publie
des MESURES reproductibles sur l'export brut
(distance aux elements OSM dont le nom contient le toponyme, position par rapport aux batiments et aux routes).
Usage : python3 tools/check_landmarks.py [--raw RAW.json] [--final yopougon_unity.json]
"""
import argparse
import json
import math
import os
import statistics
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_yopougon_map as bym  # noqa: E402
import osm_to_unity as o2u        # noqa: E402
import validate_yopougon_unity as val  # noqa: E402

NAME_KEYS = ("name", "alt_name", "old_name", "name:fr", "official_name", "short_name", "loc_name")
FINAL = bym.ROOT / "UnityProject" / "Assets" / "Nightfall" / "Resources" / "Data" / "yopougon_unity.json"


def fold(text):
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def element_xz(e):
    """Position (x est, z nord) en metres, repere Unity. Way : centre de sa boite englobante."""
    if e.get("type") == "node":
        lat, lon = e["lat"], e["lon"]
    else:
        b = e["bounds"]
        lat, lon = (b["minlat"] + b["maxlat"]) / 2.0, (b["minlon"] + b["maxlon"]) / 2.0
    return o2u.local(lat, lon, bym.LAT0, bym.LON0)


def named_features(raw, token):
    out = []
    for e in raw.get("elements", []):
        tags = e.get("tags") or {}
        text = fold(" ".join(str(tags[k]) for k in NAME_KEYS if k in tags))
        if token in text and (e.get("type") == "node" or "bounds" in e):
            out.append({"type": e["type"], "id": e["id"], "name": tags.get("name", ""), "xz": element_xz(e)})
    return out


def landmark_report(raw, final):
    rep = {}
    for token, ll in (("siporex", o2u.SIPOREX), ("ficgayo", o2u.FICGAYO)):
        x, z = o2u.local(ll[0], ll[1], bym.LAT0, bym.LON0)
        feats = named_features(raw, token)
        for f in feats:
            f["dist_m"] = math.hypot(f["xz"][0] - x, f["xz"][1] - z)
        feats.sort(key=lambda f: f["dist_m"])
        item = {"landmark_xz": [round(x, 2), round(z, 2)], "named_features": len(feats)}
        if feats:
            d = [f["dist_m"] for f in feats]
            cx = statistics.mean(f["xz"][0] for f in feats); cz = statistics.mean(f["xz"][1] for f in feats)
            item.update(nearest=[(f["name"], f["type"], round(f["dist_m"], 1)) for f in feats[:5]],
                        median_dist_m=round(statistics.median(d), 1), min_dist_m=round(d[0], 1), max_dist_m=round(d[-1], 1),
                        within={str(r): sum(1 for v in d if v <= r) for r in (100, 200, 300, 500)},
                        centroid_dist_m=round(math.hypot(cx - x, cz - z), 1))
        if final:
            ok, rx, rz, moved, dist = val.relocate_landmark(final, x, z)
            item.update(inside_building=val.inside_any_building(final["buildings"], x, z), relocation_ok=ok,
                        relocated=moved, relocation_m=round(dist, 1), playable_point=[round(rx, 1), round(rz, 1)])
        rep[token] = item
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", default=str(bym.DEFAULT_RAW))
    ap.add_argument("--final", default=str(FINAL))
    a = ap.parse_args(argv)
    if not os.path.isfile(a.raw):
        print("ERREUR : export brut absent : %s" % a.raw); return 1
    with open(a.raw, encoding="utf-8") as f:
        raw = json.load(f)
    final = None
    if os.path.isfile(a.final):
        final = val.load_strict(a.final)
    print("Export OSM horodate :", (raw.get("osm3s") or {}).get("timestamp_osm_base", "inconnu"))
    for token, item in landmark_report(raw, final).items():
        print("\n== %s : repere (x=%.1f, z=%.1f) m" % (token.upper(), *item["landmark_xz"]))
        print("  elements OSM dont le nom contient '%s' : %d" % (token, item["named_features"]))
        if item["named_features"]:
            print("  distance repere -> plus proche %.1f m | mediane %.1f m | max %.1f m | centroide %.1f m" % (
                item["min_dist_m"], item["median_dist_m"], item["max_dist_m"], item["centroid_dist_m"]))
            print("  dans un rayon de (m) :", item["within"])
            for n, t, d in item["nearest"]:
                print("    %7.1f m  %-5s %s" % (d, t, n))
        if "inside_building" in item:
            print("  repere dans l'empreinte d'un batiment OSM : %s" % (item["inside_building"] or "non"))
            print("  point jouable retenu par OsmWorld (miroir Python) : %s (deplacement %.1f m, ok=%s)" % (
                item["playable_point"], item["relocation_m"], item["relocation_ok"]))
    print("\nLecture : les mesures decrivent l'export ci-dessus ; elles ne prouvent pas l'origine des coordonnees.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
