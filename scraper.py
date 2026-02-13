#---------------------------------------------------------------
# scraper.py
# Dernière modification: 13-02-2026
#---------------------------------------------------------------

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError
from config import VITAHABITAT_TIMEOUT_MS
logger = logging.getLogger(__name__)


# ------------------------------------------------------------------------------------------------------------
# TYPES
# ------------------------------------------------------------------------------------------------------------
@dataclass
class HeatingInfoClass:
    puissance: str
    price: str
    sku_hint: str
    reference: Optional[str] = None
    marque: Optional[str] = None
    nom: Optional[str] = None
    hauteur_mm: Optional[str] = None
    largeur_mm: Optional[str] = None
    epaisseur_mm: Optional[str] = None
    poids_kg: Optional[str] = None
    disponibilite: Optional[str] = None


# ------------------------------------------------------------------------------------------------------------
# UTILITAIRES D'EXTRACTION JSON
# ------------------------------------------------------------------------------------------------------------

# Convertit par exemple 1 003,59 € en 1003.59
def clean_price(price_text: str) -> str: 
    if not price_text:
        return ""
    
    # Nettoyer tous les types d'espaces
    t = price_text.strip().replace("€", "").replace("\u202f", "").replace("\u00a0", "").replace(" ", "")

    # Remplacer la virgule par un point
    t = t.replace(",", ".")
    
    # Extraire le nombre (tout ce qui est chiffre ou point)
    m = re.findall(r"[0-9.]+", t)
    return m[0] if m else ""

# Extrait des blocs JSON plausibles depuis le HTML:
def extract_json_from_html(html: str) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []

    # 1) JSON-LD
    for m in re.finditer(
        r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
        html,
        re.S | re.I,
    ):
        raw = m.group(1).strip()
        try:
            obj = json.loads(raw)
            candidates.append(obj)
        except Exception:
            pass

    # 2) Objets JS simples
    for m in re.finditer(
        r"(?:var|let|const)\s+([A-Za-z0-9_$]+)\s*=\s*(\{.*?\})\s*;",
        html,
        re.S,
    ):
        raw_obj = m.group(2)
        try:
            candidates.append(json.loads(raw_obj))
        except Exception:
            pass

    # 3) Autres objets JS
    for m in re.finditer(
        r"(?:window\.)[A-Za-z0-9_$]+\s*=\s*(\{.*?\})\s*;",
        html,
        re.S,
    ):
        raw_obj = m.group(1)
        try:
            candidates.append(json.loads(raw_obj))
        except Exception:
            pass

    return candidates

# Parcours des objets JSON et retourne les éléments qui matchent avec les attributs que l'on souhaite 
def find_in_json(obj: Any, attributes) -> List[Any]:
    results: List[Any] = []
    stack = [obj]
    while stack:
        current = stack.pop()
        try:
            if attributes(current):
                results.append(current)
        except Exception:
            pass

        if isinstance(current, dict):
            for v in current.values():
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(current, list):
            for v in current:
                if isinstance(v, (dict, list)):
                    stack.append(v)
    return results

