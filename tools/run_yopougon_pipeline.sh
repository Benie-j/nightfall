#!/usr/bin/env bash
# Extraction OSM (optionnelle) -> conversion -> validations pour la carte Yopougon (Siporex-Ficgayo).
# Usage (depuis n'importe ou) :  bash tools/run_yopougon_pipeline.sh [--fetch] [--skip-tests]
#   --fetch       telecharge d'abord les donnees depuis Overpass (reseau requis ; remplace le brut, ancien en .bak)
#   --skip-tests  n'execute pas les tests Python
# Le JSON Unity final n'est remplace QUE si la validation reussit. Aucune donnee n'est jamais fabriquee.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
RAW="data/yopougon_siporex_ficgayo_overpass_raw.json"
INTER="data/yopougon_siporex_ficgayo.json"
FINAL="UnityProject/Assets/Nightfall/Resources/Data/yopougon_unity.json"
ATTR_FILE="data/YOPOUGON_OSM_ATTRIBUTION.txt"
ATTR_TEXT="© OpenStreetMap contributors"
DO_FETCH=0; DO_TESTS=1
for a in "$@"; do
  case "$a" in
    --fetch) DO_FETCH=1 ;;
    --skip-tests) DO_TESTS=0 ;;
    -h|--help) sed -n '2,6p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "Option inconnue : $a" >&2; exit 2 ;;
  esac
done
fail() { echo "ERREUR : $*" >&2; exit 1; }
step() { echo; echo "=== $* ==="; }

PY="$(command -v python3 || command -v python || true)"
[ -n "$PY" ] || fail "python introuvable (Termux : pkg install python)"
[ -d UnityProject/Assets/Nightfall ] || fail "UnityProject/Assets/Nightfall introuvable dans $ROOT : mauvais depot ?"
[ -d tools ] || fail "dossier tools/ introuvable"
if [ -d .git ] && command -v git >/dev/null 2>&1; then
  BR="$(git symbolic-ref --short HEAD 2>/dev/null || echo DETACHED)"
  case "$BR" in main|master) fail "branche '$BR' : lancer ce script sur feat/unity-migration" ;; esac
fi

if [ "$DO_FETCH" = 1 ]; then
  step "1/5 Telechargement Overpass"
  FORCE=""; [ -f "$RAW" ] && FORCE="--force"
  "$PY" tools/fetch_osm_yopougon.py --out "$RAW" $FORCE || fail "telechargement echoue (aucun fichier modifie)"
else
  step "1/5 Telechargement ignore (utiliser --fetch pour le lancer)"
fi
[ -s "$RAW" ] || fail "$RAW absent ou vide : lancer avec --fetch, ou copier l'export Overpass a cet emplacement"

step "2/5 Brut -> intermediaire"
"$PY" tools/build_yopougon_map.py --raw "$RAW" --out "$INTER"

step "3/5 Intermediaire -> JSON Unity (valide avant ecriture)"
if [ -f "$FINAL" ]; then
  mkdir -p data/_previous
  cp -p "$FINAL" "data/_previous/yopougon_unity.$(date +%Y%m%d-%H%M%S).json"
fi
"$PY" tools/osm_to_unity.py "$INTER" "$FINAL"

step "4/5 Validation independante du fichier final"
"$PY" tools/validate_yopougon_unity.py "$FINAL"
grep -q "$ATTR_TEXT" "$FINAL" || fail "attribution '$ATTR_TEXT' absente de $FINAL"
[ -s "$ATTR_FILE" ] || fail "$ATTR_FILE manquant (attribution ODbL a conserver)"
grep -q "$ATTR_TEXT" "$ATTR_FILE" || fail "$ATTR_FILE ne contient pas '$ATTR_TEXT'"
echo "Attribution OK : $ATTR_TEXT"

if [ "$DO_TESTS" = 1 ]; then
  step "5/5 Tests Python"
  "$PY" -m unittest discover -s tools/tests
else
  step "5/5 Tests ignores (--skip-tests)"
fi
echo; echo "TERMINE : $FINAL ($(wc -c < "$FINAL") octets). Aucune compilation Unity n'a ete faite."
