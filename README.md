# StockElec

Gestion de stock pour un atelier d'électronique : composants, rangements Gridfinity éclairés, projets KiCad,
assemblage guidé, commandes, étiquettes et veille des prix. Application web locale en **Flask + SQLite**,
pensée pour tourner sur le PC de l'atelier et s'ouvrir depuis n'importe quel appareil du réseau.

Projet personnel, sans compte ni cloud : les données restent dans le dossier `instance/`, jamais sur GitHub.

---

## Ce que fait l'application

### Stock
- **Accueil** : ce qui t'attend aujourd'hui. Assemblage à reprendre, colis à réceptionner, pièces restées sur
  l'établi, fiches sans case, étiquettes à imprimer, stocks bas, colis en route, baisses de prix, activité récente.
- **Recherche** avec la notation des électroniciens (`10k 0805`, `100n`, `C25804`) et par case (`A3`, `AT-B12`).
- **Fiche composant** : caractéristiques, datasheet, photo, mouvements de stock, emplacement, aperçus du symbole et
  de l'empreinte (EasyEDA), fichiers KiCad, références croisées, projets qui l'utilisent.
- **Ajout** à partir d'une référence LCSC, Mouser, DigiKey, TME, d'un MPN ou d'un QR code de sachet : la fiche se
  remplit seule et l'app propose une case libre près des pièces de la même famille. Saisie manuelle possible
  (module AliExpress, lot sans référence).
- **Import de BOM CSV** (KiCad, JLCPCB, LCSC, Mouser, DigiKey, TME…) : comparaison au stock, création des fiches
  manquantes, quantités au choix.

### Rangement
- **Rangement Gridfinity** : meubles, tiroirs, plateaux et cases de toutes tailles ; on range par glisser-déposer,
  on filtre par catégorie, on « prend » des pièces qui partent sur l'**établi** puis on les remet.
- **Rangement lumineux** (ESP32 + WLED) : la case d'une pièce s'allume quand on la cherche, les tiroirs d'un kit
  clignotent à la couleur de leur catégorie, plan de câblage des bandes LED par meuble.
- **Commande vocale** (optionnelle, hors ligne) : « StockElec, cherche les WS2812B ».

### Projets
- **Projets** : BOM reliée au stock, cartes réalisables, réservation des pièces, fichiers (Gerber, placement,
  schéma, photos, PDF), carnet de bord, révisions, projets multi-cartes avec liaisons entre connecteurs.
- **Projets KiCad détectés** : scan des dossiers de projets, suivi des changements, rendu 3D de la carte.
- **Copilote KiCad** : page à garder ouverte à côté de KiCad. Elle lit le schéma en direct, dit ce qui est en stock,
  à commander ou à associer, et écrit la référence LCSC dans le schéma.
- **Assemblage guidé** en quatre étapes (kit, soudure, contrôle, clôture) : ordre de pose, plan de la carte,
  polarités, mesures, décompte du stock à la fin.
- **Blocs de conception** : bibliothèque de sous-circuits KiCad réutilisables, croisés avec le stock.
- **Simulation** : modèles ngspice générés pour les symboles KiCad du stock.

### Achats
- **Commandes** : création depuis un panier CSV, une BOM, un projet ou le réappro ; suivi de colis
  (17TRACK ou TrackingMore) ; réception ligne par ligne, avec création des fiches des nouvelles pièces.
- **Veille des prix** : relevé nocturne des prix par quantité, alertes de baisse et de rupture.

### Atelier
- **Étiquettes** : éditeur complet (calques, champs du composant, QR, code couleur, aperçu sur le bac), modèles
  par largeur de bac Gridfinity, impression en série sur planche A4 avec plusieurs formats mélangés.
- **Outils** : loi d'Ohm, diviseur de tension, résistance de LED, filtre RC, régulateur ajustable, code des
  résistances CMS, condensateurs, largeur de piste, et des fiches mémo (AOP, NE555, transistors, alimentations,
  bus, micros, protections, Li-ion, moteurs, LEDs adressables, capteurs, audio). Les résultats indiquent ce que tu as
  en stock pour câbler tout de suite.
- **Widgets OBS** pour les streams : pièce en cours de soudure, plan de la carte, chrono, multimètre PeakTech en
  direct, fiche du projet, objectif du stream…

### Réglages
- Clés des fournisseurs, suivi de colis, KiCad, étiquettes, catégories, widgets OBS.
- **Sauvegardes** : archive `.zip` téléchargeable, copie automatique quotidienne de la base, et copie de sécurité
  avant tout effacement.

---

## Installation

Python **3.10 ou plus récent** (développé et testé avec la 3.13).

```powershell
git clone https://github.com/<toi>/StockElec.git
cd StockElec
python -m venv .venv
.venv\Scripts\activate            # Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

L'adresse s'affiche au démarrage :

```
 * Running on http://127.0.0.1:5000        ← sur le PC lui-même
 * Running on http://192.168.x.x:5000      ← depuis un autre appareil du réseau
