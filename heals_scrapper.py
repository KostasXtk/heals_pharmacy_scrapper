import requests
from bs4 import BeautifulSoup
import re
from dataclasses import dataclass
import json
from urllib.parse import urlparse
from pprint import pprint
import pandas as pd
import os
import logging

logger = logging.getLogger(__name__)

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:141.0) Gecko/20100101 Firefox/141.0"})
TIMEOUT = 15

TEST_CASE_URLS = [
    "https://www.heals.gr/%CE%B3%CE%B9%CE%B1-%CF%84%CE%BF%CE%BD-%CE%B1%CE%BD%CF%84%CF%81%CE%B1/1.htm",
    "https://www.heals.gr/%CE%B3%CE%B7%CF%81%CE%B9%CE%B1%CF%84%CF%81%CE%B9%CE%BA%CE%B1-3%CE%B7-%CE%B7%CE%BB%CE%B9%CE%BA%CE%B9%CE%B1/%CF%83%CF%84%CE%BF%CE%BC%CE%B9%CE%B5%CF%83.htm",
    "https://www.heals.gr/%CE%BC%CE%B1%CE%BC%CE%B1-%CE%BA%CE%B1%CE%B9-%CF%80%CE%B1%CE%B9%CE%B4%CE%B9/"
]
TEST_SINGULAR_PRODUCT_URLS = [
    "https://www.heals.gr/vendors/cerave/cerave-moisturizing-cream-%CE%B5%CE%BD%CF%85%CE%B4%CE%B1%CF%84%CE%B9%CE%BA%CE%B7-%CE%BA%CF%81%CE%B5%CE%BC%CE%B1-454gr.htm",
    "https://www.heals.gr/vendors/la-roche-posay/la-roche-posay-effaclar-cleansing-foaming-gel-%CE%BA%CE%B1%CE%B8%CE%B1%CF%81%CE%B9%CF%83%CE%BC%CE%BF%CF%85-%CF%80%CF%81%CE%BF%CF%83%CF%89%CF%80%CE%BF%CF%85-%CE%B3%CE%B9%CE%B1-%CE%B4%CE%B5%CF%81%CE%BC%CE%B1-%CE%BC%CE%B5-%CF%84%CE%B1%CF%83%CE%B7-%CE%B1%CE%BA%CE%BC%CE%B7%CF%83-400ml.htm",
    "https://www.heals.gr/vendors/nan/nestle-nan-optipro-5-400gr.htm"
]


@dataclass
class HealsPharmacyProduct:
    link: str
    title: str
    price: float
    barcode: str
    position: int
    retailer: str
    cat_depth: int
    cat_url: str
    cat_name: str | None = None


def fetch(url, *, method="GET", **kwargs):
    try:
        resp = SESSION.request(method, url, timeout=TIMEOUT, **kwargs)
        resp.raise_for_status()
        return resp
    except requests.RequestException as e:
        logger.error("request failed (url=%s): %s", url, e)
        return None


def get_max_pages(soup):
    max_page_number = soup.find_all("li", class_="page-item")
    if not max_page_number:
        return 1
    return int(max_page_number[-1].find("a").get("data-ci-pagination-page"))


def build_page_url(cat_link, page):
    if page == 1:
        return cat_link
    base = re.sub(r"(?:/\d+)?\.htm$", "", cat_link)
    return f"{base}/{page}.htm"


def get_depth_range(cat_link):
    """
    Returns (min_depth, max_depth) for a category URL.

    baseurl/cat1/cat2 -> base = -1 (unusable on purpose), cat1 = 0, cat2 = 1 etc.
    baseurl/vendors/cat1/cat2 -> vendors = -1 (unusable on purpose), cat1 = 0, cat2 = 1 etc.
    """
    segments = [s for s in urlparse(cat_link).path.split("/") if s]

    # "vendors" sits at -1 together with the base, so drop it
    if segments and segments[0] == "vendors":
        segments = segments[1:]

    if not segments:  # base url or just /vendors
        return None

    return 0, len(segments) - 1


def truncate_cat_link(cat_link, cat_depth):
    parsed = urlparse(cat_link)
    segments = [s for s in parsed.path.split("/") if s]

    prefix = 1 if segments and segments[0] == "vendors" else 0
    kept = segments[: prefix + cat_depth + 1]

    return parsed._replace(path="/" + "/".join(kept), query="", fragment="").geturl()


