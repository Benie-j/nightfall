#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Etape 2 : convertit data/yopougon_siporex_ficgayo.json (tools/build_yopougon_map.py, schema_version 1)
en JSON plat lisible par JsonUtility de Unity (OsmWorld.cs) : pas de tableaux imbriques, pas de dictionnaires.

Repere de sortie (Unity) : x = est (m), z = nord (m), y = haut. L'intermediaire est en convention Godot
(nord = -z) : z est donc inverse ici. Les hauteurs absentes d'OSM restent ESTIMEES (height_estimated = true).

Le fichier final n'est ecrit (de facon atomique) que s'il passe tools/validate_yopougon_unity.py.

Usage :
  python3 tools/osm_to_unity.py data/yopougon_siporex_ficgayo.json \\
      UnityProject/Assets/Nightfall/Resources/Data/yopougon_unity.json
"""
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate_yopougon_unity as validator  # noqa: E402

# Reperes de jeu = section "References geographiques" de docs/YOPOUGON_SIPOREX_FICGAYO.md (valeurs identiques,
# controlees par tools/tests/test_landmarks.py). C'est une decision de conception du projet : le document ne cite
# aucune source de terrain. Ce ne sont PAS des coordonnees OSM officielles ; ce que l'export OSM permet de dire sur
# eux est mesure par tools/check_landmarks.py.
SIPOREX = (5.35417, -4.07457)
FICGAYO = (5.34859, -4.07196)

ROAD_WIDTH = {"motorway": 14, "trunk": 14, "primary": 12, "secondary": 10, "tertiary": 8, "residential": 6,
              "unclassified": 6, "service": 4, "living_street": 5, "track": 3, "path": 2, "footway": 2,
              "pedestrian": 4, "steps": 2, "cycleway": 2.5, "motorway_link": 8, "trunk_link": 8,
              "primary_link": 7, "secondary_link": 6, "tertiary_link": 5}
SCHOOL_AMENITIES = {"school", "kindergarten", "college", "university"}
RESTAURANT_AMENITIES = {"restaurant", "fast_food", "cafe", "bar", "pub", "food_court", "ice_cream", "biergarten"}
TRANSPORT_AMENITIES = {"bus_station", "taxi"}
SKIP_HIGHWAYS = {"proposed", "construction", "abandoned", "razed"}
MIN_AREA = 1.0     # m2 : OsmWorld.AddBuilding rejette |aire| < 1
MIN_STEP = 0.05    # m  : points consecutifs plus proches = doublons

_NUM = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:m|meters?|metres?)?\s*$", re.I)


def flat(path):
    out = []
    for x, z in path:
        out.append(round(x, 2)); out.append(round(-z, 2))   # inversion de z (nord = +z)
    return out


def local(lat, lon, lat0, lon0):
    x = (lon - lon0) * 111320.0 * math.cos(math.radians(lat0))
    z = (lat - lat0) * 111320.0
    return round(x, 2), round(z, 2)


def parse_width(raw, highway):
    default = float(ROAD_WIDTH.get(highway, 5))
    m = _NUM.match(str(raw)) if raw is not None else None
    if not m:
        return default
    w = float(m.group(1).replace(",", "."))
    return w if math.isfinite(w) and 1.0 <= w <= 40.0 else default


def _finite_pt(p):
    return (isinstance(p, (list, tuple)) and len(p) == 2
            and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p))


def dedupe(path):
    out = []
    for p in path:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) >= MIN_STEP:
            out.append(p)
    return out


def area(poly):
    return 0.5 * sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                     for i in range(len(poly)))


def _orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def self_intersects(poly):
    """Croisement strict entre aretes non adjacentes (l'ear clipping de OsmWorld.cs echoue sur ces cas)."""
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = poly[j], poly[(j + 1) % n]
            if _orient(a, b, c) * _orient(a, b, d) < 0 and _orient(c, d, a) * _orient(c, d, b) < 0:
                return True
    return False


def classify_place(tags):
    """tags OSM -> (key, kind, category). category in school|pharmacy|shop|fuel|restaurant|transport|other.
    Attention : shop=fuel designe ici des depots de gaz (bouteilles), PAS des stations-service : categorie "shop"."""
    am, sh, pt = tags.get("amenity"), tags.get("shop"), tags.get("public_transport")
    key, kind = ("amenity", am) if am else ("shop", sh) if sh else ("public_transport", pt) if pt else ("", "")
    cat = None
    if am in SCHOOL_AMENITIES: cat = "school"
    elif am == "pharmacy": cat = "pharmacy"
    elif am == "fuel": cat = "fuel"
    elif am in RESTAURANT_AMENITIES: cat = "restaurant"
    elif am in TRANSPORT_AMENITIES: cat = "transport"
    elif am == "marketplace": cat = "shop"
    if cat is None:
        cat = "transport" if pt else "shop" if sh else "other"
    return key, kind, cat


def _in_ring(pt, ring):
    x, z = pt
    inside = False
    for i in range(len(ring)):
        x1, z1 = ring[i]; x2, z2 = ring[(i + 1) % len(ring)]
        if (z1 > z) != (z2 > z) and x < (x2 - x1) * (z - z1) / (z2 - z1) + x1:
            inside = not inside
    return inside


def _centroid(ring):
    a = cx = cz = 0.0
    for i in range(len(ring)):
        x1, z1 = ring[i]; x2, z2 = ring[(i + 1) % len(ring)]
        f = x1 * z2 - x2 * z1
        a += f; cx += (x1 + x2) * f; cz += (z1 + z2) * f
    if abs(a) < 1e-9:
        return None
    return (cx / (3.0 * a), cz / (3.0 * a))


def _scanline_point(ring):
    zs = [p[1] for p in ring]
    lo, hi = min(zs), max(zs)
    best, best_w = None, 0.0
    for t in (0.5, 0.4, 0.6, 0.3, 0.7, 0.25, 0.75, 0.15, 0.85):
        z = lo + (hi - lo) * t + 1e-7
        xs = sorted((x2 - x1) * (z - z1) / (z2 - z1) + x1
                    for (x1, z1), (x2, z2) in zip(ring, ring[1:] + ring[:1]) if (z1 > z) != (z2 > z))
        for i in range(0, len(xs) - 1, 2):
            if xs[i + 1] - xs[i] > best_w:
                best_w, best = xs[i + 1] - xs[i], ((xs[i] + xs[i + 1]) / 2.0, z)
    return best


def representative_point(path):
    """Point representatif d'un way : ((x, z), methode) ou None. Jamais "le premier point".
    - ligne ouverte : milieu de la longueur ("midline")
    - polygone : centroide s'il est a l'interieur ("centroid"), sinon point interieur par balayage ("interior")"""
    pts = [tuple(p) for p in path if _finite_pt(p)]
    if not pts:
        return None
    if len(pts) == 1:
        return pts[0], "point"
    closed = len(pts) >= 4 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < MIN_STEP
    if closed:
        ring = dedupe(pts[:-1])
        if len(ring) >= 3 and abs(area(ring)) >= 1e-6:
            c = _centroid(ring)
            if c is not None and _in_ring(c, ring):
                return c, "centroid"
            p = _scanline_point(ring)
            if p is not None and _in_ring(p, ring):
                return p, "interior"
            return ring[0], "vertex"
    segs = list(zip(pts, pts[1:]))
    total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs)
    if total <= 0:
        return pts[0], "point"
    half, run = total / 2.0, 0.0
    for a, b in segs:
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        if ln > 0 and run + ln >= half:
            t = (half - run) / ln
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), "midline"
        run += ln
    return pts[-1], "midline"


