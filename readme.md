# Heals Pharmacy Crawler

Python tools for extracting product data from [heals.gr](https://www.heals.gr).

## Setup

Requires Python 3.10+.

```bash
pip install requests beautifulsoup4 lxml pandas openpyxl
```

## Files

### `heals_scrapper.py`

```bash
python heals_scrapper.py   # choose: products | product
```

- `healspharmacy_category(cat_depth, cat_link)` scrapes all pages of a category (max 2000 products, deduped by barcode). Saves to `./category-df/category_df.csv` and `.xlsx`.
- `healspharmacy_product(product_link, single_product)` returns title, description, barcode, sku, price, image URLs and availability, or `{"error": ...}`. Saves to `./product-out/product.csv` and `.json`.

Change the URLs in `run_category()` / `run_product()` to scrape something else.

### `heals_pharmacy_search.py`

```python
from heals_pharmacy_search import healspharmacy_search

healspharmacy_search(barcode="7613033358678")
healspharmacy_search(keyword="ναν οπτιπρο 5")
# -> [{"position": 1, "link": "https://www.heals.gr/..."}, ...]
```

If both arguments are given, `barcode` is used.