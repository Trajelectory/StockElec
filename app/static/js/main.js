/* Point d'entrée unique. Branche les modules sur leurs hooks data-*.
   Aucune logique métier ici : uniquement du confort d'interface. */
import { initTheme } from "./modules/theme.js";
import { initCopy } from "./modules/copy.js";
import { initRowLinks } from "./modules/row-link.js";
import { initFileName } from "./modules/file-name.js";
import { initRangement } from "./modules/rangement.js";
import { initKicadAdmin } from "./modules/kicad-admin.js";
import { initEnrichAdmin } from "./modules/enrich-admin.js";
import { initKicadFiche } from "./modules/kicad-fiche.js";
import { initEasyeda } from "./modules/easyeda.js";
import { initCadModal } from "./modules/cad-modal.js";
import { initFiche } from "./modules/fiche.js";
import { initComponentEdit } from "./modules/component-edit.js";
import { initConfirm } from "./modules/confirm.js";
import { initAutoSubmit } from "./modules/auto-submit.js";
import { initGerberViewer } from "./modules/gerber-viewer.js";
import { initPhotoGallery } from "./modules/photo-gallery.js";
import { initNotebook } from "./modules/notebook.js";
import { initAdd } from "./modules/add.js";
import { initAssembly } from "./modules/assembly/index.js";
import { initLedRangement, initLedLocate } from "./modules/leds.js";
import { initWatch, initPriceSparks } from "./modules/watch.js";
import { initTreeSelect } from "./modules/tree-select.js";
import { initProjects } from "./modules/projects.js";
import { initHomeSearch } from "./modules/home-search.js";
import { initStockList } from "./modules/stock-list.js";
import { initOrders } from "./modules/orders.js";
import { initOrderForm } from "./modules/order-form.js";
import { initSettings } from "./modules/settings.js";
import { initDesignBlocksDropzone, initDesignBlocksKicad } from "./modules/design-blocks.js";
import { initBlocks } from "./modules/blocks.js";
import { initCopilot, initCopilotOpen } from "./modules/copilot.js";
import { initCopilotTabs } from "./modules/copilot_add.js";
import { initBomImport } from "./modules/bom-import.js";
import { initVoice } from "./modules/voice.js";

initTheme();
initCopy();
initRowLinks();
initFileName();
initRangement();
initLedRangement();
initLedLocate();
initKicadAdmin();
initEnrichAdmin();
initKicadFiche();
initEasyeda();
initCadModal();
initFiche();
initComponentEdit();
initConfirm();
initAutoSubmit();
initGerberViewer();
initPhotoGallery();
initNotebook();
initAdd();
initAssembly();
initWatch();
initPriceSparks();
initTreeSelect();
initProjects();
initHomeSearch();
initStockList();
initOrders();
initOrderForm();
initSettings();
initDesignBlocksDropzone();
initDesignBlocksKicad();
initBlocks();
initCopilotTabs();
initCopilot();
initCopilotOpen();
initBomImport();

// Étiquettes et outils : modules chargés seulement sur leurs pages.
const lazy = { "[data-le]": ["./labels/editor.js", "initLabelEditor"],
  "[data-tool]": ["./tools/shell.js", "initTools"],
  "[data-lb]": ["./labels/library.js", "initLabelLibrary"],
  "[data-lp]": ["./labels/print.js", "initLabelPrint"],
  "[data-kscan]": ["./modules/kicad-scan.js", "initKicadScan"],
  "[data-sim]": ["./modules/sim-models.js", "initSimModels"],
  "[data-cablage]": ["./modules/cablage.js", "initCablage"],
  "[data-sys]": ["./modules/system.js", "initSystem"] };
for (const [hook, [path, fn]] of Object.entries(lazy)) {
  if (document.querySelector(hook)) import(path).then((m) => m[fn]());
}
initVoice();
