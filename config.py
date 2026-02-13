#---------------------------------------------------------------
# config.py
# Dernière modification: 13-02-2026
#---------------------------------------------------------------

import os
from dotenv import load_dotenv

load_dotenv()

# Timeout pour le chargement des pages (en millisecondes)
VITAHABITAT_TIMEOUT_MS = int(os.getenv("VITAHABITAT_TIMEOUT_MS", "30000"))

# WooCommerce
WC_BASE_URL = os.getenv("WC_BASE_URL", "").rstrip("/")
WC_CONSUMER_KEY = os.getenv("WC_CONSUMER_KEY", "")
WC_CONSUMER_SECRET = os.getenv("WC_CONSUMER_SECRET", "")

# Images
IMAGES_MODE = os.getenv("IMAGES_MODE", "sideload").lower()

# Stock par défaut
DEFAULT_STOCK_QUANTITY = int(os.getenv("DEFAULT_STOCK_QUANTITY", "10"))

# Logs
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()