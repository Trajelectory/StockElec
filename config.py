"""Configuration de l'application. Pas de secrets : le scraping fournisseur
n'utilise aucune clé API."""
import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.environ.get("STOCKELEC_SECRET", "dev-only-change-in-prod")
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    DATABASE = os.path.join(INSTANCE_DIR, "stock.db")
    # Dossier des images produit téléchargées (servies via /media/...)
    MEDIA_DIR = os.path.join(INSTANCE_DIR, "media")
    PROJECTS_DIR = os.path.join(INSTANCE_DIR, "projects")
    JSON_AS_ASCII = False

    # Fournisseurs payants (optionnels) — lus dans l'environnement, jamais exposés au front.
    # LCSC ne nécessite aucune clé.
    MOUSER_API_KEY = os.environ.get("MOUSER_API_KEY", "")
    DIGIKEY_CLIENT_ID = os.environ.get("DIGIKEY_CLIENT_ID", "")
    DIGIKEY_CLIENT_SECRET = os.environ.get("DIGIKEY_CLIENT_SECRET", "")
