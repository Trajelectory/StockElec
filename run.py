"""Point d'entrée : python run.py lance StockElec sur le port 5000, accessible depuis le réseau local
(http://<IP du PC>:5000). Pas de mode debug : sa console d'erreur exécute du code, à ne jamais ouvrir au réseau."""
import logging
import re

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


class _ErrorsOnly(logging.Filter):
    """Journal des requêtes : seulement celles qui échouent (4xx, 5xx), pas chaque fichier servi."""

    def filter(self, record):
        if len(record.args or ()) != 3:          # messages du serveur (démarrage…) : gardés
            return True
        code = re.sub(r"\x1b\[[0-9;]*m", "", str(record.args[1]))      # le code peut être coloré
        return not code.isdigit() or int(code) >= 400


logging.getLogger("werkzeug").addFilter(_ErrorsOnly())

from app import create_app  # noqa: E402 — après la config des logs

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
