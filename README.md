# RADAR GO — routes hors ligne

Ce dépôt public ne contient **que des données routières** pour l'itinéraire sans Internet de l'application RADAR GO (Tunisie, Algérie, Libye). Il ne contient ni le code de l'application ni aucune clé.

Les fichiers `valhalla-TN.tar.gz`, `valhalla-DZ.tar.gz` et `valhalla-LY.tar.gz` sont publiés dans les [Releases](../../releases/latest). L'application les télécharge depuis l'écran Paramètres → « Itinéraire sans Internet ».

## Fabrication
La tâche GitHub Actions `.github/workflows/routing-tiles.yml` :
1. télécharge les extraits OpenStreetMap de [Geofabrik](https://download.geofabrik.de/africa.html) ;
2. construit les tuiles avec [Valhalla](https://github.com/valhalla/valhalla) 3.9.2, la version de la bibliothèque [valhalla-mobile](https://github.com/rallista/valhalla-mobile) 0.6.6 utilisée par l'application ;
3. vérifie un trajet dans chaque pays (Tunis → Sousse, Alger → Blida, Tripoli → Misrata) ;
4. publie les fichiers. Elle tourne aussi tous les trois mois.

## Licence
Données © contributeurs OpenStreetMap, disponibles sous licence **Open Database License (ODbL)** : https://www.openstreetmap.org/copyright
Les tuiles sont une base de données dérivée d'OpenStreetMap et sont distribuées sous la même licence ODbL.
