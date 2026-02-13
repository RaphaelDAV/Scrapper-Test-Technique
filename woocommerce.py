#---------------------------------------------------------------
# woocommerce.py
# Dernière modification: 13-02-2026
#---------------------------------------------------------------

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import requests

from config import DEFAULT_STOCK_QUANTITY, WC_BASE_URL, WC_CONSUMER_KEY, WC_CONSUMER_SECRET

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------------------------------------------------
# CLASSES PRINCIPALES
# ------------------------------------------------------------------------------------------------------------
class WooClient:
    def __init__(self, base_url: str, ck: str, cs: str):
        if not base_url or not ck or not cs:
            raise ValueError("Config WooCommerce manquante dans le fichier .env.")
        self.base_url = base_url.rstrip("/")
        self.auth = (ck, cs)

    def _url(self, path: str) -> str:
        return f"{self.base_url}/wp-json/wc/v3{path}"

    def get(self, path: str, params: Optional[dict] = None) -> Any:
        url = self._url(path)
        r = requests.get(url, auth=self.auth, params=params, timeout=30)
        r.raise_for_status()
        try:
            return r.json()
        except requests.exceptions.JSONDecodeError:
            logger.error("Erreur JSON - URL: %s, Status: %s, Réponse: %s", url, r.status_code, r.text[:500])
            raise

    def post(self, path: str, payload: dict) -> Any:
        url = self._url(path)
        r = requests.post(url, auth=self.auth, json=payload, timeout=30)
        r.raise_for_status()
        try:
            return r.json()
        except requests.exceptions.JSONDecodeError:
            logger.error("Erreur JSON - URL: %s, Status: %s, Réponse: %s", url, r.status_code, r.text[:500])
            raise

# ------------------------------------------------------------------------------------------------------------
# UTILITAIRES
# ------------------------------------------------------------------------------------------------------------
# Transforme un texte en slug, exemple: "Pompe à chaleur" -> "pompe-a-chaleur"
def slugify(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "produit"

# Génère une référence logique si il n'y en aa pas dans le produit scrappé 
def build_ref(title: str, puissance: str, extra: str = "") -> str:
    base = slugify(title)[:20].upper()
    p = slugify(puissance).upper()[:20]
    e = slugify(extra).upper()[:10] if extra else ""
    parts = ["VH", base, p] + ([e] if e else [])
    return "-".join([x for x in parts if x])

#  Crée l'attribut Woo si beoin
def ensure_global_attribute(wc: WooClient, name: str) -> dict:
    existing = wc.get("/products/attributes", params={"per_page": 100})
    for a in existing:
        if (a.get("name") or "").strip().lower() == name.strip().lower():
            return a
    return wc.post("/products/attributes", {"name": name})

# Crée un terme d'attribut si besoin
def ensure_attribute_term(wc: WooClient, attribute_id: int, term_name: str) -> dict:
    terms = wc.get(f"/products/attributes/{attribute_id}/terms", params={"per_page": 100})
    for t in terms:
        if (t.get("name") or "").strip().lower() == term_name.strip().lower():
            return t
    return wc.post(f"/products/attributes/{attribute_id}/terms", {"name": term_name})

# ------------------------------------------------------------------------------------------------------------
# FONCTIONS PRINCIPALES
# ------------------------------------------------------------------------------------------------------------
# Crée le produit parent qui est variable
def create_variable_product(
    wc: WooClient,
    product: Dict[str, Any],
) -> Tuple[int, Dict[str, int]]:
    
    title = product.get("title") or product.get("titre") or "Produit"
    desc = product.get("description_html") or product.get("description") or ""
    short = product.get("short_description_html") or product.get("description_courte") or ""

    attributes_in = product.get("attributes") or product.get("attributs") or {}
    images_in = product.get("images") or []

    # Attributs globaux
    attr_name_to_id: Dict[str, int] = {}
    product_attributes_payload: List[dict] = []

    for attr_name, options in attributes_in.items():
        if not options:
            continue

        attr = ensure_global_attribute(wc, attr_name)
        attr_id = int(attr["id"])
        attr_name_to_id[attr_name] = attr_id

        for opt in options:
            ensure_attribute_term(wc, attr_id, opt)

        product_attributes_payload.append(
            {
                "id": attr_id,
                "variation": True,
                "visible": True,
                "options": options,
            }
        )

    # Images
    images_payload = [{"src": u} for u in images_in[:10] if u]

    payload = {
        "name": title,
        "type": "variable",
        "status": "publish",
        "description": desc,
        "short_description": short,
        "attributes": product_attributes_payload,
        "images": images_payload,
    }

    created = wc.post("/products", payload)
    product_id = int(created["id"])
    logger.info("Produit variable créé: id=%s | %s", product_id, title)

    return product_id, attr_name_to_id

# Créer les variations d'un même produit
def create_variations(
    wc: WooClient,
    product_id: int,
    product: Dict[str, Any],
    attr_name_to_id: Dict[str, int],
):
    title = product.get("title") or product.get("titre") or "Produit"
    variations_in: List[dict] = product.get("variations") or []

    if not variations_in:
        raise RuntimeError("Aucune variation trouvée dans le produit scrappé.")

    # On cherche la "Puissance"
    puissance_attr_name = None
    for k in attr_name_to_id.keys():
        if k.strip().lower() == "puissance":
            puissance_attr_name = k
            break
    if not puissance_attr_name:
        raise RuntimeError("Attribut 'Puissance' manquant.")

    puissance_attr_id = attr_name_to_id[puissance_attr_name]

    created_ids = []
    for v in variations_in:
        puissance = v.get("puissance") or v.get("Puissance") or ""
        price = v.get("price") or v.get("prix") or ""
        ref_hint = v.get("ref_hint") or v.get("ref_suggestion") or ""
        in_stock = v.get("in_stock") if "in_stock" in v else v.get("en_stock", True)
        stock_quantity = v.get("stock_quantity") if "stock_quantity" in v else v.get("quantite_stock")

        if not puissance or price in ("", None):
            logger.warning("Variation ignorée (puissance/prix manquant): %s", v)
            continue

        ref = ref_hint or build_ref(title, puissance)
        quantity = int(stock_quantity) if stock_quantity is not None else DEFAULT_STOCK_QUANTITY

        payload = {
            "regular_price": str(price),
            "ref": ref,
            "manage_stock": True,
            "stock_quantity": quantity,
            "in_stock": bool(in_stock),
            "attributes": [
                {"id": puissance_attr_id, "option": puissance}
            ],
        }

        created = wc.post(f"/products/{product_id}/variations", payload)
        created_ids.append(int(created["id"]))
        logger.info("Variation créée: %s | prix=%s | ref=%s", puissance, price, ref)

    if not created_ids:
        raise RuntimeError("Aucune variation n'a été créée (données manquantes?).")

    return created_ids
