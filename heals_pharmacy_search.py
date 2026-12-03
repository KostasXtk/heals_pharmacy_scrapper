import logging
import requests

logger = logging.getLogger(__name__)

SEARCH_URL = "https://search.findloom.com/unified-search-products"
DOMAIN_ID = "f795036f-34dc-41c4-a622-83e244700b90"
PAGE_SIZE = 100
TIMEOUT = 15


def _fetch_page(session, query, page):
    payload = {
        "domainId": DOMAIN_ID,
        "query": query,
        "page": page,
        "pageSize": PAGE_SIZE,
        "skipFacets": False,
        "skipRelaxed": False,
        "sortBy": "relevance",
        "mode": "committed",
    }
    try:
        resp = session.post(SEARCH_URL, json=payload, timeout=TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("search failed (query=%r, page=%d): %s", query, page, exc)
        return None

    if not isinstance(data, dict):
        logger.warning("unexpected response (query=%r, page=%d)", query, page)
        return None
    return data


def healspharmacy_search(barcode=None, keyword=None):
    query = barcode or keyword
    if not query:
        return []

    results = []
    seen = set()
    page = 1

    with requests.Session() as session:
        while True:
            data = _fetch_page(session, query, page)
            if data is None:
                break

            items = data.get("results") or []
            for product in items:
                link = product.get("link") if isinstance(product, dict) else None
                is_valid = isinstance(link, str) and link != ""
                is_new = link not in seen

                if is_valid and is_new:
                    seen.add(link)
                    results.append({"position": len(results) + 1, "link": link})

            if not items or not data.get("hasMore"):
                break
            page += 1

    return results


def main():
    print(healspharmacy_search(keyword="ναν οπτιπρο 5"))
    print(healspharmacy_search(barcode="7613033358678"))
    print(healspharmacy_search(keyword="Roche Posay "))




if __name__ == "__main__":
    main()