#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Telecharge les donnees OpenStreetMap de la zone Siporex-Ficgayo (Yopougon) via l'API Overpass.

Bibliotheque standard uniquement (fonctionne dans Termux : pkg install python).
Le fichier brut n'est ECRIT QUE si la reponse est un JSON Overpass valide, sans erreur et avec
suffisamment de batiments/routes. En cas d'echec, aucun fichier n'est cree ni modifie.
Aucune donnee n'est jamais fabriquee.

Usage :
  python3 tools/fetch_osm_yopougon.py [--out data/yopougon_siporex_ficgayo_overpass_raw.json] [--force]
Donnees : (c) OpenStreetMap contributors, licence ODbL.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_yopougon_map as bym  # noqa: E402

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
USER_AGENT = "NightfallGame/1.0 (OSM data extraction for a game prototype)"


def build_query(south=bym.SOUTH, west=bym.WEST, north=bym.NORTH, east=bym.EAST, timeout=180):
    bbox = "(%s,%s,%s,%s)" % (south, west, north, east)
    return (
        "[out:json][timeout:%d];\n(\n"
        '  way["building"]%s;\n  way["highway"]%s;\n  way["amenity"]%s;\n  way["shop"]%s;\n'
        '  node["amenity"]%s;\n  node["shop"]%s;\n  node["public_transport"]%s;\n);\nout geom;\n'
    ) % ((timeout,) + (bbox,) * 7)


def fetch_once(endpoint, query, timeout, opener=None):
    opener = opener or urllib.request.urlopen   # resolu a l'appel (remplacable dans les tests)
    body = urllib.parse.urlencode({"data": query}).encode("utf-8")
    req = urllib.request.Request(endpoint, data=body, headers={
        "User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"})
    with opener(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8"))


def fetch(endpoints, retries, timeout, min_buildings, min_roads, opener=None, sleep=time.sleep):
    """Retourne (osm_dict, endpoint). Leve RuntimeError si aucune reponse valide."""
    query = build_query()
    errors = []
    for endpoint in endpoints:
        for attempt in range(1, retries + 1):
            try:
                data = fetch_once(endpoint, query, timeout, opener)
                bym.validate_raw(data, min_buildings, min_roads)
                return data, endpoint
            except (urllib.error.URLError, OSError, ValueError, bym.RawDataError) as exc:
                errors.append("%s essai %d : %s" % (endpoint, attempt, exc))
                print("  echec :", errors[-1], file=sys.stderr)
                if attempt < retries:
                    sleep(4 * attempt)
    raise RuntimeError("Aucune reponse Overpass valide.\n  " + "\n  ".join(errors[-6:]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(bym.DEFAULT_RAW))
    ap.add_argument("--endpoint", action="append", help="URL Overpass (repetable) ; remplace la liste par defaut")
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--min-buildings", type=int, default=100)
    ap.add_argument("--min-roads", type=int, default=20)
    ap.add_argument("--force", action="store_true", help="remplace un fichier brut existant (ancien conserve en .bak)")
    args = ap.parse_args(argv)

    out = Path(args.out)
    if out.suffix != ".json":
        print("ERREUR : la sortie doit etre un .json : %s" % out, file=sys.stderr)
        return 2
    if out.exists() and not args.force:
        print("ERREUR : %s existe deja. Utiliser --force pour le remplacer (sauvegarde .bak)." % out, file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)

    print("Requete Overpass, bbox S=%s O=%s N=%s E=%s" % (bym.SOUTH, bym.WEST, bym.NORTH, bym.EAST))
    try:
        data, endpoint = fetch(args.endpoint or ENDPOINTS, args.retries, args.timeout, args.min_buildings, args.min_roads)
    except RuntimeError as exc:
        print("ERREUR : %s\nAucun fichier ecrit." % exc, file=sys.stderr)
        return 1

    tmp = out.with_name(out.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    if out.exists():
        os.replace(out, out.with_name(out.name + ".bak"))
    os.replace(tmp, out)
    counts = bym.validate_raw(data)
    print("OK : %s (%d octets) via %s" % (out, out.stat().st_size, endpoint))
    print("Elements=%(elements)d batiments=%(building_ways)d routes=%(highway_ways)d" % counts)
    print("Horodatage OSM :", (data.get("osm3s") or {}).get("timestamp_osm_base", "inconnu"))
    print("Attribution obligatoire : %s" % bym.ATTRIBUTION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
