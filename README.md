# StockElec

Gestion de stock de composants électroniques — Flask + SQLite, server-rendered (MVC),
sans API ni domotique. Quatre piliers : récupération de data (scrapers LCSC/Mouser/DigiKey
+ import BOM), listing des composants, fiche composant, rangement Gridfinity.

## Lancer

```bash
python -m venv .venv && source .venv/bin/activate   # (Windows : .venv\Scripts\activate)
pip install -r requirements.txt
python run.py
```

Puis http://localhost:5000

La base `instance/stock.db` est déjà fournie avec tes 224 composants migrés.
Les images produit vont dans `instance/media/` (servies via `/media/<fichier>`) ;
une référence sans image affiche un cadre vide, sans casser la page.

## Organisation

- `app/database.py` — schéma unique, pas de cruft de migration
- `app/models/` — accès données (component, category, storage)
- `app/controllers/` — blueprints (logique de route)
- `app/templates/` — Jinja, zéro CSS/JS inline
- `app/static/css/` — couches : tokens → base → layout → composants → utilitaires
- `app/static/js/` — un point d'entrée + modules ES (confort UI uniquement)

## Implémenté

- [x] Listing du stock (recherche serveur + filtre catégorie + stock bas + filtre instantané client)
- [x] Fiche composant (specs, attributs, datasheet, mouvements, emplacement Gridfinity)
- [x] Thème sombre/clair
- [x] Récupération de data : LCSC (sans clé) + Mouser/DigiKey (clés en Réglages) + flux d'ajout
- [x] Import BOM CSV (analyse vs stock + ajout des manquants)
- [x] Import BOM CSV (analyse vs stock + ajout des manquants)
- [x] Rangement Gridfinity (grille, cases multi-unités, assignation par popup)
- [x] Étiquettes : impression (fiche + planche A4 depuis la liste), QR, couleur catégorie
- [x] Éditeur visuel d'étiquettes (moteur d'origine, porté proprement : JS/CSS externes, data-actions)
- [x] KiCad : génération symbole/empreinte/3D (JLC2KiCadLib) + fusion + export vers KiCad
- [ ] Manuel intégré

## Fournisseurs

- **LCSC** — aucune configuration. Colle une référence `Cxxxx` dans « Ajouter ».
- **Mouser / DigiKey** — API officielles. Renseigne les clés dans la page
  **Réglages** (icône engrenage) ; elles sont stockées en base. Variables
  d'environnement (`.env.example`) acceptées en repli. Sans clés, ces
  fournisseurs restent simplement inactifs.

Les images produit sont téléchargées dans `instance/media/`.

## Aperçus symbole / empreinte

Sur la fiche d'un composant LCSC, les aperçus du **symbole** et de l'**empreinte** sont récupérés depuis EasyEDA (à la première ouverture) et mis en cache dans `instance/media/easyeda/`.

## KiCad

La génération des fichiers KiCad nécessite **JLC2KiCadLib** :

```bash
pip install JLC2KiCadLib
```

Réglages → « Bibliothèque KiCad » : génère pour tout le stock, fusionne par
catégorie, puis « Exporter vers KiCad » enregistre les librairies dans le
sym-lib-table / fp-lib-table de KiCad (détection automatique de la version
installée). Aussi disponible par composant depuis sa fiche. Fichiers générés
dans `instance/kicad/`.
- [x] Enrichissement automatique (complétion LCSC en masse + téléchargement des aperçus EasyEDA, en arrière-plan avec progression)
