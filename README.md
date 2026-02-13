# Scrapping de Vitahabitat

## Description

Ce projet permet de scraper automatiquement un produit, comme un chauffage ou un sèche-serviette, du site Vitahabitat et de le préparer pour une importation en tant que produit WooCommerce.

Le script :

- **Scrape la fiche produit Vitahabitat**
- **Récupère :**
  - le nom
  - les images
  - les puissances disponibles
  - les prix réels par puissance
- **Génère une structure compatible WooCommerce :**
  - produit parent variable
  - variations avec le bon prix

## Technologies utilisées

- Python
- Playwright (pour le scraping)
- API REST WooCommerce v3
- Requests
- dotenv (pour récupérer les variables d'environnement)

## Installation

1. Créer un environnement virtuel :
```bash
python -m venv .venv
```

2. Activer l'environnement virtuel :
```bash
# Windows
.venv\Scripts\activate
```

3. Installer les dépendances :
```bash
pip install -r requirements.txt
```

4. Installer les navigateurs Playwright :
```bash
playwright install
```

## Utilisation

Configurer le .env en copiant .env.example et en le renommant .env

**Scraping simple :**

Exemples d'URL à tester:
 - https://www.vitahabitat.fr/radiateur-electrique/585848-radiateur-electrique-chaleur-douce-equateur-5-horizontal-thermor.html
 - https://www.vitahabitat.fr/690-radiateur-electrique

```bash
python main.py "URL_PRODUIT ou URL_CATALOGUE_PRODUIT"
```

**Import WooCommerce (si configuré) :**

```bash
python main.py "URL_PRODUIT ou URL_CATALOGUE_PRODUIT" --import-woo
```

## Important

**La partie import WooCommerce n'a pas pu être testée.**

En raison de problèmes d'installation de l'environnement WordPress en local sur ma machine, je n'ai pas pu vérifier et confirmer :
- la création réelle du produit variable
- la génération des attributs
- la création des variations via l'API WooCommerce

La logique d'import est néanmoins implémentée.
Si nécessaire, l'import peut être testé rapidement sur un environnement WordPress fonctionnel en configurant correctement dans le .env:

- `WC_BASE_URL`
- `WC_CONSUMER_KEY`
- `WC_CONSUMER_SECRET`
