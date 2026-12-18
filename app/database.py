"""Couche d'accès SQLite — connexion par requête + schéma unique.

Volontairement sans pile de migrations : le schéma est défini une seule fois ici,
et les colonnes ajoutées depuis sont complétées au démarrage.
"""
import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id        INTEGER PRIMARY KEY,
    parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    name      TEXT NOT NULL,
    full_path TEXT
);

CREATE TABLE IF NOT EXISTS components (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    lcsc_part_number    TEXT UNIQUE,
    mpn                 TEXT,
    manufacturer        TEXT,
    package             TEXT,
    description         TEXT,
    description_long    TEXT,
    category_id         INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    quantity            INTEGER NOT NULL DEFAULT 0,
    min_stock           INTEGER NOT NULL DEFAULT 0,
    unit_price          REAL,
    moq                 INTEGER,
    mouser_part_number  TEXT,
    digikey_part_number TEXT,
    tme_part_number     TEXT,
    datasheet_url       TEXT,
    product_url         TEXT,
    image_path          TEXT,
    notes               TEXT,
    attributes          TEXT,
    created_at          TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at          TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TRIGGER IF NOT EXISTS components_touch
AFTER UPDATE ON components
BEGIN
    UPDATE components SET updated_at = datetime('now', 'localtime')
    WHERE id = NEW.id;
END;

CREATE TABLE IF NOT EXISTS stock_movements (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id INTEGER NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    type         TEXT NOT NULL,
    quantity     INTEGER NOT NULL,
    note         TEXT,
    created_at   TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS storages (
    id       TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    icon     TEXT DEFAULT '',
    position INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS trays (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    storage_id TEXT NOT NULL REFERENCES storages(id) ON DELETE CASCADE,
    code       TEXT NOT NULL,
    name       TEXT,
    cols       INTEGER NOT NULL,
    rows       INTEGER NOT NULL,
    position   INTEGER DEFAULT 0,
    UNIQUE (storage_id, code)
);

CREATE TABLE IF NOT EXISTS bench (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id INTEGER NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    qty          INTEGER NOT NULL DEFAULT 0,
    project      TEXT DEFAULT '',
    created_at   TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS cells (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tray_id      INTEGER NOT NULL REFERENCES trays(id) ON DELETE CASCADE,
    idx          INTEGER NOT NULL,
    width        INTEGER NOT NULL DEFAULT 1,
    height       INTEGER NOT NULL DEFAULT 1,
    component_id INTEGER REFERENCES components(id) ON DELETE SET NULL,
    UNIQUE (tray_id, idx)
);

CREATE INDEX IF NOT EXISTS idx_components_category ON components(category_id);
CREATE INDEX IF NOT EXISTS idx_components_lcsc     ON components(lcsc_part_number);
CREATE INDEX IF NOT EXISTS idx_components_desc     ON components(description);
CREATE INDEX IF NOT EXISTS idx_movements_component ON stock_movements(component_id);
CREATE INDEX IF NOT EXISTS idx_cells_component     ON cells(component_id);
CREATE INDEX IF NOT EXISTS idx_cells_tray          ON cells(tray_id);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS kicad_scan (
    sch_key       TEXT PRIMARY KEY,
    sch_path      TEXT NOT NULL,
    ignored       INTEGER DEFAULT 0,
    imported_sig  TEXT DEFAULT '',
    imported_refs TEXT DEFAULT '',
    imported_at   TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    revision    TEXT DEFAULT '',
    status      TEXT DEFAULT 'idea',
    description TEXT DEFAULT '',
    repo_url    TEXT DEFAULT '',
    order_url   TEXT DEFAULT '',
    notes       TEXT DEFAULT '',
    notebook    TEXT DEFAULT '',
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS project_files (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind       TEXT DEFAULT 'other',
    filename   TEXT NOT NULL,
    path       TEXT NOT NULL,
    size       INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS project_bom (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    designator   TEXT DEFAULT '',
    value        TEXT DEFAULT '',
    package      TEXT DEFAULT '',
    mpn          TEXT DEFAULT '',
    lcsc         TEXT DEFAULT '',
    quantity     INTEGER DEFAULT 1,
    component_id INTEGER REFERENCES components(id) ON DELETE SET NULL,
    comment      TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS crossref_attempts (
    component_id INTEGER NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    supplier     TEXT NOT NULL,
    status       TEXT NOT NULL,
    tried_at     TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (component_id, supplier)
);

CREATE TABLE IF NOT EXISTS project_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    message     TEXT NOT NULL,
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS design_blocks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL DEFAULT 'Sans nom',
    description TEXT DEFAULT '',
    tags        TEXT DEFAULT '',
    thumbnail   TEXT DEFAULT '',
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS price_checks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id INTEGER NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    source       TEXT NOT NULL,
    checked_at   TEXT DEFAULT (datetime('now', 'localtime')),
    found        INTEGER DEFAULT 1,
    price        REAL,
    price10      REAL,
    price100     REAL,
    currency     TEXT DEFAULT '',
    stock        INTEGER,
    lifecycle    TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_price_checks ON price_checks(component_id, source, checked_at);

CREATE TABLE IF NOT EXISTS price_alerts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id INTEGER NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    kind         TEXT NOT NULL,
    message      TEXT NOT NULL,
    value        REAL,
    created_at   TEXT DEFAULT (datetime('now', 'localtime')),
    seen         INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS kicad_assoc (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    ref          TEXT NOT NULL,
    value        TEXT DEFAULT '',
    footprint    TEXT DEFAULT '',
    component_id INTEGER REFERENCES components(id) ON DELETE CASCADE,
    lcsc         TEXT DEFAULT '',
    created_at   TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE (project_id, ref)
);

CREATE TABLE IF NOT EXISTS kicad_journal (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    at         REAL NOT NULL,
    items      TEXT DEFAULT '[]',
    delta      REAL,
    cost       REAL,
    partial    INTEGER DEFAULT 0,
    in_notebook INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS assembly_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    boards      INTEGER DEFAULT 1,
    phase       TEXT DEFAULT 'pick',
    picked      TEXT DEFAULT '[]',
    soldered    TEXT DEFAULT '[]',
    current     INTEGER,
    note        TEXT DEFAULT '',
    started_at  TEXT DEFAULT (datetime('now', 'localtime')),
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS design_block_files (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    block_id    INTEGER NOT NULL REFERENCES design_blocks(id) ON DELETE CASCADE,
    kind        TEXT DEFAULT 'other',
    filename    TEXT NOT NULL,
    path        TEXT NOT NULL,
    size        INTEGER DEFAULT 0,
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS orders (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor           TEXT NOT NULL DEFAULT '',
    order_number     TEXT DEFAULT '',
    tracking_number  TEXT DEFAULT '',
    project_id       INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    url              TEXT DEFAULT '',
    notes            TEXT DEFAULT '',
    archived         INTEGER DEFAULT 0,
    received         INTEGER DEFAULT 0,
    ordered_at       TEXT DEFAULT '',
    shipping         REAL DEFAULT 0,
    received_at      TEXT DEFAULT '',
    track_carrier    TEXT DEFAULT '',
    track_registered INTEGER DEFAULT 0,
    track_status     TEXT DEFAULT '',
    track_stage      TEXT DEFAULT '',
    track_event      TEXT DEFAULT '',
    track_event_at   TEXT DEFAULT '',
    track_eta        TEXT DEFAULT '',
    track_events     TEXT DEFAULT '[]',
    track_error      TEXT DEFAULT '',
    track_checked_at TEXT DEFAULT '',
    created_at       TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS label_models (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    layout      TEXT NOT NULL,
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS label_prints (
    component_id INTEGER PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE,
    printed_at   TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS spice_models (
    component_id INTEGER PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE,
    family     TEXT DEFAULT '',
    overrides  TEXT DEFAULT '{}',
    roles      TEXT DEFAULT '{}',
    roles_ok   INTEGER DEFAULT 0,
    skip       INTEGER DEFAULT 0,
    written_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS order_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    component_id INTEGER REFERENCES components(id) ON DELETE SET NULL,
    part         TEXT DEFAULT '',
    description  TEXT DEFAULT '',
    quantity     INTEGER DEFAULT 1,
    unit_price   REAL,
    received     INTEGER DEFAULT 0,
    stocked_qty  INTEGER DEFAULT 0
);

-- Projets multi-cartes : liaison entre un connecteur d'une carte et celui d'une autre
CREATE TABLE IF NOT EXISTS board_links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    system_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    a_project   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    a_ref       TEXT NOT NULL,
    b_project   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    b_ref       TEXT NOT NULL,
    mirror      INTEGER DEFAULT 0,            -- carte B montée retournée / nappe : rangées inversées
    confirmed   TEXT DEFAULT '{}',            -- {"9": "same", "11": "nc"} : écarts acceptés par broche (côté A)
    last_state  TEXT DEFAULT '',              -- ok | warn | bad | err (dernier contrôle)
    last_text   TEXT DEFAULT '',
    checked_at  TEXT DEFAULT '',
    created_at  TEXT DEFAULT (datetime('now'))
);
-- Révisions testées ensemble (montées, ou liaisons conformes au contrôle)
CREATE TABLE IF NOT EXISTS board_compat (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    system_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    a_project   INTEGER NOT NULL, a_rev TEXT NOT NULL DEFAULT '',
    b_project   INTEGER NOT NULL, b_rev TEXT NOT NULL DEFAULT '',
    state       TEXT NOT NULL,                -- mounted | ok | bad
    note        TEXT DEFAULT '',
    updated_at  TEXT DEFAULT (datetime('now')),
    UNIQUE (system_id, a_project, a_rev, b_project, b_rev)
);
"""


def get_db():
    """Connexion SQLite attachée au contexte de requête."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _ensure_columns(con):
    """Migrations légères : ajoute les colonnes manquantes aux tables existantes."""
    wanted = {
        "projects": [("notebook", "TEXT DEFAULT ''"),
                     ("boards_planned", "INTEGER DEFAULT 1"),
                     ("reserve", "INTEGER DEFAULT 0"),
                     ("order_number", "TEXT DEFAULT ''"),
                     ("tracking_number", "TEXT DEFAULT ''"),
                     ("kicad_sch", "TEXT DEFAULT ''"),
                     ("kicad_snapshot", "TEXT DEFAULT ''"),
                     # projets multi-cartes : kind = 'system' pour le projet qui regroupe ses cartes ;
                     # une carte pointe vers son système (parent_id) avec un rôle et une quantité par système
                     ("kind", "TEXT DEFAULT 'board'"), ("parent_id", "INTEGER"),
                     ("board_role", "TEXT DEFAULT ''"), ("board_qty", "INTEGER DEFAULT 1"),
                     ("board_pos", "INTEGER DEFAULT 0")],
        "project_files": [("cpl_offset_x", "REAL DEFAULT 0"),
                           ("cpl_offset_y", "REAL DEFAULT 0"),
                           ("cpl_placed", "TEXT DEFAULT '[]'")],
        "trays": [("color", "TEXT"),
                  # LED : côté d'arrivée du câble dans le tiroir (le serpentin part de la rangée du fond)
                  ("led_entree", "TEXT DEFAULT 'gauche'"),
                  # fiche de câblage : sortie 5 V du controller qui alimente ce tiroir (0 = automatique)
                  ("led_sortie", "INTEGER DEFAULT 0")],
        "storages": [("prefix", "TEXT DEFAULT ''"),
                     # LED : IP de l'ESP32 (vide = pas de LED) ; bande des façades branchée par l'autre bout
                     ("led_ip", "TEXT DEFAULT ''"), ("led_rev_front", "INTEGER DEFAULT 0"),
                     # fiche de câblage : nombre de sorties 5 V du controller, course des tiroirs (cm)
                     ("led_sorties", "INTEGER DEFAULT 4"), ("led_course", "INTEGER DEFAULT 40")],
        "assembly_sessions": [("updated_at", "TEXT DEFAULT ''"), ("active_seconds", "INTEGER DEFAULT 0"), ("progress", "TEXT DEFAULT '{}'")],
        "orders": [("received", "INTEGER DEFAULT 0"), ("ordered_at", "TEXT DEFAULT ''"),
                   ("shipping", "REAL DEFAULT 0"), ("received_at", "TEXT DEFAULT ''"),
                   ("track_carrier", "TEXT DEFAULT ''"), ("track_registered", "INTEGER DEFAULT 0"),
                   ("track_status", "TEXT DEFAULT ''"), ("track_stage", "TEXT DEFAULT ''"),
                   ("track_event", "TEXT DEFAULT ''"), ("track_event_at", "TEXT DEFAULT ''"),
                   ("track_eta", "TEXT DEFAULT ''"), ("track_events", "TEXT DEFAULT '[]'"),
                   ("track_error", "TEXT DEFAULT ''"), ("track_checked_at", "TEXT DEFAULT ''")],
        "order_items": [("unit_price", "REAL"), ("received", "INTEGER DEFAULT 0"),
                        ("stocked_qty", "INTEGER DEFAULT 0")],
        "components": [("moq", "INTEGER"), ("watch_ignore", "INTEGER DEFAULT 0"), ("tme_part_number", "TEXT"),
                       # PCB nus d'un projet : la fiche « PCB <projet> <rév.> » pointe vers son projet
                       ("pcb_project_id", "INTEGER")],
    }
    for table, cols in wanted.items():
        try:
            existing = {r[1] for r in con.execute(f"PRAGMA table_info({table})").fetchall()}
        except Exception:
            continue
        for name, decl in cols:
            if name not in existing:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def init_db(app):
    """Crée le fichier et le schéma s'ils n'existent pas."""
    import os
    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    os.makedirs(app.config["MEDIA_DIR"], exist_ok=True)
    os.makedirs(app.config.get("PROJECTS_DIR", os.path.join(app.config["INSTANCE_DIR"], "projects")), exist_ok=True)
    con = sqlite3.connect(app.config["DATABASE"])
    con.executescript(SCHEMA)
    # Anciennes versions du rangement lumineux (remplacées par l'IP du meuble) : tables inutiles.
    con.executescript("DROP TABLE IF EXISTS led_tray_cfg; DROP TABLE IF EXISTS led_equip; "
                      "DROP TABLE IF EXISTS led_map; DROP TABLE IF EXISTS led_strips;")
    _ensure_columns(con)
    con.commit()
    con.close()


def register(app):
    init_db(app)
    app.teardown_appcontext(close_db)