# Extrait un produit si l'on a le titre et au moins une variation avec puissance + prix
def extract_variations_from_candidates(candidates: List[Dict[str, Any]]) -> Tuple[Dict[str, List[str]], List[HeatingInfoClass]]:
    attributes: Dict[str, List[str]] = {}
    variations: List[HeatingInfoClass] = []

    def add_attributes(name: str, value: str):
        attributes.setdefault(name, [])
        if value not in attributes[name]:
            attributes[name].append(value)

    # Cherche des "listes de variations" dans tous les JSON
    for root in candidates:
        # Récupère toutes les listes dont les items sont dict
        lists = find_in_json(root, lambda x: isinstance(x, list) and x and isinstance(x[0], dict))

        for lst in lists:
            for it in lst:
                if not isinstance(it, dict):
                    continue

                # Puissance: contient "puissance" ou valeur contenant "W"/"kW"
                puissance_val: Optional[str] = None
                for k, v in it.items():
                    kk = str(k).lower()
                    if "puissance" in kk:
                        puissance_val = str(v).strip()
                        break

                if not puissance_val:
                    for v in it.values():
                        vs = str(v)
                        if re.search(r"\b\d+\s*(w|kw)\b", vs, re.I):
                            puissance_val = re.search(r"\b\d+\s*(w|kw)\b", vs, re.I).group(0)
                            break

                # Prix: champs fréquents
                price_val = None
                for pk in ["display_price", "price", "amount", "final_price", "current_price", "regular_price"]:
                    if pk in it:
                        price_val = it.get(pk)
                        break

                if puissance_val and price_val is not None:
                    p = str(price_val).strip()
                    p = clean_price(p) or p

                    add_attributes("Puissance", puissance_val)
                    variations.append(
                        HeatingInfoClass(
                            puissance=puissance_val,
                            price=p,
                            sku_hint=re.sub(r"[^A-Za-z0-9]+", "-", puissance_val).strip("-").upper(),
                        )
                    )

    # Si plusieurs JSON contiennent la même puissance,on garde une seule variation par puissance.
    dedup = {}
    for v in variations:
        dedup[v.puissance] = v
    variations = list(dedup.values())

    if "Puissance" in attributes and variations:
        return attributes, variations
    return {}, []


# ------------------------------------------------------------------------------------------------------------
# SCRAPING (HTML + JSON)
# ------------------------------------------------------------------------------------------------------------

# Charge la page, récupère le HTML, extrait les JSON candidats. Si aucune variation JSON n'est trouvée, utilise le scraping HTML des produits liés.
# Retourne un dict avec: titre, description_html, short_description_html, images, attributes, variations, candidates_count (debug) 
def scrape_product_json(url: str) -> Dict[str, Any]:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            page.goto(url, timeout=VITAHABITAT_TIMEOUT_MS, wait_until="domcontentloaded")
        except PWTimeoutError:
            browser.close()
            raise RuntimeError(f"Timeout lors du chargement de {url}")

        # Attends que le contenu se charge
        page.wait_for_timeout(2000)
        
        # Extrait le titre
        title = ""
        for sel in ["h1", ".product-title", "[class*='product-title']"]:
            el = page.query_selector(sel)
            if el:
                title = (el.inner_text() or "").strip()
                if title:
                    break
        
        # Extrait les images, ne garde que celles qui ont un pattern de produit (ex: /123456-pdt_) et convertit en HD
        images = []
        seen = set()
        for img in page.query_selector_all("#content img"):
            src = (img.get_attribute("src") or img.get_attribute("data-src") or "").strip()
            if src and src not in seen and re.search(r'/\d+-pdt_', src):
                # Convertit en HD
                src_hd = re.sub(r'-pdt_\d+/', '-large_default/', src)
                seen.add(src)
                images.append(src_hd)
        
        # Tentative 1: extraction JSON
        html = page.content()
        candidates = extract_json_from_html(html)
        attributes, variations = extract_variations_from_candidates(candidates)

        logger.info("JSON candidates=%s | variations=%s", len(candidates), len(variations))

        # Tentative 2: si pas de variations JSON, scrape les produits liés HTML
        if not variations:
            logger.info("Aucune variation JSON → scraping HTML")
            attributes, variations = scrape_product_html(page)
        
        browser.close()

    return {
        "title": title,
        "description_html": "", 
        "short_description_html": "",
        "images": images,
        "attributes": attributes,
        "variations": [v.__dict__ for v in variations],
        "candidates_count": len(candidates),
    }

