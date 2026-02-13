#---------------------------------------------------------------
# config.py
# Dernière modification: 13-02-2026
#---------------------------------------------------------------

import os
from dotenv import load_dotenv

load_dotenv()

# Timeout pour le chargement des pages (en millisecondes)
VITAHABITAT_TIMEOUT_MS = int(os.getenv("VITAHABITAT_TIMEOUT_MS", "30000"))
