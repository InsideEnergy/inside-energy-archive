"""Back up all public WordPress content from insideenergy.org via the REST API.

Writes one JSON file per content type into data/wp/. Safe to re-run.
Usage: python3 scripts/fetch_wp.py
"""
import json
import time
import urllib.request
from pathlib import Path

BASE = "https://insideenergy.org/wp-json/wp/v2"
OUT = Path(__file__).resolve().parent.parent / "data" / "wp"
UA = "InsideEnergyArchiver/1.0 (static archive migration)"
TYPES = ["posts", "pages", "media", "categories", "tags", "users"]


def get(url):
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r), int(r.headers.get("X-WP-TotalPages", 1))
        except Exception as e:  # noqa: BLE001
            print(f"  retry {attempt + 1} for {url}: {e}")
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"failed: {url}")


def fetch_all(kind):
    items, page, pages = [], 1, 1
    while page <= pages:
        data, pages = get(f"{BASE}/{kind}?per_page=100&page={page}&orderby=id&order=asc")
        items.extend(data)
        print(f"{kind}: page {page}/{pages} ({len(items)} items)")
        page += 1
        time.sleep(0.5)
    return items


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for kind in TYPES:
        items = fetch_all(kind)
        (OUT / f"{kind}.json").write_text(json.dumps(items, indent=1, ensure_ascii=False))
        print(f"saved {len(items)} {kind}")


if __name__ == "__main__":
    main()