```

Au premier lancement, la base `instance/stock.db` est créée vide, avec son schéma complet. Pour reprendre tes
données, remets simplement ton dossier `instance/` (ou restaure une archive depuis Réglages → Sauvegarde).

### Dépendances optionnelles

Chaque fonction ci-dessous se désactive proprement si son outil manque ; la page Réglages indique ce qui est
détecté.

| Pour… | Installer |
|---|---|
| Générer symbole, empreinte et 3D KiCad des pièces LCSC | `pip install JLC2KiCadLib` |
| Rendu 3D des cartes, contrôles de netlist, BOM/placement JLCPCB | KiCad 8 ou plus récent (`kicad-cli`) |
| Vignettes des schémas PDF joints aux projets | Poppler (`pdftoppm`) dans le PATH |
| Vérifier les modèles de simulation | ngspice |
| Images produit Mouser (protégées contre les robots) | `pip install curl_cffi` |
| Commande vocale hors ligne | `pip install faster-whisper` (modèle téléchargé au premier usage) |
| Widget OBS « Multimètre » (PeakTech, puce FS9922) | `pyserial` (déjà dans `requirements.txt`) |

---

## Configuration

Tout se règle dans l'application, page **Réglages** (icône engrenage), et s'enregistre dans la base :

- **Fournisseurs** : LCSC fonctionne sans clé. Mouser (clé API gratuite), DigiKey (application OAuth2) et TME
  (token + secret) s'activent quand leurs clés sont renseignées. Sans clé, le fournisseur reste simplement inactif.
- **Suivi de colis** : clé 17TRACK ou TrackingMore, facultative (suivi manuel sinon).
- **KiCad** : chemin de `kicad-cli`, dossier de la bibliothèque générée, dossiers où chercher tes projets.
- **Rangement lumineux** : adresse IP de l'ESP32 (WLED) de chaque meuble.

Les clés étant stockées dans la base, elles ne quittent jamais le dossier `instance/`.

### Accès depuis le réseau

`run.py` écoute sur toutes les interfaces (`0.0.0.0:5000`), **sans mode debug** : la console de débogage de
Flask permettrait à n'importe qui sur le réseau d'exécuter du code sur le PC. Pour développer en local seulement,
on peut temporairement passer `debug=True` et retirer `host="0.0.0.0"`.

L'application **n'a pas d'authentification** : toute personne sur le réseau peut modifier ou effacer le stock.
C'est fait pour un réseau domestique, pas pour Internet ni un réseau partagé.

Le journal de la console n'affiche que les requêtes en erreur (4xx, 5xx) et les messages de l'application.

---

## Données

Tout ce qui est propre à ton atelier vit dans `instance/` (exclu de Git par `.gitignore`) :

```
instance/
├── stock.db            base SQLite : stock, rangements, projets, commandes, réglages, clés API
├── media/              photos produit et aperçus EasyEDA
├── projects/           fichiers joints aux projets
├── design_blocks/      fichiers des blocs de conception
├── kicad/              bibliothèque KiCad générée
├── kicad_thumbs/       rendus 3D des projets KiCad
└── backups/            copies automatiques de la base
```

Pour déplacer l'atelier sur un autre PC : copier le projet **et** le dossier `instance/`.

---

## Organisation du code

```
run.py                  point d'entrée (réseau local, journal limité aux erreurs)
config.py               chemins et secrets lus dans l'environnement
app/
├── __init__.py         création de l'application, enregistrement des blueprints
├── database.py         schéma SQLite unique + colonnes ajoutées au démarrage (pas de pile de migrations)
├── controllers/        un blueprint par page (routes, préparation des données)
├── models/             accès à la base (une table ou un domaine par module)
├── services/           logique métier : fournisseurs, KiCad, BOM, assemblage, suivi de colis, veille…
│   └── suppliers/      un module par fournisseur + registre (le seul endroit qui les liste)
├── templates/          Jinja, sans CSS ni JS en ligne ; partials/ pour les morceaux partagés
└── static/
    ├── css/            tokens → base → layout → composants → utilitaires (un fichier par composant)
    ├── js/             main.js + modules ES chargés selon la page ; vendor/ pour les bibliothèques tierces
    └── img/            logos fournisseurs, icônes de catégories, favicon
```

Conventions :

- **Contrôleur mince, modèle pour la base, service pour la logique** ; un service ne connaît pas Flask.
- **Templates** sans style ni script en ligne : le comportement passe par des attributs `data-*` lus par les
  modules JS.
- **CSS** : couleurs, espaces et rayons uniquement via les variables de `tokens.css` (thèmes sombre et clair),
  un préfixe de classes par page (`hm-` accueil, `rg-` rangement, `pjl-` projets…), pas de `!important` hors
  cas commentés (impression, attribut `hidden`, styles imposés par l'éditeur d'étiquettes).
- **JS** : modules ES natifs, sans framework ni étape de build ; chaque module ne s'active que si son élément
  racine est présent dans la page.
- Textes de l'interface et commentaires en français.

---

## Licence

Projet personnel, code non publié sous licence libre pour l'instant. Les bibliothèques de `app/static/js/vendor/`
gardent leurs licences respectives.
