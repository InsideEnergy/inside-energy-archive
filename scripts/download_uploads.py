"""Download every /wp-content/uploads/ file listed in data/upload_urls.txt.

Files are saved under media/ mirroring their URL path, e.g.
media/wp-content/uploads/2015/03/photo.jpg. Already-downloaded files are skipped,
so this is safe to re-run. Failures are written to data/upload_failures.txt.
Usage: python3 scripts/download_uploads.py
"""
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "media"
UA = "InsideEnergyArchiver/1.0 (static archive migration)"


def fetch(url):
    path = urllib.parse.unquote(urllib.parse.urlparse(url).path).lstrip("/")
    out = DEST / path
    if out.exists() and out.stat().st_size > 0:
        return url, "skip", 0
    out.parent.mkdir(parents=True, exist_ok=True)
    quoted = urllib.parse.quote(urllib.parse.unquote(url), safe=":/%")
    for attempt in range(4):
        try:
            req = urllib.request.Request(quoted, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            tmp = out.with_name(out.name + ".part")
            tmp.write_bytes(data)
            tmp.rename(out)
            return url, "ok", len(data)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return url, "404", 0
            time.sleep(2 * (attempt + 1))
        except Exception:  # noqa: BLE001
            time.sleep(2 * (attempt + 1))
    return url, "fail", 0


def main():
    urls = (ROOT / "data" / "upload_urls.txt").read_text().split()
    failures, total, done = [], 0, 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for url, status, size in pool.map(fetch, urls):
            done += 1
            total += size
            if status in ("404", "fail"):
                failures.append(f"{status}\t{url}")
            if done % 500 == 0:
                print(f"{done}/{len(urls)} files, {total / 1e6:.0f} MB new, {len(failures)} failed", flush=True)
    (ROOT / "data" / "upload_failures.txt").write_text("\n".join(failures) + "\n")
    print(f"DONE {done} files, {total / 1e6:.0f} MB new, {len(failures)} failed/404")
    sys.exit(0)


if __name__ == "__main__":
    main()
