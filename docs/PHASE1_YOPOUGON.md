# Phase 1 : carte OpenStreetMap de Yopougon (Siporex-Ficgayo)

Zone : S 5.34000, O -4.08300, N 5.36000, E -4.06000. Données © OpenStreetMap contributors (licence ODbL).
Rien de cette phase n'a été compilé ni exécuté dans Unity ni sur Android ; seuls les scripts Python ont été exécutés.

## Chaîne de données
1. `tools/fetch_osm_yopougon.py` : Overpass -> `data/yopougon_siporex_ficgayo_overpass_raw.json` (format `out geom`).
   N'écrit rien si la réponse est invalide ou incomplète.
2. `tools/build_yopougon_map.py` : brut -> `data/yopougon_siporex_ficgayo.json` (intermédiaire, ignoré par git).
3. `tools/osm_to_unity.py` : intermédiaire -> `UnityProject/Assets/Nightfall/Resources/Data/yopougon_unity.json`
   (écrit uniquement si `tools/validate_yopougon_unity.py` l'accepte).

## Utilisation (Termux, racine du dépôt, branche `feat/unity-migration`)
    bash tools/run_yopougon_pipeline.sh            # convertit le brut présent, valide, teste
    bash tools/run_yopougon_pipeline.sh --fetch    # télécharge d'abord depuis Overpass (réseau requis)
    python3 -m unittest discover -s tools/tests    # tests seuls
    python3 tools/check_landmarks.py               # mesures sur les repères (brut + JSON final)
    python3 tools/analyze_mesh_cost.py             # estimation statique des coûts

## Lieux (POI)
`osm_to_unity.py` écrit pour chaque lieu : `osm_id`, `osm_type` (node|way ; l'id n'est unique que par type),
`key`/`kind` (tag OSM d'origine), `category` (school, pharmacy, shop, fuel, restaurant, transport, other), `name`, `x`, `z`.
Points de way : centroïde s'il est dans le polygone, sinon point intérieur par balayage ; milieu de longueur pour une ligne.
Les bâtiments porteurs d'un tag amenity/shop/public_transport sont aussi des lieux.
`shop=fuel` désigne dans cet export des dépôts de gaz : catégorie `shop`, pas `fuel` (stations = `amenity=fuel`).
`OsmWorld` conserve les lieux catégorisés de la zone jouable dans `Pois` (+ `TryGetNearestPoi`, `GetPoisNear`) et les
dessine avec un seul maillage par catégorie (6 objets maximum, sans collider). `OsmWorld.ShowPoiMarkers = false`
masque les marqueurs sans perdre les données. Les marqueurs sont un habillage provisoire.

## Comportement dans Unity
`MissionController` (mission 1 uniquement) appelle `OsmWorld.Create`. Si le JSON est absent, illisible, invalide
(hauteurs, niveaux, largeurs, tableaux, valeurs non finies), trop pauvre, ou si un maillage serait incohérent,
`Create` renvoie `null`, journalise `OsmWorld.LastError` et la mission utilise `CityGenerator` + `SectorStreamer`
comme avant. Les maillages créés sont détruits avec le monde. L'attribution est affichée en bas à droite.

## Repères Siporex / Ficgayo : ce qui est vérifié
- Provenance vérifiée : `osm_to_unity.py` reprend exactement la section « Références géographiques » de
  `docs/YOPOUGON_SIPOREX_FICGAYO.md` (Siporex 5.35417, -4.07457 ; Ficgayo 5.34859, -4.07196 ; emprise S 5.34000,
  O -4.08300, N 5.36000, E -4.06000). `test_landmarks.py` compare le code à ce document quand il est présent.
- Ce document ne cite aucune source de terrain : ce sont des **repères de conception**, pas des coordonnées OSM
  officielles. L'exactitude sur le terrain n'est pas établie.
- Mesures reproductibles (`tools/check_landmarks.py`, export OSM du 2026-11-14T13:36Z) :
  Siporex : 36 éléments OSM au nom contenant « siporex », le plus proche à 75,5 m, médiane 234 m, maximum 1 572 m.
  Ficgayo : 2 éléments seulement ; « Garage Auto Ficgayo » à **108,3 m** du repère, « Majestic Ficgayo » à 308 m.
- « La gare de Siporex » (scénario du document) : l'export contient « Siporex - Gare SBTA » (quai, 174 m),
  « Gare SBTA » (station, 180 m) et deux « Gare Siporex » (quais, 287 et 293 m). Le repère ne coïncide avec aucun :
  c'est un choix à trancher (garder le repère, ou viser un nœud OSM de gare comme objectif).
- **Les deux repères tombent dans l'empreinte d'un bâtiment OSM** (Siporex : 844775507 ; Ficgayo : 543609671),
  à 46 m et 42 m de la route la plus proche. `OsmWorld` déplace donc `Siporex`, `Ficgayo` et `PlayerStart` sur le point
  de route dégagé le plus proche (≤ 150 m), sinon bascule sur CityGenerator. Les repères bruts restent dans
  `SiporexLandmark`/`FicgayoLandmark`. La zone jouable reste définie par les repères bruts.
- Pipeline du document, point « conserver les identifiants et tags originaux » : l'intermédiaire
  (`data/yopougon_siporex_ficgayo.json`) garde tous les tags ; le JSON Unity garde `osm_id`, `osm_type`, `key`, `kind`,
  `name` (pas les autres tags).

## Coûts (estimation statique, aucune mesure Android)
Voir `python3 tools/analyze_mesh_cost.py`. Sur cet export : zone 689 x 1 021 m ; 693 bâtiments utilisés sur 3 885
(16 265 sommets, 8 373 triangles) répartis en 198 chunks (donc 198 MeshCollider et 198 rendus, car les chunks sont
séparés par couleur de palette) ; 564 segments de route ; 473 marqueurs ; grille de navigation à 3 m : 78 430 cellules
(l'implémentation de NavGrid n'a pas été fournie, son coût réel est inconnu). Seules 15 % des entrées du JSON sont
utilisées alors que tout est parsé. Pistes non appliquées : filtrer le JSON à la zone, fusionner les chunks par
couleur (vertex colors), mesurer sur appareil.

## Limites connues
- Hauteurs : toutes estimées (aucun tag `height`) ; relations multipolygones absentes de l'export.
- Colliders mesh, NavGrid, performances et rendu des marqueurs sur appareil : non vérifiés (le document prévoit des mesures ARM32 et ARM64 séparées : aucune n'a été faite).

## Reproduire la conversion
Archive de preuve `NIGHTFALL_PHASE1_RAW_EVIDENCE.zip` : extraire à la racine du dépôt (crée `data/…_raw.json`),
vérifier `sha256sum -c RAW_SHA256.txt`, puis `bash tools/run_yopougon_pipeline.sh`.