def convert(src):
    if not isinstance(src, dict) or src.get("schema_version") != 1:
        raise SystemExit("schema_version inattendu : %r" % (src.get("schema_version") if isinstance(src, dict) else src))
    try:
        lat0, lon0 = float(src["origin"]["lat"]), float(src["origin"]["lon"])
    except (KeyError, TypeError, ValueError):
        raise SystemExit("origine (origin.lat / origin.lon) absente ou invalide")
    stats = {"buildings_dropped": 0, "roads_dropped": 0, "places_dropped": 0}
    buildings, roads, places = [], [], []

    for b in src.get("buildings", []):
        fp = [p for p in b.get("footprint", []) if _finite_pt(p)]
        if len(fp) != len(b.get("footprint", [])) or len(fp) < 4:
            stats["buildings_dropped"] += 1; continue
        ring = dedupe([tuple(p) for p in (fp[:-1] if fp[0] == fp[-1] else fp)])
        if len(ring) > 1 and math.hypot(ring[0][0] - ring[-1][0], ring[0][1] - ring[-1][1]) < MIN_STEP:
            ring.pop()
        if len(ring) < 3 or abs(area(ring)) < MIN_AREA or self_intersects(ring):
            stats["buildings_dropped"] += 1; continue
        tags = b.get("tags", {}) or {}
        levels = b.get("levels")
        levels = levels if isinstance(levels, int) and not isinstance(levels, bool) and 0 < levels <= 60 else 0
        h = b.get("height_m")
        h = float(h) if isinstance(h, (int, float)) and not isinstance(h, bool) and math.isfinite(h) and 0 < h <= 300 else 0.0
        buildings.append({
            "osm_id": b["osm_id"],
            "kind": tags.get("building", "yes"),
            "name": tags.get("name", ""),
            "levels": levels,
            "height_m": h,
            "height_estimated": bool(b.get("height_is_estimated", False)) or h == 0.0,
            "pts": flat(ring),
        })

    for r in src.get("roads", []):
        tags = r.get("tags", {}) or {}
        hw = tags.get("highway", "")
        path = dedupe([tuple(p) for p in r.get("path", []) if _finite_pt(p)])
        if hw in SKIP_HIGHWAYS or len(path) < 2:
            stats["roads_dropped"] += 1; continue
        roads.append({"osm_id": r["osm_id"], "highway": hw, "name": tags.get("name", ""),
                      "width": parse_width(tags.get("width"), hw), "pts": flat(path)})

    methods = {}
    for p in src.get("places", []):
        t = p.get("tags", {}) or {}
        if _finite_pt(p.get("position")):
            pos, method, osm_type = tuple(p["position"]), "point", p.get("type", "node")
        else:
            rep = representative_point(p.get("path") or [])
            if rep is None:
                stats["places_dropped"] += 1; continue
            pos, method = rep
            osm_type = p.get("type", "way")
        key, kind, category = classify_place(t)
        methods[method] = methods.get(method, 0) + 1
        places.append({"osm_id": p["osm_id"], "osm_type": osm_type, "key": key, "kind": kind, "category": category,
                       "name": t.get("name", ""), "x": round(pos[0], 2), "z": round(-pos[1], 2)})
    cats = {}
    for pl in places:
        cats[pl["category"]] = cats.get(pl["category"], 0) + 1

    sx, sz = local(*SIPOREX, lat0, lon0)
    fx, fz = local(*FICGAYO, lat0, lon0)
    return {
        "schema_version": 1,
        "source": src.get("source", "OpenStreetMap"),
        "attribution": src.get("attribution") or "\u00a9 OpenStreetMap contributors",
        "license": src.get("license", "ODbL"),
        "osm_timestamp": src.get("osm_timestamp", ""),
        "siporex_x": sx, "siporex_z": sz, "ficgayo_x": fx, "ficgayo_z": fz,
        "buildings": buildings, "roads": roads, "places": places,
        "conversion_dropped": stats,
        "place_points": methods, "place_categories": cats,
    }


