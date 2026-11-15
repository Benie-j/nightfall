#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ESTIMATION STATIQUE du cout de generation de la carte OSM (nombre de sommets, de requetes de navigation...).
Aucune mesure de temps, de memoire ou de fps : rien n'a ete execute dans Unity ni sur un appareil Android.
Reproduit les regles de OsmWorld.cs (zone jouable = reperes bruts +/- 200 m, chunks de 120 m x 4 couleurs).
Usage : python3 tools/analyze_mesh_cost.py [yopougon_unity.json] [--nav-cell 3.0]
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate_yopougon_unity as val  # noqa: E402

PAD, CELL, COLORS, MARKER_VERTS = 200.0, 120.0, 4, 20


def analyze(m, nav_cell=3.0):
    zx0, zx1 = min(m["siporex_x"], m["ficgayo_x"]) - PAD, max(m["siporex_x"], m["ficgayo_x"]) + PAD
    zz0, zz1 = min(m["siporex_z"], m["ficgayo_z"]) - PAD, max(m["siporex_z"], m["ficgayo_z"]) + PAD
    inside = lambda x, z: zx0 <= x <= zx1 and zz0 <= z <= zz1
    anyin = lambda pts: any(inside(pts[2 * i], pts[2 * i + 1]) for i in range(len(pts) // 2))
    w, h = zx1 - zx0, zz1 - zz0
    res = {"zone_m": [round(w), round(h)], "nav_cell_m": nav_cell,
           "nav_cells": math.ceil(w / nav_cell) * math.ceil(h / nav_cell)}
    chunks, verts, tris, maxn, sum_n3, used = {}, 0, 0, 0, 0, 0
    for b in m["buildings"]:
        if not anyin(b["pts"]):
            continue
        n = len(b["pts"]) // 2
        used += 1
        v, t = 5 * n, 2 * n + max(0, n - 2)      # murs 4n + toit n sommets ; murs 2n + toit n-2 triangles
        verts += v; tris += t; maxn = max(maxn, n); sum_n3 += n ** 3
        cx, cz = sum(b["pts"][0::2]) / n, sum(b["pts"][1::2]) / n
        key = (math.floor((cx - zx0) / CELL), math.floor((cz - zz0) / CELL), abs(b["osm_id"]) % COLORS)
        c = chunks.setdefault(key, [0, 0]); c[0] += v; c[1] += t
    res.update(buildings_total=len(m["buildings"]), buildings_used=used, building_vertices=verts, building_triangles=tris,
               chunks=len(chunks), max_chunk_vertices=max((c[0] for c in chunks.values()), default=0),
               max_chunk_triangles=max((c[1] for c in chunks.values()), default=0),
               max_footprint_points=maxn, ear_clipping_ops_upper_bound=sum_n3)
    segs = sum(len(r["pts"]) // 2 - 1 for r in m["roads"] if anyin(r["pts"]))
    res.update(roads_total=len(m["roads"]), road_segments_used=segs, road_vertices=4 * segs, road_triangles=2 * segs)
    pois = [p for p in m["places"] if p["category"] != "other" and inside(p["x"], p["z"])]
    pois = pois[:val.MAX_POIS]
    res.update(poi_markers=len(pois), poi_vertices=len(pois) * MARKER_VERTS, poi_meshes_max=6)
    res["mesh_colliders"] = len(chunks)
    res["json_entries_parsed"] = len(m["buildings"]) + len(m["roads"]) + len(m["places"])
    res["json_entries_used_share_pct"] = round(100.0 * (used + sum(1 for r in m["roads"] if anyin(r["pts"])) + len(pois)) /
                                               max(1, res["json_entries_parsed"]), 1)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    default = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "UnityProject", "Assets", "Nightfall", "Resources", "Data", "yopougon_unity.json")
    ap.add_argument("file", nargs="?", default=default)
    ap.add_argument("--nav-cell", type=float, default=3.0)
    a = ap.parse_args(argv)
    m = val.load_strict(a.file)
    r = analyze(m, a.nav_cell)
    r["json_bytes"] = os.path.getsize(a.file)
    print(json.dumps(r, indent=1, ensure_ascii=False))
    print("\nESTIMATION STATIQUE UNIQUEMENT : aucune mesure Android/Unity n'a ete faite.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
