#---------------------------------------------------------------
# main.py
# Dernière modification: 13-02-2026
#---------------------------------------------------------------

import argparse
import json
import logging
import os
import re
from datetime import datetime
from urllib.parse import urlparse
from scraper import scrape_product_json
from woocommerce import WooClient, create_variable_product, create_variations
from config import LOG_LEVEL, WC_BASE_URL, WC_CONSUMER_KEY, WC_CONSUMER_SECRET

# ------------------------------------------------------------------------------------------------------------
# LOGS
# ------------------------------------------------------------------------------------------------------------
def setup_logs():
    level = LOG_LEVEL if LOG_LEVEL else "INFO"
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    return logging.getLogger("main")
logger = setup_logs()

# ------------------------------------------------------------------------------------------------------------
# UTILITAIRES
# ------------------------------------------------------------------------------------------------------------

# Transforme un prduit scrapé en dictionnaire prêt pour l'export JSON (sp = ScrapedProduct ou dictionnaire)
def product_to_dict(sp) -> dict:

    # Si c'est un dict en JSON
    if isinstance(sp, dict):
        return {
            "titre": sp.get("title") or sp.get("titre") or "",
            "description": sp.get("description_html") or sp.get("description") or "",
            "description_courte": sp.get("short_description_html") or sp.get("description_courte") or "",
            "images": sp.get("images", []),
            "attributs": sp.get("attributes") or sp.get("attributs") or {},
            "variations": sp.get("variations", []), 
            "debug_json_candidates_count": sp.get("candidates_count"),
        }

    # Si c'est un objet ScrapedProduct
    return {
        "titre": sp.title,
        "description": sp.description_html,
        "description_courte": sp.short_description_html,
        "images": sp.images,
        "attributs": sp.attributes,
        "variations": [
            {
                "puissance": v.puissance,
                "prix": v.price,
                "sku_suggestion": v.sku_hint,
                "en_stock": getattr(v, "in_stock", True),
                "quantite_stock": getattr(v, "stock_qty", None),
            }
            for v in sp.variations
        ],
    }

# Détermine si une URL est une catégorie ou un produit
# Catégorie: ne finit pas par .html et ne contient pas le pattern /{categorie}/{id}-{slug}
# Produit: finit par .html ou contient le pattern /{categorie}/{id}-{slug}
def is_category_url(url: str) -> bool:
    path = urlparse(url).path or ""

    # Produit: page .html
    if path.endswith(".html"):
        return False

    # Produit: pattern /{categorie}/{id}-{slug}
    if re.search(r"/[a-z0-9-]+/\d{5,}-", path, re.I):
        return False

    return True

# ------------------------------------------------------------------------------------------------------------
# WOO COMMERCE
# ------------------------------------------------------------------------------------------------------------
# Assure que la configuration WooCommerce est présente
def ensure_woo_config():
    if not (WC_BASE_URL and WC_CONSUMER_KEY and WC_CONSUMER_SECRET):
        raise SystemExit(
            "Config Woo manquante. Vérifie WC_BASE_URL / WC_CONSUMER_KEY / WC_CONSUMER_SECRET dans .env"
        )
# ------------------------------------------------------------------------------------------------------------
# FONCTIONS PRINCIPALES
# ------------------------------------------------------------------------------------------------------------
def main():
    # Arguments en ligne de commande
    parser = argparse.ArgumentParser(description="Scraper Vitahabitat - Export JSON")
    parser.add_argument("url", help="URL produit ou catégorie vitahabitat.fr")
    parser.add_argument("--max-pages", type=int, default=10, help="Pagination max pour catégorie")
    parser.add_argument("--max-products", type=int, default=None, help="Limiter le nombre de produits à scraper")
    parser.add_argument("--import-woo", action="store_true", help="Crée le produit dans WooCommerce")
    args = parser.parse_args()

    if args.import_woo:
        ensure_woo_config()
        wc = WooClient(WC_BASE_URL, WC_CONSUMER_KEY, WC_CONSUMER_SECRET)
    else:
        wc = None

    all_products = []
    created_woo = []

    try:
        if is_category_url(args.url):
            # Scraper une catégorie
            product_links = scrape_product_json(args.url, max_pages=args.max_pages)
            logger.info("Trouvé %s produits dans la catégorie.", len(product_links))

            # Limiter si demandé
            if args.max_products is not None:
                product_links = product_links[: max(0, args.max_products)]
                logger.info("Limitation à %s produits.", len(product_links))

            for i, item in enumerate(product_links, 1):
                url = item.get("url")
                if not url:
                    logger.warning("Item sans URL, ignoré: %s", item)
                    continue

                try:
                    logger.info("[%d/%d] Scraping: %s", i, len(product_links), url)
                    sp = scrape_product_json(url)

                    product_data = product_to_dict(sp)
                    product_data["url_source"] = url

                    all_products.append(product_data)
                    
                    titre = sp.get("title") or sp.get("titre") or "Produit"
                    nb_variations = len(sp.get("variations", []))
                    logger.info("OK: %s (%d variations)", titre, nb_variations)

                except Exception as e:
                    logger.error("Erreur produit %s: %s", url, str(e))
                    continue

        else:
            # Scraper un seul produit
            logger.info("Scraping produit unique: %s", args.url)
            sp = scrape_product_json(args.url)

            product_data = product_to_dict(sp)
            product_data["url_source"] = args.url

            all_products.append(product_data)
            
            titre = sp.get("title") or sp.get("titre") or "Produit"
            nb_variations = len(sp.get("variations", []))
            logger.info("OK: %s (%d variations)", titre, nb_variations)

            if args.import_woo and wc:
                product_id, attr_map = create_variable_product(wc, sp)
                var_ids = create_variations(wc, product_id, sp, attr_map)
                created_woo.append(
                    {"url_source": args.url, "product_id": product_id, "variations_created": len(var_ids)}
                )

    except Exception:
        logger.exception("Erreur globale durant l'exécution.")
        raise

    result = {
        "nombre_produits": len(all_products),
        "source": args.url,
        "produits": all_products,
        "woo_created": created_woo,
    }
    json_output = json.dumps(result, ensure_ascii=False, indent=2)

    # Gestion automatique de la sortie
    output_dir = "outputs"
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    # Nom automatique: result_YYYY-MM-DD_HH-MM-SS.json
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    target_file = os.path.join(output_dir, f"result_{timestamp}.json")
    
    with open(target_file, "w", encoding="utf-8") as f:
        f.write(json_output)
    
    logger.info("Résultats sauvegardés dans: %s", target_file)


if __name__ == "__main__":
    main()
