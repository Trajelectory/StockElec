# Nettoyage StockElec, 18/12/2026

Fichier à supprimer une fois lu : il ne sert qu'à garder la trace du ménage.

## Fichiers supprimés (jamais importés, chargés ni rendus)

- app/controllers/board3d.py
- app/controllers/debug.py
- app/models/led_equip.py
- app/services/kicad_3d.py
- app/static/css/components/board3d.css
- app/static/css/components/detail.css
- app/static/css/components/kicad.css
- app/static/css/components/label.css
- app/static/css/label-editor.css
- app/static/css/labels.css
- app/static/css/tray-labels.css
- app/static/js/label-editor-boot.js
- app/static/js/label-editor.js
- app/static/js/modules/add-form.js
- app/static/js/modules/assembly.js
- app/static/js/modules/board3d.js
- app/static/js/modules/capacitor-convert.js
- app/static/js/modules/cat-admin.js
- app/static/js/modules/cat-tree.js
- app/static/js/modules/label-editor.js
- app/static/js/modules/labels-select.js
- app/static/js/modules/led-resistor.js
- app/static/js/modules/ohm-law.js
- app/static/js/modules/resistor-smd.js
- app/static/js/modules/stock-qty.js
- app/static/js/modules/table-filter.js
- app/static/js/modules/voltage-divider.js
- app/static/js/modules/wipe.js
- app/static/js/vendor/model-viewer.min.js
- app/templates/design_blocks/detail.html
- app/templates/enrichment/preview.html
- app/templates/import/result.html
- app/templates/labels/_label.html
- app/templates/labels/_layout.html
- app/templates/labels/sheet.html
- app/templates/labels/single.html
- app/templates/partials/_component_row.html
- app/templates/projects/_board3d.html
- app/templates/rangement/labels.html
- app/templates/settings/_cat_tree.html
- app/templates/tools/_nav.html
- app/templates/tools/ohm_law.html
- app/templates/tools/resistor_smd.html
- app/templates/tools/voltage_divider.html
- scripts/build_preview.py
- scripts/migrate_from_old.py

## Modifié sans changer le comportement

- **Python** : logs de debug retirés (EasyEDA, DigiKey, LCSC, images, KiCad). Les logs utiles sont gardés : modifs de bibliothèques KiCad, fin de tâche, tous les avertissements et erreurs. Variables jamais lues retirées (projects.py, models/leds.py, models/pcb.py). Lignes vides normalisées. Blueprint debug désenregistré.
- **JS** : imports, variables et fonctions inutilisés retirés (aop.js, voice.js, labels/editor.js). `export` retiré des fonctions internes à leur module. 0 console.log, ESLint propre.
- **Templates** : macro `coil` inutilisée retirée ; commentaires HTML passés en `{# #}`, donc absents des pages envoyées.
- **CSS** : 274 règles mortes retirées : ancien éditeur d'étiquettes, anciennes versions de Rangement, petites classes orphelines. `!important` passés de 77 à 30 :
  - les 17 copies de `[hidden] { display:none !important }`, une par module, sont remplacées par une seule règle dans base.css ;
  - les fix rapides sont remplacés par un sélecteur plus précis (design-blocks, labels, orders, stock-list) ou supprimés quand ils ne servaient à rien (settings, fiches) ;
  - restent ceux qui ont une raison, commentée : impression, glisser-déposer, styles en ligne de l'éditeur d'étiquettes (lbl.css), marqueur stock bas de Rangement.

## Seul changement visible

Formulaire « Nouveau bloc » : la liste de fichiers vide était censée être cachée (`hidden`), mais son `display:flex` l'emportait et laissait 10 px vides sous la zone de dépôt. La règle `[hidden]` globale corrige ça.

## Comment ça a été testé

L'original et la version nettoyée ont tourné côte à côte, chacun sur une copie de la même base de test (réseau coupé) :
- les 111 URL : statut, contenu, capture d'écran, erreurs JS, en thème sombre et en thème clair ;
- les styles calculés de chaque élément, avec et sans chaque `!important` ;
- des parcours scriptés : éditeur d'étiquettes (texte, champs, pipette, aperçu bac, sauvegarde), familles, faces avant et feuille A4 mixte, assemblage (compteur, étapes, mode établi), veille ;
- un clic sur chaque bouton non destructif des 91 pages ;
- les actions qui écrivent dans la base, jouées dans le navigateur puis comparées table par table et fichier par fichier :
  - ajout manuel avec photo ;
  - import de BOM (analyse puis ajout au stock) ;
  - commande depuis un CSV, enregistrement et réception ;
  - BOM, fichiers, réservation et fabrication d'un projet ;
  - photo et fichier KiCad d'une fiche, stock, modification et duplication ;
  - catégories et réglages ;
  - Rangement (prendre, retirer, enregistrer) ;
  - blocs, commandes et projets (création, modification, archivage, suppression) ;
  - étiquettes (copie, suppression) ;
  - effacement de la base ;
- toutes les requêtes d'écriture enregistrées, rejouées à l'identique sur les deux versions.

Non testable ici, faute d'accès réseau : les appels aux fournisseurs (recherche LCSC, DigiKey, Mouser, TME, images, génération KiCad). Leur code n'a perdu que des lignes de log ; le reste est identique ligne pour ligne.

Résultat identique partout, sauf les écarts attendus : port et chemin de la base dans Réglages, horodatage de la sauvegarde, et le bloc ci-dessus.