def write_atomic(path, data):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    os.replace(tmp, path)


def main():
    if len(sys.argv) != 3:
        print(__doc__); return 2
    src_path, dst_path = sys.argv[1], sys.argv[2]
    if not os.path.isfile(src_path):
        print("ERREUR : intermediaire introuvable : %s (lancer tools/build_yopougon_map.py)" % src_path); return 1
    if not dst_path.endswith(".json") or os.path.abspath(dst_path) == os.path.abspath(src_path):
        print("ERREUR : chemin de sortie invalide : %s" % dst_path); return 2
    try:
        with open(src_path, encoding="utf-8") as f:
            src = json.load(f)
        out = convert(src)
    except (ValueError, KeyError) as exc:
        print("ERREUR : conversion impossible : %s" % exc); return 1
    errors, warnings, stats = validator.validate_unity_map(json.loads(json.dumps(out, allow_nan=False)))
    for w in warnings:
        print("AVERTISSEMENT :", w)
    if errors:
        for e in errors:
            print("ERREUR :", e)
        print("Validation echouee : %s NON ecrit." % dst_path); return 1
    write_atomic(dst_path, out)
    print("batiments=%d routes=%d lieux=%d ecartes=%s -> %s" % (
        len(out["buildings"]), len(out["roads"]), len(out["places"]), out["conversion_dropped"], dst_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