# Scrape les varidations de produits depuis le HTML  
def scrape_product_html(page) -> Tuple[Dict[str, List[str]], List[HeatingInfoClass]]:
    attributes: Dict[str, List[str]] = {}
    variations: List[HeatingInfoClass] = []
    
    # Cherche la section des produits
    related_selectors = [".sidebar-product-relateds", ".related_products#puissances", "#puissances"]
    
    related_section = None
    for sel in related_selectors:
        section = page.query_selector(sel)
        if section:
            related_section = section
            break
    
    if not related_section:
        logger.debug("Aucune section 'related products' trouvée")
        return attributes, variations

    # Cherche les divs .product-related 
    products = related_section.query_selector_all(".product-related")
    logger.debug(f"Trouvé {len(products)} produits liés (.product-related)")
    
    if not products:
        logger.debug("Aucun .product-related trouvé")
        return attributes, variations
    
    for product_div in products:
        try:
            # Récupère tout le texte du div trouvé
            text = product_div.inner_text()
            
            # Extrait les champs avec des regex
            marque_match = re.search(r'Marque\s*:\s*(.+)', text, re.IGNORECASE)
            ref_match = re.search(r'Référence\s*:\s*(.+)', text, re.IGNORECASE)
            hauteur_match = re.search(r'Hauteur\s*\(en mm\)\s*:\s*(\d+)', text, re.IGNORECASE)
            largeur_match = re.search(r'Largeur\s*\(en mm\)\s*:\s*(\d+)', text, re.IGNORECASE)
            epaisseur_match = re.search(r'Epaisseur\s*\(mm\)\s*:\s*(\d+)', text, re.IGNORECASE)
            poids_match = re.search(r'Poids\s*\(kg\)\s*:\s*(\d+)', text, re.IGNORECASE)
            dispo_match = re.search(r'(En stock|Rupture de stock|Disponible)', text, re.IGNORECASE)
            
            # Extrait le titre (peut contenir la référence)
            title_el = product_div.query_selector(".title")
            nom = title_el.inner_text().strip() if title_el else ""
            
            # Extrait puissance et prix
            puissance_match = re.search(r'\b(\d+)\s*[kK]?[wW]\b', text)
            price_match = re.search(r'([\d\s\u202f\u00a0,.]+)\s*€\s*TTC', text)
            
            if not puissance_match or not price_match:
                logger.debug(f"Puissance ou prix manquant, skip: {text[:100]}")
                continue
            
            puissance = puissance_match.group(0).strip()
            price_raw = price_match.group(1)
            price = clean_price(price_raw)
            
            marque = marque_match.group(1).strip() if marque_match else ""
            reference = ref_match.group(1).strip() if ref_match else ""
            hauteur = hauteur_match.group(1).strip() if hauteur_match else ""
            largeur = largeur_match.group(1).strip() if largeur_match else ""
            epaisseur = epaisseur_match.group(1).strip() if epaisseur_match else ""
            poids = poids_match.group(1).strip() if poids_match else ""
            disponibilite = dispo_match.group(0).strip() if dispo_match else ""
            
            # Ajoute la puissance aux attributs
            attributes.setdefault("Puissance", [])
            if puissance not in attributes["Puissance"]:
                attributes["Puissance"].append(puissance)
            
            # Utilise la référence comme SKU, sinon la puissance
            sku = reference or re.sub(r"[^A-Za-z0-9]+", "-", puissance).strip("-").upper()
            
            variations.append(
                HeatingInfoClass(
                    puissance=puissance,
                    price=price,
                    sku_hint=sku,
                    reference=reference,
                    marque=marque,
                    nom=nom,
                    hauteur_mm=hauteur,
                    largeur_mm=largeur,
                    epaisseur_mm=epaisseur,
                    poids_kg=poids,
                    disponibilite=disponibilite,
                )
            )
            logger.debug(f"Variation ajoutée: {puissance} - {reference} - {price}")
            
        except Exception as e:
            logger.debug(f"Erreur parsing .product-related: {e}")
            continue
    
    logger.info(f"Trouvé {len(variations)} variations")
    return attributes, variations


