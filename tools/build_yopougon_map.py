#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Etape 1 de conversion : export Overpass BRUT (JSON) -> JSON intermediaire "schema_version 1".

Ce script ne fait AUCUN acces reseau (le telechargement est fait par tools/fetch_osm_yopougon.py).
Il lit un export Overpass produit avec `out geom;` (ways avec "geometry" integree) et accepte aussi
l'ancien format `out body; >; out skel qt;` (ways avec "nodes" + elements "node" separes).

Repere de sortie (convention Godot conservee pour compatibilite avec tools/osm_to_unity.py) :
  x = est (m), z = -nord (m), origine = centre de la bounding box.

Usage :
  python3 tools/build_yopougon_map.py [--raw RAW.json] [--out data/yopougon_siporex_ficgayo.json]
Les chemins par defaut sont relatifs a la racine du depot (pas au dossier courant).
Les hauteurs absentes d'OSM ne sont JAMAIS inventees ici : height_m = None et height_is_estimated = True.
"""
import argparse
import json
import math
import os
import re
import sys
from pathlib import Path

SOUTH, WEST, NORTH, EAST = 5.34000, -4.08300, 5.36000, -4.06000
LAT0 = (SOUTH + NORTH) / 2.0
LON0 = (WEST + EAST) / 2.0
METERS_PER_DEGREE = 111320.0
ATTRIBUTION = "\u00a9 OpenStreetMap contributors"
POI_KEYS = ("amenity", "shop", "public_transport")

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW = ROOT / "data" / "yopougon_siporex_ficgayo_overpass_raw.json"
DEFAULT_OUT = ROOT / "data" / "yopougon_siporex_ficgayo.json"


class RawDataError(Exception):
    """Export Overpass inutilisable (invalide, incomplet ou insuffisant)."""


def local_xy(lat, lon):
    x = (lon - LON0) * METERS_PER_DEGREE * math.cos(math.radians(LAT0))
    z = -(lat - LAT0) * METERS_PER_DEGREE
    return [round(x, 2), round(z, 2)]


_NUM = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:m|meters?|metres?)?\s*$", re.I)


def parse_metres(value):
    """'12', '12.5 m', '12,5m' -> float ; sinon None (jamais NaN/inf/negatif/nul)."""
    if value is None:
        return None
    m = _NUM.match(str(value))
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    return v if math.isfinite(v) and v > 0 else None


def parse_levels(value):
    if value is None:
        return None
    m = re.match(r"^\s*(\d+)(?:\.0+)?\s*$", str(value))
    if not m:
        return None
    n = int(m.group(1))
    return n if 1 <= n <= 60 else None


def validate_raw(osm, min_buildings=1, min_roads=1):
    """Leve RawDataError si l'export n'est pas exploitable. Retourne des compteurs."""
    if not isinstance(osm, dict):
        raise RawDataError("racine JSON inattendue (objet attendu)")
    remark = str(osm.get("remark", ""))
    if remark and re.search(r"error|timed out|out of memory", remark, re.I):
        raise RawDataError("Overpass signale une erreur : " + remark[:200])
    elements = osm.get("elements")
    if not isinstance(elements, list) or not elements:
        raise RawDataError("liste 'elements' absente ou vide")
    buildings = roads = 0
    for e in elements:
        if not isinstance(e, dict):
            raise RawDataError("element non-objet dans 'elements'")
        if e.get("type") == "way":
            tags = e.get("tags") or {}
            if "building" in tags:
                buildings += 1
            elif "highway" in tags:
                roads += 1
    if buildings < min_buildings or roads < min_roads:
        raise RawDataError("donnees insuffisantes : %d batiments (min %d), %d routes (min %d)"
                           % (buildings, min_buildings, roads, min_roads))
    return {"elements": len(elements), "building_ways": buildings, "highway_ways": roads}


def _way_points(way, nodes):
    """Liste de (lat, lon) ou None pour un point inconnu. Prefere 'geometry', sinon 'nodes'."""
    geom = way.get("geometry")
    if isinstance(geom, list) and geom:
        out = []
        for g in geom:
            if isinstance(g, dict) and isinstance(g.get("lat"), (int, float)) and isinstance(g.get("lon"), (int, float)):
                out.append((float(g["lat"]), float(g["lon"])))
            else:
                out.append(None)
        return out
    return [nodes.get(ref) for ref in way.get("nodes", []) or []]


def convert_raw(osm, min_buildings=1, min_roads=1):
    raw_counts = validate_raw(osm, min_buildings, min_roads)
    elements = osm["elements"]
    nodes = {}
    for e in elements:
        if e.get("type") == "node" and isinstance(e.get("lat"), (int, float)) and isinstance(e.get("lon"), (int, float)):
            nodes[e["id"]] = (float(e["lat"]), float(e["lon"]))

    skipped = {"duplicate": 0, "building_open_or_incomplete": 0, "building_too_few_points": 0,
               "way_too_few_points": 0, "relation_or_other": 0}
    buildings, roads, places = [], [], []
    seen = set()
    for e in elements:
        kind, eid = e.get("type"), e.get("id")
        tags = e.get("tags") or {}
        if kind not in ("node", "way"):
            skipped["relation_or_other"] += 1
            continue
        if (kind, eid) in seen:
            skipped["duplicate"] += 1
            continue
        seen.add((kind, eid))

        if kind == "node":
            if tags and nodes.get(eid):
                places.append({"osm_id": eid, "type": "node", "tags": tags, "position": local_xy(*nodes[eid])})
            continue

        pts = _way_points(e, nodes)
        if "building" in tags:
            if any(p is None for p in pts):
                skipped["building_open_or_incomplete"] += 1
                continue
            coords = [local_xy(*p) for p in pts]
            if len(coords) < 4:
                skipped["building_too_few_points"] += 1
                continue
            if coords[0] != coords[-1]:
                skipped["building_open_or_incomplete"] += 1
                continue
            levels = parse_levels(tags.get("building:levels"))
            height = parse_metres(tags.get("height"))
            buildings.append({"osm_id": eid, "tags": tags, "levels": levels, "height_m": height,
                              "height_is_estimated": height is None, "footprint": coords})
            if any(k in tags for k in POI_KEYS):   # ex. centre commercial, cinema, restaurant cartographies en polygone
                places.append({"osm_id": eid, "type": "way", "tags": tags, "path": coords})
            continue

        coords = [local_xy(*p) for p in pts if p is not None]
        if len(coords) < 2:
            skipped["way_too_few_points"] += 1
            continue
        if "highway" in tags:
            roads.append({"osm_id": eid, "tags": tags, "path": coords})
        elif tags:
            places.append({"osm_id": eid, "type": "way", "tags": tags, "path": coords})

    osm3s = osm.get("osm3s") if isinstance(osm.get("osm3s"), dict) else {}
    return {
        "schema_version": 1,
        "source": "OpenStreetMap",
        "attribution": ATTRIBUTION,
        "license": "ODbL",
        "osm_timestamp": osm3s.get("timestamp_osm_base", ""),
        "origin": {"lat": LAT0, "lon": LON0},
        "bounds": {"south": SOUTH, "west": WEST, "north": NORTH, "east": EAST},
        "counts": {"buildings": len(buildings), "roads": len(roads), "places": len(places)},
        "skipped": skipped,
        "raw_counts": raw_counts,
        "buildings": buildings, "roads": roads, "places": places,
    }


def atomic_write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", default=str(DEFAULT_RAW))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--min-buildings", type=int, default=100)
    ap.add_argument("--min-roads", type=int, default=20)
    args = ap.parse_args(argv)

    raw, out = Path(args.raw), Path(args.out)
    if not raw.is_file():
        print("ERREUR : fichier brut introuvable : %s\n  -> lancer d'abord tools/fetch_osm_yopougon.py" % raw, file=sys.stderr)
        return 1
    if out.suffix != ".json" or out.resolve() == raw.resolve():
        print("ERREUR : chemin de sortie invalide : %s" % out, file=sys.stderr)
        return 2
    try:
        with open(raw, encoding="utf-8") as f:
            osm = json.load(f)
        result = convert_raw(osm, args.min_buildings, args.min_roads)
    except (ValueError, RawDataError) as exc:
        print("ERREUR : %s" % exc, file=sys.stderr)
        return 1
    atomic_write_json(out, result)
    c = result["counts"]
    print("Intermediaire ecrit : %s" % out)
    print("Batiments=%d Routes=%d Lieux=%d | ignores=%s" % (c["buildings"], c["roads"], c["places"], result["skipped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
