"""Fabrique d'application Flask."""
import os

from flask import Flask, render_template, send_from_directory

from config import Config
from app import database


def create_app(config_object=Config):
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(config_object)

    database.register(app)
    _register_jinja(app)
    _register_blueprints(app)
    _register_errors(app)
    _register_media(app)

    from app.services.backup import auto_backup_if_due
    auto_backup_if_due(app)
    from app.services.price_watch import start_scheduler
    start_scheduler(app)
    return app


def _register_blueprints(app):
    from app.controllers.stock import bp as stock_bp
    from app.controllers.enrichment import bp as enrichment_bp
    from app.controllers.settings import bp as settings_bp
    from app.controllers.import_bom import bp as import_bp
    from app.controllers.rangement import bp as rangement_bp
    from app.controllers.kicad import bp as kicad_bp
    from app.controllers.labels import bp as labels_bp
    from app.controllers.projects import bp as projects_bp
    from app.controllers.home import bp as home_bp
    from app.controllers.orders import bp as orders_bp
    from app.controllers.design_blocks import bp as design_blocks_bp
    from app.controllers.tools import bp as tools_bp
    from app.controllers.assembly import bp as assembly_bp
    from app.controllers.watch import bp as watch_bp
    from app.controllers.copilot import bp as copilot_bp
    from app.controllers.stream import bp as stream_bp
    from app.controllers.leds import bp as leds_bp
    from app.controllers.voice import bp as voice_bp
    from app.controllers.kicad_scan import bp as kicad_scan_bp
    from app.controllers.systems import bp as systems_bp
    from app.controllers.sim import bp as sim_bp
    from app.services.cat_icons import icon_for as _caticon
    app.register_blueprint(stock_bp)
    app.register_blueprint(enrichment_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(import_bp)
    app.register_blueprint(rangement_bp)
    app.register_blueprint(kicad_bp)
    app.register_blueprint(labels_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(home_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(design_blocks_bp)
    app.register_blueprint(tools_bp)
    app.register_blueprint(assembly_bp)
    app.register_blueprint(watch_bp)
    app.register_blueprint(copilot_bp)
    app.register_blueprint(stream_bp)
    app.register_blueprint(leds_bp)
    app.register_blueprint(voice_bp)
    app.register_blueprint(kicad_scan_bp)
    app.register_blueprint(systems_bp)
    app.register_blueprint(sim_bp)
    app.jinja_env.filters["caticon"] = _caticon


def _register_jinja(app):
    from app.icons import row_icon
    from app.services.colors import row_color, category_color
    app.add_template_filter(row_icon, "cat_icon")
    app.add_template_filter(row_color, "cat_color")
    app.add_template_filter(category_color, "path_color")

    @app.template_global()
    def static_v(filename):
        """URL d'un fichier statique avec un suffixe de version (mtime) anti-cache."""
        from flask import url_for
        try:
            mtime = int(os.path.getmtime(os.path.join(app.static_folder, filename)))
        except OSError:
            mtime = 0
        return url_for("static", filename=filename, v=mtime)

    @app.template_filter("price")
    def price(value):
        if value is None:
            return "—"
        return f"{value:.4f} €".replace(".", ",")

    @app.template_filter("eur")
    def eur(value):
        if value is None:
            return "—"
        return f"{value:.2f} €".replace(".", ",")

    @app.context_processor
    def globals_():
        from app.models.price import unseen_count
        from app.services.suppliers import registry
        # suppliers : liste du registre (dicts) ; supplier : par clé, pour les templates
        sups = registry.for_templates()
        return {"app_name": "StockElec", "watch_unseen": unseen_count,
                "suppliers": sups, "supplier": {s["key"]: s for s in sups}}


def _register_errors(app):
    @app.errorhandler(404)
    def not_found(_e):
        return render_template("errors/404.html"), 404


def _register_media(app):
    media_dir = app.config["MEDIA_DIR"]

    @app.route("/media/<path:filename>")
    def media(filename):
        if os.path.isfile(os.path.join(media_dir, filename)):
            return send_from_directory(media_dir, filename)
        # Image manquante -> placeholder statique géré côté template
        return ("", 404)
