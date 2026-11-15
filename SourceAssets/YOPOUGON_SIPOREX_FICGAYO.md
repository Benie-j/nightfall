# NIGHTFALL — Les ombres de Yopougon

## Décisions
- Première zone : Siporex–Ficgayo, Yopougon.
- Reproduction géographique maximale.
- Bâtiments reconstruits individuellement.
- Personnage principal : avatar du développeur.
- Moteur officiel : Unity 6.
- Plateformes : Android ARM32 et ARM64.
- Branche de travail : feat/unity-migration.
- Ne pas modifier main.
- Ne pas réintroduire Godot ou Capacitor dans le pipeline officiel.

## Histoire

En 2031, une série d'incidents inexpliqués
perturbe les communications et les transports
dans plusieurs secteurs d'Abidjan.

Le protagoniste, ancien militaire ivoirien,
est rappelé pour retrouver un informateur
à Siporex.

Cet informateur détient des preuves concernant
une organisation clandestine appelée NIGHTFALL.

Une explosion fictive interrompt la circulation.
L'équipe du protagoniste est dispersée.

Le joueur doit rejoindre la gare de Siporex,
retrouver son contact, traverser l'axe vers
Ficgayo, récupérer une preuve numérique et
escorter des civils vers une zone sûre.

La mission révèle que l'organisation prépare
une opération visant plusieurs infrastructures
stratégiques d'Abidjan.

Le récit est entièrement fictif.
Les habitants et quartiers réels ne sont pas
présentés comme des groupes hostiles.

## Références géographiques

Siporex : 5.35417, -4.07457
Ficgayo : 5.34859, -4.07196

Emprise initiale :
- sud : 5.34000
- ouest : -4.08300
- nord : 5.36000
- est : -4.06000

Cette emprise sera ajustée après inspection
des données téléchargées.

## Pipeline géographique Unity 6

1. Télécharger et archiver les données routes et bâtiments OSM.
2. Conserver les identifiants et tags OSM originaux.
3. Convertir WGS84 en coordonnées locales métriques avec une origine documentée.
4. Construire une empreinte Unity distincte pour chaque bâtiment.
5. Construire les routes, intersections et trottoirs à partir des données disponibles.
6. Ajouter les façades à partir de références visuelles vérifiables.
7. Ajouter collisions, LOD, occlusion et optimisation mobile.
8. Importer les données hors ligne dans Unity 6 et vérifier les parcours dans une scène jouable.

Les hauteurs absentes des données OSM ne seront
pas présentées comme des mesures exactes.
Les éléments déduits ou reconstruits doivent
être distingués des données géographiques sources.

## Optimisation mobile

- Données intégrées hors ligne.
- Aucune requête réseau en jeu pour charger la carte.
- Découpage spatial en secteurs/chunks.
- Meshes et matériaux optimisés pour Android.
- LOD et collisions simplifiées selon la distance.
- Limiter les objets actifs et les draw calls.
- Mesures séparées sur appareils ARM32 et ARM64.
- Ne pas déclarer la compatibilité ou les performances validées sans tests réels sur appareils.

## Avatar

Le dépôt contient une image de référence nommée
perso.jpg. Dans l'ancienne implémentation Godot,
elle était référencée par human.gd comme portrait
ou texture de secours.

Cette référence doit être réévaluée dans le projet
Unity 6 : ne pas supposer que human.gd ou les
anciens scripts Godot font partie du pipeline actif.

Il reste à intégrer la référence au véritable
modèle 3D du héros et à vérifier ses animations.
Une seule photo ne suffit pas à reconstruire
fidèlement un visage en trois dimensions.

## Migration et vérifications

- Unity 6 est le moteur officiel du projet.
- Les anciens fichiers Godot peuvent être conservés comme archives, mais ne doivent pas être utilisés comme preuve que le jeu Unity fonctionne.
- Vérifier les scènes, scripts C#, packages, paramètres Android et workflows réellement présents avant toute affirmation.
- Compiler avec un environnement Unity 6 réel ou un runner disposant explicitement de Unity et de la licence/configuration requise.
- Les tests statiques seuls ne prouvent ni la compilation Unity, ni le fonctionnement en jeu, ni les performances Android.

## Attribution

OpenStreetMap contributors :
https://www.openstreetmap.org/copyright

Données sous licence ODbL.
Les autres modèles, photos et textures doivent
avoir une licence vérifiée.

