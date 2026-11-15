# NIGHTFALL — Brief d'audit Claude

## Contexte et décision de référence
- Projet : NIGHTFALL — Les ombres de Yopougon.
- Moteur officiel décidé par le développeur : Unity 6.
- Plateformes visées : Android ARM32 et ARM64.
- Zone prioritaire : Siporex–Ficgayo, Yopougon.
- Branche à auditer : feat/unity-migration.
- Ne jamais modifier ni fusionner dans main pendant cet audit.
- Godot 4.3 est une ancienne piste. Les fichiers Godot éventuellement présents sont des archives/héritage, pas le moteur cible.

## Document géographique à utiliser
Lire intégralement :
- docs/YOPOUGON_SIPOREX_FICGAYO.md
- SourceAssets/YOPOUGON_SIPOREX_FICGAYO.md

Les deux copies doivent rester identiques. Si elles divergent, signaler le problème et ne pas choisir arbitrairement une version.

## Travail demandé
Effectuer un audit indépendant de l'état réel de la branche feat/unity-migration, à partir des fichiers présents sur GitHub.

1. Vérifier l'arborescence réelle du projet Unity 6 : projet, scènes, scripts C#, packages, assets, paramètres Android et workflows.
2. Identifier tout reliquat Godot/Capacitor et classer chaque élément : archive conservable, dépendance active, conflit ou fichier obsolète.
3. Vérifier le pipeline OSM : provenance, conservation des IDs/tags, conversion WGS84 vers coordonnées métriques, géométries, bâtiments individuels, routes, intersections, unités, origine et limites de l'emprise.
4. Vérifier l'import des données hors ligne dans Unity 6, la génération des meshes, collisions, LOD, découpage en chunks et risques de mémoire/draw calls.
5. Contrôler les licences et l'attribution OSM/ODbL ainsi que les licences des autres assets.
6. Examiner la compatibilité Android ARM32 et ARM64. Distinguer les contrôles statiques des tests réellement exécutés.
7. Exécuter les tests réellement possibles. Ne jamais prétendre qu'Unity compile ou qu'un APK fonctionne si Unity 6 n'a pas effectivement été lancé.
8. Produire une liste priorisée des défauts, avec chemins précis, preuves, gravité et correctifs minimaux.
9. Proposer les changements sous forme de patchs/scripts Termux reproductibles. Ne pas modifier main, ne pas supprimer les archives et ne pas réécrire les données sources sans justification.

## Format de livraison attendu
- Résumé exécutif.
- État vérifié de la branche et commit audité.
- Tableau : fichier / constat / preuve / gravité / correction.
- Résultats des tests avec commandes et sorties.
- Limites non vérifiées (notamment Unity Editor et tests sur appareils).
- Correctifs proposés, sans déclarer un résultat non testé comme validé.

Important : ne pas inventer de fichiers, de scènes, de builds, de tests ni de résultats. Le document géographique est une source de décisions du développeur ; ne pas remplacer ses coordonnées, son histoire ou ses priorités par des suppositions.

