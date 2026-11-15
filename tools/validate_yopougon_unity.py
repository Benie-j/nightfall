#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validation du JSON final lu par OsmWorld.cs (Resources/Data/yopougon_unity.json).

Verifie le schema (champs de OsmMapJson), l'absence de NaN/inf, la coherence geometrique, l'attribution
ODbL et que la zone jouable contient assez de routes/batiments/points d'apparition.
Le calcul de la zone jouable et des points d'apparition REPRODUIT la logique de OsmWorld.cs
(approximation Python, non verifiee dans Unity).

Usage : python3 tools/validate_yopougon_unity.py FICHIER.json [--min-buildings N] [--min-roads N] [--min-spawn N]
Code de sortie : 0 = valide, 1 = invalide.
"""
import argparse
import json
import math
import sys

ATTRIBUTION = "\u00a9 OpenStreetMap contributors"
PAD = 200.0              # OsmWorld.Build : marge autour de Siporex/Ficgayo
MAX_ABS = 10000.0        # metres ; la bbox fait ~2,4 km
MAX_BYTES = 25 * 1024 * 1024
# Miroirs des constantes de OsmWorld.cs (controles par tools/tests/test_csharp_contract.py).
MAX_HEIGHT = 300.0
MAX_LEVELS = 60
MIN_ROAD_WIDTH, MAX_ROAD_WIDTH = 0.5, 60.0
MAX_POIS = 1000
RELOCATE_MAX = 150.0     # OsmWorld.MaxRelocate : distance max pour sortir un repere d'un batiment
RELOCATE_K = 24          # OsmWorld.RelocateCandidates
CATEGORIES = ("school", "pharmacy", "shop", "fuel", "restaurant", "transport")
ALL_CATEGORIES = CATEGORIES + ("other",)
OSM_TYPES = ("node", "way")


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _no_constants(name):
    raise ValueError("constante JSON interdite : " + name)


def load_strict(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f, parse_constant=_no_constants)


def estimate_spawn_points(roads, zone, siporex):
    """Reproduit OsmWorld.BuildRoads : un point toutes les >45 m de route, a >60 m de Siporex."""
    min_x, max_x, min_z, max_z = zone
    since, count = 0.0, 0
    inside = lambda x, z: min_x <= x <= max_x and min_z <= z <= max_z
    for r in roads:
        pts = r["pts"]
        n = len(pts) // 2
        if not any(inside(pts[2 * i], pts[2 * i + 1]) for i in range(n)):
            continue
        for i in range(n - 1):
            ax, az, bx, bz = pts[2 * i], pts[2 * i + 1], pts[2 * i + 2], pts[2 * i + 3]
            ln = math.hypot(bx - ax, bz - az)
            if ln < 0.05:
                continue
            since += ln
            if since > 45.0 and inside(bx, bz) and math.hypot(bx - siporex[0], bz - siporex[1]) > 60.0:
                count += 1
                since = 0.0
    return count


def inside_ring(x, z, pts):
    inside, n = False, len(pts) // 2
    for i in range(n):
        x1, z1, x2, z2 = pts[2 * i], pts[2 * i + 1], pts[2 * ((i + 1) % n)], pts[2 * ((i + 1) % n) + 1]
        if (z1 > z) != (z2 > z) and x < (x2 - x1) * (z - z1) / (z2 - z1) + x1:
            inside = not inside
    return inside


def inside_any_building(buildings, x, z):
    for b in buildings:
        pts, n = b["pts"], len(b["pts"]) // 2
        xs, zs = pts[0::2], pts[1::2]
        if x < min(xs) or x > max(xs) or z < min(zs) or z > max(zs):
            continue
        if inside_ring(x, z, pts):
            return b["osm_id"]
    return None


def relocate_landmark(m, x, z):
    """Miroir de OsmWorld.RelocateToRoad. Retourne (ok, rx, rz, deplace, distance_m).
    Un repere hors de tout batiment reste en place ; sinon on prend, parmi les RELOCATE_K points de route les plus
    proches, le premier (<= RELOCATE_MAX) qui n'est dans aucun batiment."""
    if inside_any_building(m["buildings"], x, z) is None:
        return True, x, z, False, 0.0
    cands = []
    for r in m["roads"]:
        q = r["pts"]
        for i in range(len(q) // 2 - 1):
            ax, az, bx, bz = q[2 * i], q[2 * i + 1], q[2 * i + 2], q[2 * i + 3]
            vx, vz = bx - ax, bz - az
            ln = vx * vx + vz * vz
            t = 0.0 if ln == 0 else max(0.0, min(1.0, ((x - ax) * vx + (z - az) * vz) / ln))
            cx, cz = ax + t * vx, az + t * vz
            cands.append((math.hypot(x - cx, z - cz), cx, cz))
    cands.sort()
    for d, cx, cz in cands[:RELOCATE_K]:
        if d > RELOCATE_MAX:
            break
        if inside_any_building(m["buildings"], cx, cz) is None:
            return True, cx, cz, True, d
    return False, x, z, False, 0.0


def validate_unity_map(m, min_buildings=100, min_roads=20, min_spawn=8, min_pois=10):
    """Retourne (errors, warnings, stats)."""
    errors, warnings, stats = [], [], {}
    err = errors.append
    if not isinstance(m, dict):
        return ["racine JSON : objet attendu"], warnings, stats
    if m.get("schema_version") != 1:
        err("schema_version doit valoir 1 (trouve : %r)" % m.get("schema_version"))
    if "OpenStreetMap" not in str(m.get("source", "")):
        err("source doit mentionner OpenStreetMap")
    if ATTRIBUTION not in str(m.get("attribution", "")):
        err("attribution doit contenir exactement : " + ATTRIBUTION)
    if "ODbL" not in str(m.get("license", "")):
        err("license doit mentionner ODbL")
    for k in ("siporex_x", "siporex_z", "ficgayo_x", "ficgayo_z"):
        if not _finite(m.get(k)):
            err("%s manquant ou non fini" % k)
    for k in ("buildings", "roads", "places"):
        if not isinstance(m.get(k), list):
            err("%s doit etre un tableau" % k)
    if errors:
        return errors, warnings, stats

    dist = math.hypot(m["siporex_x"] - m["ficgayo_x"], m["siporex_z"] - m["ficgayo_z"])
    stats["siporex_ficgayo_m"] = round(dist, 1)
    if not 50.0 <= dist <= 5000.0:
        err("distance Siporex-Ficgayo hors limites (50..5000 m) : %.1f" % dist)

    def check_pts(label, o, minpts):
        pts = o.get("pts")
        if not isinstance(pts, list) or len(pts) < minpts or len(pts) % 2:
            err("%s : pts invalide (liste paire d'au moins %d valeurs)" % (label, minpts)); return False
        for v in pts:
            if not _finite(v) or abs(v) > MAX_ABS:
                err("%s : coordonnee invalide %r" % (label, v)); return False
        return True

    ids = set()
    for b in m["buildings"]:
        label = "batiment %s" % (b.get("osm_id") if isinstance(b, dict) else "?")
        if not isinstance(b, dict) or not isinstance(b.get("osm_id"), int):
            err("batiment sans osm_id entier"); continue
        if b["osm_id"] in ids:
            err("%s : osm_id duplique" % label)
        ids.add(b["osm_id"])
        check_pts(label, b, 6)
        if not isinstance(b.get("levels"), int) or isinstance(b["levels"], bool) or not 0 <= b["levels"] <= MAX_LEVELS:
            err("%s : levels hors 0..%d" % (label, MAX_LEVELS))
        if not _finite(b.get("height_m")) or not 0 <= b["height_m"] <= MAX_HEIGHT:
            err("%s : height_m hors 0..%d" % (label, MAX_HEIGHT))
        if not isinstance(b.get("height_estimated"), bool):
            err("%s : height_estimated doit etre booleen" % label)
        if len(errors) > 25:
            err("... trop d'erreurs, arret"); return errors, warnings, stats
    ids = set()
    for r in m["roads"]:
        label = "route %s" % (r.get("osm_id") if isinstance(r, dict) else "?")
        if not isinstance(r, dict) or not isinstance(r.get("osm_id"), int):
            err("route sans osm_id entier"); continue
        if r["osm_id"] in ids:
            err("%s : osm_id duplique" % label)
        ids.add(r["osm_id"])
        check_pts(label, r, 4)
        if not _finite(r.get("width")) or not MIN_ROAD_WIDTH <= r["width"] <= MAX_ROAD_WIDTH:
            err("%s : width hors %s..%s" % (label, MIN_ROAD_WIDTH, MAX_ROAD_WIDTH))
        if len(errors) > 25:
            err("... trop d'erreurs, arret"); return errors, warnings, stats
    seen_places = set()
    for p in m["places"]:
        if not isinstance(p, dict) or not isinstance(p.get("osm_id"), int):
            err("lieu sans osm_id entier"); break
        label = "lieu %s" % p["osm_id"]
        if p.get("osm_type") not in OSM_TYPES:
            err("%s : osm_type doit valoir node ou way" % label); break
        if p.get("category") not in ALL_CATEGORIES:
            err("%s : category inconnue %r" % (label, p.get("category"))); break
        if not isinstance(p.get("kind"), str) or not isinstance(p.get("name"), str):
            err("%s : kind/name doivent etre des chaines" % label); break
        if not _finite(p.get("x")) or not _finite(p.get("z")) or abs(p["x"]) > MAX_ABS or abs(p["z"]) > MAX_ABS:
            err("%s : x/z invalide" % label); break
        if (p["osm_type"], p["osm_id"]) in seen_places:
            err("%s : (osm_type, osm_id) duplique" % label); break
        seen_places.add((p["osm_type"], p["osm_id"]))
    if errors:
        return errors, warnings, stats

    nb, nr = len(m["buildings"]), len(m["roads"])
    stats.update(buildings=nb, roads=nr, places=len(m["places"]))
    if nb < min_buildings:
        err("trop peu de batiments : %d (min %d)" % (nb, min_buildings))
    if nr < min_roads:
        err("trop peu de routes : %d (min %d)" % (nr, min_roads))

    zone = (min(m["siporex_x"], m["ficgayo_x"]) - PAD, max(m["siporex_x"], m["ficgayo_x"]) + PAD,
            min(m["siporex_z"], m["ficgayo_z"]) - PAD, max(m["siporex_z"], m["ficgayo_z"]) + PAD)
    inside = lambda x, z: zone[0] <= x <= zone[1] and zone[2] <= z <= zone[3]
    in_b = sum(1 for b in m["buildings"] if any(inside(b["pts"][2 * i], b["pts"][2 * i + 1]) for i in range(len(b["pts"]) // 2)))
    in_r = sum(1 for r in m["roads"] if any(inside(r["pts"][2 * i], r["pts"][2 * i + 1]) for i in range(len(r["pts"]) // 2)))
    spawn = estimate_spawn_points(m["roads"], zone, (m["siporex_x"], m["siporex_z"]))
    stats.update(buildings_in_zone=in_b, roads_in_zone=in_r, spawn_points_estimated=spawn)
    if in_b < max(1, min_buildings // 2):
        err("zone jouable : seulement %d batiments" % in_b)
    if in_r < max(1, min_roads // 2):
        err("zone jouable : seulement %d routes" % in_r)
    if spawn < min_spawn:
        err("zone jouable : %d points d'apparition estimes (min %d)" % (spawn, min_spawn))
    pois = {}
    for p in m["places"]:
        if p["category"] != "other" and inside(p["x"], p["z"]):
            pois[p["category"]] = pois.get(p["category"], 0) + 1
    stats["pois_in_zone"] = pois
    if sum(pois.values()) < min_pois:
        err("zone jouable : %d lieux categorises (min %d)" % (sum(pois.values()), min_pois))
    if sum(pois.values()) > MAX_POIS:
        warnings.append("zone jouable : %d lieux > MaxPois=%d : OsmWorld en ignorera une partie" % (sum(pois.values()), MAX_POIS))
    for name in ("siporex", "ficgayo"):
        x, z = m[name + "_x"], m[name + "_z"]
        ok, rx, rz, moved, dist = relocate_landmark(m, x, z)
        stats["landmark_" + name] = {"inside_building": inside_any_building(m["buildings"], x, z), "relocated": moved,
                                     "relocation_m": round(dist, 1), "playable_point": [round(rx, 1), round(rz, 1)]}
        if not ok:
            err("repere %s dans un batiment et aucun point de route degage a moins de %d m (OsmWorld basculerait sur CityGenerator)" % (name, RELOCATE_MAX))
        elif moved:
            warnings.append("repere %s situe dans un batiment OSM : OsmWorld le deplace de %.0f m vers la route la plus proche" % (name, dist))
    est = sum(1 for b in m["buildings"] if b["height_estimated"])
    stats["heights_estimated"] = est
    if nb and est == nb:
        warnings.append("toutes les hauteurs sont estimees (aucune hauteur OSM mesuree)")
    return errors, warnings, stats


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--min-buildings", type=int, default=100)
    ap.add_argument("--min-roads", type=int, default=20)
    ap.add_argument("--min-spawn", type=int, default=8)
    ap.add_argument("--min-pois", type=int, default=10)
    a = ap.parse_args(argv)
    try:
        import os
        size = os.path.getsize(a.file)
        if size > MAX_BYTES:
            print("ERREUR : fichier trop gros (%d octets)" % size); return 1
        m = load_strict(a.file)
    except (OSError, ValueError) as exc:
        print("ERREUR : lecture/JSON impossible : %s" % exc); return 1
    errors, warnings, stats = validate_unity_map(m, a.min_buildings, a.min_roads, a.min_spawn, a.min_pois)
    print("Statistiques :", json.dumps(stats, ensure_ascii=False))
    for w in warnings:
        print("AVERTISSEMENT :", w)
    for e in errors:
        print("ERREUR :", e)
    print("VALIDE" if not errors else "INVALIDE (%d erreur(s))" % len(errors))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
