#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

ROOT="$HOME/nightfall"
DATA="$ROOT/data"
OUT="$DATA/yopougon_siporex_ficgayo_overpass_raw.json"
ARCHIVE="$HOME/NIGHTFALL_PHASE1_WITH_YOPOUGON.zip"
TMP="$DATA/yopougon_download.tmp"
QUERY="$DATA/yopougon_query.overpass"
INFO="$DATA/YOPOUGON_OSM_ATTRIBUTION.txt"

echo "=== NIGHTFALL : téléchargement des données de Yopougon ==="

cd "$ROOT" || exit 1

BRANCH="$(git branch --show-current)"
if [ "$BRANCH" != "feat/unity-migration" ]; then
    echo "ERREUR : branche actuelle = $BRANCH"
    echo "Bascule d'abord sur feat/unity-migration."
    exit 1
fi

command -v curl >/dev/null || {
    echo "curl absent. Installe-le avec : pkg install curl"
    exit 1
}

command -v python3 >/dev/null || {
    echo "Python absent. Installe-le avec : pkg install python"
    exit 1
}

command -v zip >/dev/null || {
    echo "zip absent. Installe-le avec : pkg install zip"
    exit 1
}

mkdir -p "$DATA"

cat > "$QUERY" <<'OVERPASS'
[out:json][timeout:180];
(
  way["building"](5.34000,-4.08300,5.36000,-4.06000);
  way["highway"](5.34000,-4.08300,5.36000,-4.06000);
  node["amenity"](5.34000,-4.08300,5.36000,-4.06000);
  node["shop"](5.34000,-4.08300,5.36000,-4.06000);
  node["tourism"](5.34000,-4.08300,5.36000,-4.06000);
  node["public_transport"](5.34000,-4.08300,5.36000,-4.06000);
);
out geom;
OVERPASS

ENDPOINTS=(
  "https://overpass-api.de/api/interpreter"
  "https://overpass.kumi.systems/api/interpreter"
  "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
)

SUCCESS=0

for URL in "${ENDPOINTS[@]}"; do
    echo
    echo "Tentative : $URL"

    rm -f "$TMP"

    if curl --fail --location --silent --show-error \
        --max-time 240 \
        --retry 1 \
        -A "NIGHTFALL-Map-Builder/1.0" \
        -H "Content-Type: application/x-www-form-urlencoded" \
        --data-urlencode "data@$QUERY" \
        "$URL" -o "$TMP"; then

        if python3 - "$TMP" <<'PY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d.get("elements"), list):
        raise ValueError("Champ elements absent")
    if not d["elements"]:
        raise ValueError("Réponse vide")
except Exception as e:
    print("JSON invalide :", e)
    sys.exit(1)
print("JSON reçu et syntaxiquement valide.")
PY
        then
            SUCCESS=1
            break
        fi
    fi

    echo "Serveur indisponible ou réponse invalide."
done

if [ "$SUCCESS" -ne 1 ]; then
    echo "ÉCHEC : aucun serveur Overpass n'a fourni de données valides."
    rm -f "$TMP"
    exit 1
fi

mv "$TMP" "$OUT"

echo
echo "=== VALIDATION DES DONNÉES ==="

python3 - "$OUT" <<'PY'
import json, sys, math, os

path = sys.argv[1]

with open(path, encoding="utf-8") as f:
    data = json.load(f)

elements = data["elements"]

buildings = [
    e for e in elements
    if e.get("type") == "way" and "building" in e.get("tags", {})
]

roads = [
    e for e in elements
    if e.get("type") == "way" and "highway" in e.get("tags", {})
]

pois = [
    e for e in elements
    if e.get("type") == "node"
    and any(k in e.get("tags", {}) for k in
            ("amenity", "shop", "tourism", "public_transport"))
]

vertices = 0
invalid = 0

for e in elements:
    geom = e.get("geometry", [])
    if isinstance(geom, list):
        for p in geom:
            vertices += 1
            lat, lon = p.get("lat"), p.get("lon")
            if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
                invalid += 1
            elif not math.isfinite(lat) or not math.isfinite(lon):
                invalid += 1

print("Éléments OSM :", len(elements))
print("Bâtiments :", len(buildings))
print("Routes :", len(roads))
print("Points d'intérêt :", len(pois))
print("Sommets géographiques :", vertices)
print("Coordonnées invalides :", invalid)
print("Taille :", round(os.path.getsize(path)/1024, 2), "Ko")

if not buildings:
    sys.exit("ERREUR : aucun bâtiment trouvé.")
if not roads:
    sys.exit("ERREUR : aucune route trouvée.")
if invalid:
    sys.exit("ERREUR : coordonnées invalides.")

print("VALIDATION RÉUSSIE.")
PY

cat > "$INFO" <<'TXT'
NIGHTFALL - DONNEES GEOGRAPHIQUES YOPOUGON
Zone : Siporex - Ficgayo, Yopougon, Abidjan
Source : OpenStreetMap
Licence : Open Database License (ODbL)
Attribution obligatoire : © OpenStreetMap contributors
Bounding box : 5.34000,-4.08300,5.36000,-4.06000

Fichier brut : yopougon_siporex_ficgayo_overpass_raw.json

Ces données sont des données géographiques OSM.
Elles ne constituent pas des modèles 3D détaillés.
La conversion au format Unity doit être effectuée séparément.
TXT

echo
echo "=== PRÉPARATION DE L'ARCHIVE POUR CLAUDE ==="

rm -f "$ARCHIVE"

FILES=(
  "tools"
  "UnityProject/Assets/Nightfall/Scripts/World"
  "UnityProject/Assets/Nightfall/Scripts/Missions"
  "UnityProject/Packages/manifest.json"
  ".github/workflows/unity-ci.yml"
  ".gitignore"
  "data/yopougon_siporex_ficgayo_overpass_raw.json"
  "data/YOPOUGON_OSM_ATTRIBUTION.txt"
)

EXISTING=()
for f in "${FILES[@]}"; do
    [ -e "$f" ] && EXISTING+=("$f")
done

zip -r "$ARCHIVE" "${EXISTING[@]}" \
    -x "*/__pycache__/*" "*.pyc" >/dev/null

echo
echo "TERMINÉ."
echo "Données : $OUT"
echo "Archive : $ARCHIVE"
ls -lh "$OUT" "$ARCHIVE"