def healspharmacy_category(cat_depth, cat_link):
    depth_range = get_depth_range(cat_link)
    if depth_range is None:
        logger.warning("no category segments in url: %s", cat_link)
        return []
    min_depth, max_depth = depth_range

    if cat_depth is not None:
        if not (min_depth <= cat_depth <= max_depth):
            logger.warning("invalid depth %s for %s, try inside the range of %s", cat_depth, cat_link, depth_range)
            return []
        cat_link = truncate_cat_link(cat_link, cat_depth)
    else:
        cat_depth = max_depth  # no depth given

    resp = fetch(cat_link)
    if resp is None:
        logger.error("category page could not be fetched: %s", cat_link)
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    max_pages = get_max_pages(soup)
    cat_title = soup.title.get_text(strip=True) if soup.title else ""
    cat_title = re.sub(r'(?:[\s\-–—|]*Heals(?:\.gr)?)+$', '', cat_title)

    if max_pages > 1:  # we need to make sure that edge case is handled
        urls = [build_page_url(cat_link, page) for page in range(1, max_pages + 1)]
    else:
        urls = [cat_link]

    products = []
    seen_barcodes = set()

    for url in urls:
        if url == cat_link:
            page_soup = soup  # already fetched
        else:
            r = fetch(url)
            if r is None:
                logger.warning("skipping page, fetch failed: %s", url)
                continue
            page_soup = BeautifulSoup(r.text, "lxml")

        for script in page_soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.get_text())
            except json.JSONDecodeError as e:
                logger.warning("invalid ld+json on %s: %s", url, e)
                continue
            if isinstance(data, dict) and data.get("@type") == "ItemList":
                for list_item in data["itemListElement"]:
                    item = list_item["item"]
                    barcode = item["sku"]
                    if barcode in seen_barcodes:
                        logger.info("duplicate barcode %s (%s)", barcode, item["name"])
                        continue

                    product = HealsPharmacyProduct(
                        link=item["url"],
                        title=item["name"],
                        price=float(item["offers"]["lowPrice"]),
                        barcode=barcode,
                        position=list_item["position"],
                        retailer=item["brand"]["name"],
                        cat_depth=cat_depth,
                        cat_url=cat_link,
                        cat_name=cat_title
                    )
                    products.append(product)
                    seen_barcodes.add(barcode)

                    if len(seen_barcodes) >= 2000:
                        logger.warning("product cap of 2000 reached for %s", cat_link)
                        return products

    if not products:
        logger.warning("no products extracted from %s", cat_link)
    return products


def healspharmacy_product(product_link, single_product):
    if not single_product:
        logger.warning("single_product is False, nothing to do (%s)", product_link)
        return None
    resp = fetch(product_link)
    if resp is None:
        logger.error("product request failed: %s", product_link)
        return {"error": "request_failed"}
    if resp.status_code in (404, 410):
        logger.warning("product unavailable (%s): %s", resp.status_code, product_link)
        return {"error": "product_unavailable"}
    if not 200 <= resp.status_code < 300:
        logger.error("unexpected status %s: %s", resp.status_code, product_link)
        return {"error": "request_failed"}

    soup = BeautifulSoup(resp.text, "lxml")
    images_urls = []

    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except json.JSONDecodeError as e:
            logger.warning("invalid ld+json on %s: %s", product_link, e)
            continue

        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "Product":
                img = item.get("image", [])
                images_urls = [img] if isinstance(img, str) else img

    # there are 2 desc parts split on the BARCODE keyword:
    # [0] is the actual description, [1] is the value of the BARCODE
    tab = soup.select_one("div#tab-1.col-12.tab-content.current")
    if not tab:
        logger.warning("description tab not found: %s", product_link)
    description_parts = (tab.text if tab else "").split('BARCODE')

    title = soup.title.get_text(strip=True) if soup.title else ""
    title = re.sub(r'(?:\s*[-|]\s*Heals(?:\.gr)?)+$', '', title)

    gallery = soup.find("adv-product-gallery")
    sku = gallery.get(":product-id") if gallery else None
    if not sku:
        logger.warning("sku not found: %s", product_link)

    price = soup.select_one(
        "div.d-flex.w-100.justify-content-between.p-page-product-price "
        "span[itemprop='price']"
    )

    description = " ".join(description_parts[0].split())
    barcode = description_parts[1].strip() if len(description_parts) > 1 else ""
    if not barcode:
        logger.warning("barcode not found: %s", product_link)

    product_dict = {
        "title": title or None,
        "description": description or None,
        "barcode": barcode or None,
        "sku-product_id": sku or None,
        "price": (price.get_text(strip=True) or None) if price else None,
        "imageUrls": images_urls,
        "productAvailable": not soup.select_one("span.prod-unavailable")
    }
    return product_dict


def run_category():
    products = healspharmacy_category(None, TEST_CASE_URLS[0])  # adjust cat_depth accordingly
    if not products:
        print("No products found.")
        return

    os.makedirs("./category-df", exist_ok=True)
    category_df = pd.DataFrame(products)
    category_df.to_csv("./category-df/category_df.csv", index=False)
    category_df.to_excel("./category-df/category_df.xlsx", index=False)
    print(f"{len(category_df)} products saved")


def run_product():
    product = healspharmacy_product(TEST_SINGULAR_PRODUCT_URLS[0], True)

    if product is None:
        print("single_product was False, nothing to do.")
        return
    if "error" in product:
        print(f"Failed: {product['error']}")  # request_failed vs product_unavailable
        return

    print(json.dumps(product, ensure_ascii=False, indent=2))

    os.makedirs("./product-out", exist_ok=True)
    pd.DataFrame([product]).to_csv("./product-out/product.csv", index=False, encoding="utf-8-sig")
    with open("./product-out/product.json", "w", encoding="utf-8") as f:
        json.dump(product, f, ensure_ascii=False, indent=2)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    choice = input("Run products (category) or product (single)? [products/product]: ").strip().lower()

    if choice == "products":
        run_category()
    elif choice == "product":
        run_product()
    else:
        print("Type 'products' or 'product'.")


if __name__ == "__main__":
    main()