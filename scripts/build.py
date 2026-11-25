"""Build the static Inside Energy archive from the WordPress backup in data/wp/.

Every post is written to the same URL path it had on WordPress
(e.g. /2015/09/23/some-slug/index.html) so incoming links keep working.

Usage:
  python3 scripts/build.py --ids 2404,13389   # build a subset (test run)
  python3 scripts/build.py --all              # build everything
Then run Pagefind to add search:  npx -y pagefind --site docs
"""
import argparse
import html
import json
import re
import shutil
import subprocess
import urllib.parse
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "wp"
MEDIA = ROOT / "media"
MEDIA_WEB = ROOT / "media_web"  # cache of web-sized copies of oversized images
WEB_MAX_BYTES = 150_000
WEB_MAX_PX = 2000
WEB_JPEG_QUALITY = 80
SITE = ROOT / "docs"  # GitHub Pages serves main branch /docs
TEMPLATES = ROOT / "templates"

SITE_HOST = re.compile(r"(?:https?:)?//(?:www\.)?insideenergy\.org(?=[/\"'\s?#]|$)")
RAWGIT = re.compile(r"https?://(?:cdn\.)?rawgit\.com/([^/\s\"']+)/([^/\s\"']+)/([^/\s\"']+)/")
# Root-relative only (after rewrite()), so other sites' /wp-content/ links are ignored.
PER_PAGE = 50
IFRAME_STUB = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Inside Energy</title>
<style>body{margin:0;padding:12px;font:15px/1.4 -apple-system,Helvetica,Arial,sans-serif}a{color:#b5470f}</style></head>
<body><a href="https://insideenergy.org/" target="_top">Read Inside Energy's stories (2014–2018) &rarr;</a></body></html>"""
UPLOAD_REF = re.compile(r"(?<=[\"'\s,(])/wp-content/uploads/[^\"'\s)<>?#,]+")


def load(name):
    return json.loads((DATA / f"{name}.json").read_text())


def url_path(link):
    """'https://insideenergy.org/2015/09/23/slug/' -> '/2015/09/23/slug/'"""
    return urllib.parse.urlparse(link).path or "/"


def nice_date(iso):
    d = datetime.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


def rewrite(content):
    """Make links to the old site root-relative and repair dead third-party hosts."""
    content = SITE_HOST.sub("", content)
    # rawgit.com shut down in 2019; the same files are still on GitHub.
    content = RAWGIT.sub(r"https://raw.githubusercontent.com/\1/\2/\3/", content)
    # Navis slideshows (Largo plugin) load images via JavaScript from data-lazy;
    # without that script, give them a real src and show the slides stacked.
    content = content.replace("<img data-lazy=", '<img loading="lazy" src=')
    content = re.sub(r'<p class="permalink"><a [^>]*class="slide-permalink"[^>]*>.*?</a></p>', "", content)
    return content


class Archive:
    def __init__(self):
        self.posts = sorted(load("posts"), key=lambda p: p["date"], reverse=True)
        self.pages = load("pages")
        self.media = {m["id"]: m for m in load("media")}
        self.users = {u["id"]: u for u in load("users")}
        self.cats = {c["id"]: c for c in load("categories")}
        self.tags = {t["id"]: t for t in load("tags")}
        # Series aren't in the REST API; data/wp/series.json was scraped from the live sitemap,
        # and each post's class_list carries "series-<slug>".
        self.series = {s["slug"]: s for s in load("series")}
        self.layout = (TEMPLATES / "layout.html").read_text()
        self.uploads = set()

    # ---------- rendering helpers ----------
    def page(self, title, body, description="", body_attr=""):
        out = self.layout
        for key, val in {
            "{{title}}": html.escape(html.unescape(re.sub("<[^>]+>", "", title))),
            "{{description}}": html.escape(description),
            "{{body}}": body,
            "{{body_attr}}": body_attr,
            "{{year}}": str(datetime.now().year),
        }.items():
            out = out.replace(key, val)
        return out

    def write(self, path, doc):
        target = SITE / path.strip("/") / "index.html" if not path.endswith(".html") else SITE / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(doc)
        self.uploads.update(UPLOAD_REF.findall(doc))

    def author(self, post):
        u = self.users.get(post["author"])
        if not u:
            return ""
        return f'<a href="{url_path(u["link"])}">{html.escape(u["name"])}</a>'

    def hero(self, post, content):
        m = self.media.get(post.get("featured_media"))
        if not m or m.get("media_type") != "image":
            return ""
        stem = Path(m["source_url"]).stem
        if stem in content:  # the featured image already appears in the story
            return ""
        sizes = (m.get("media_details") or {}).get("sizes") or {}
        best = sizes.get("full") or {}
        for name in ("large", "rect_thumb"):
            if name in sizes:
                best = sizes[name]
                break
        src = rewrite(best.get("source_url") or m["source_url"])
        cap = m["caption"]["rendered"].strip()
        alt = html.escape(m.get("alt_text") or "")
        figcap = f"<figcaption>{rewrite(cap)}</figcaption>" if cap else ""
        return f'<figure class="hero"><img src="{src}" alt="{alt}">{figcap}</figure>'

    def term_links(self, ids, table):
        links = []
        for i in ids:
            t = table.get(i)
            if t and t["slug"] != "uncategorized":
                links.append(f'<a href="{url_path(t["link"])}">{html.escape(html.unescape(t["name"]))}</a>')
        return links

    def summary(self, post):
        return (
            f'<li class="summary"><h2><a href="{url_path(post["link"])}">{post["title"]["rendered"]}</a></h2>'
            f'<p class="meta">{self.author(post)} · <time datetime="{post["date"]}">{nice_date(post["date"])}</time></p>'
            f'{rewrite(post["excerpt"]["rendered"])}</li>'
        )

    # ---------- page types ----------
    def build_post(self, post):
        content = rewrite(post["content"]["rendered"])
        cats = self.term_links(post["categories"], self.cats)
        tags = self.term_links(post["tags"], self.tags)
        kicker = f'<p class="kicker" data-pagefind-ignore>{cats[0]}</p>' if cats else ""
        # Make categories a search filter (checkboxes) and tags plain searchable text.
        cat_filters = [c.replace("<a ", '<a data-pagefind-filter="Category" ', 1) for c in cats]
        footer = ""
        if cats:
            footer += f'<p><strong>Filed under:</strong> {", ".join(cat_filters)}</p>'
        if tags:
            footer += f'<p data-pagefind-weight="2"><strong>Tags:</strong> {", ".join(tags)}</p>'
        desc = html.unescape(re.sub("<[^>]+>", "", post["excerpt"]["rendered"])).strip()[:300]
        body = f"""
<article class="post" data-pagefind-body>
  <header>
    {kicker}
    <h1>{post["title"]["rendered"]}</h1>
    <p class="meta">By <span data-pagefind-filter="Author" data-pagefind-weight="5">{self.author(post)}</span> ·
      <time datetime="{post["date"]}">{nice_date(post["date"])}</time></p>
  </header>
  {self.hero(post, content)}
  <div class="entry">{content}</div>
  <footer class="terms">{footer}</footer>
</article>"""
        self.write(url_path(post["link"]), self.page(post["title"]["rendered"], body, desc))

    def build_listing(self, path, heading, posts, intro="", title=None, per_page=PER_PAGE):
        """Write a list of stories, split WordPress-style into path, path/page/2/, ..."""
        chunks = [posts[i:i + per_page] for i in range(0, len(posts), per_page)] or [[]]
        base = path.rstrip("/") + "/"
        def page_url(n):
            return base if n == 1 else f"{base}page/{n}/"
        for n, chunk in enumerate(chunks, 1):
            items = "\n".join(self.summary(p) for p in chunk)
            nav = ""
            if len(chunks) > 1:
                prev = f'<a href="{page_url(n - 1)}">← Newer stories</a>' if n > 1 else "<span></span>"
                nxt = f'<a href="{page_url(n + 1)}">Older stories →</a>' if n < len(chunks) else "<span></span>"
                nav = f'<nav class="pager">{prev}<span>Page {n} of {len(chunks)}</span>{nxt}</nav>'
            h1 = f'<h1 class="listing-title">{heading}</h1>' if heading else ""
            body = f'{h1}{intro if n == 1 else ""}<ul class="listing">{items}</ul>{nav}'
            self.write(page_url(n), self.page(title or heading, body))

    def build_static_page(self, pg):
        content = rewrite(pg["content"]["rendered"])
        # The old contact form needed WordPress to send mail; drop it.
        content = re.sub(r"<p>You can also contact us with this form:</p>.*", "", content, flags=re.S)
        body = f"""<article class="post" data-pagefind-body>
  <header><h1>{pg["title"]["rendered"]}</h1></header>
  <div class="entry">{content}</div>
</article>"""
        self.write(url_path(pg["link"]), self.page(pg["title"]["rendered"], body))

    def build_taxonomies(self, posts):
        groups = {}
        for p in posts:
            u = self.users.get(p["author"])
            if u:
                groups.setdefault(url_path(u["link"]), [u["name"], []])[1].append(p)
            for i in p["categories"]:
                if i in self.cats:
                    groups.setdefault(url_path(self.cats[i]["link"]), [self.cats[i]["name"], []])[1].append(p)
            for i in p["tags"]:
                if i in self.tags:
                    groups.setdefault(url_path(self.tags[i]["link"]), [self.tags[i]["name"], []])[1].append(p)
            for cls in p.get("class_list", []):
                slug = cls[len("series-"):] if cls.startswith("series-") else None
                if slug in self.series:
                    s = self.series[slug]
                    groups.setdefault(url_path(s["link"]), [s["name"], [], s["description"]])[1].append(p)
        for path, (name, ps, *desc) in groups.items():
            intro = f'<div class="intro">{rewrite(desc[0])}</div>' if desc and desc[0] else ""
            self.build_listing(path, html.escape(html.unescape(name)), ps, intro=intro)
        return len(groups)

    def build_home(self, posts):
        intro = """<div class="intro">
<p><em>Inside Energy</em> was a public media collaboration that reported on America's energy issues
from 2014 to 2018. This is a permanent archive of its stories. Note: Some embedded audio and
interactive elements may no longer be working, but we have preserved their locations within
articles as we work to build out this archive.</p></div>"""
        self.build_listing("/", "", posts, intro=intro, title="Inside Energy archive")

    def build_search(self):
        body = """<h1 class="listing-title">Search the archive</h1>
<link href="/pagefind/pagefind-ui.css" rel="stylesheet">
<div id="search"></div>
<script src="/pagefind/pagefind-ui.js"></script>
<script>window.addEventListener('DOMContentLoaded',()=>{new PagefindUI({element:'#search',showSubResults:true,showImages:false});
const q=new URLSearchParams(location.search).get('q');if(q){const i=document.querySelector('#search input');i.value=q;i.dispatchEvent(new Event('input'));}});</script>"""
        self.write("/search/", self.page("Search", body))
        body404 = """<h1 class="listing-title">Page not found</h1>
<p>This page isn't in the Inside Energy archive. Try <a href="/search/">searching</a> or the <a href="/">list of stories</a>.</p>"""
        self.write("/404.html", self.page("Page not found", body404))

    def copy_assets(self):
        shutil.copytree(TEMPLATES / "assets", SITE / "assets", dirs_exist_ok=True)
        missing = []
        for ref in sorted(self.uploads):
            rel = urllib.parse.unquote(ref).lstrip("/")
            src, dst = MEDIA / rel, SITE / rel
            if src.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                if not dst.exists():
                    shutil.copy2(web_version(src, rel), dst)
            else:
                missing.append(ref)
        return missing


def web_version(src, rel):
    """Return a web-sized copy of an oversized JPEG/PNG (cached in media_web/), else src.

    Keeps the same filename and format so URLs don't change. Originals in media/ are untouched.
    """
    if src.suffix.lower() not in (".jpg", ".jpeg", ".png") or src.stat().st_size <= WEB_MAX_BYTES:
        return src
    out = MEDIA_WEB / rel
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    info = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(src)],
                          capture_output=True, text=True).stdout
    dims = [int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", info)]
    cmd = ["sips"]
    if dims and max(dims) > WEB_MAX_PX:
        cmd += ["-Z", str(WEB_MAX_PX)]
    if src.suffix.lower() in (".jpg", ".jpeg"):
        cmd += ["-s", "formatOptions", str(WEB_JPEG_QUALITY)]
    tmp = out.with_name("tmp-" + out.name)
    r = subprocess.run(cmd + [str(src), "--out", str(tmp)], capture_output=True, text=True)
    if r.returncode == 0 and tmp.exists() and src.suffix.lower() == ".png" and shutil.which("pngquant"):
        # Lossy palette compression; visually near-identical for charts and screenshots.
        subprocess.run(["pngquant", "--force", "--skip-if-larger", "--quality", "65-90",
                        "--output", str(tmp), str(tmp)], capture_output=True)
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size >= src.stat().st_size:
        tmp.unlink(missing_ok=True)
        shutil.copy2(src, out)  # optimizing didn't help; cache the original
    else:
        tmp.rename(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", help="comma-separated post IDs to build")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()

    a = Archive()
    posts = a.posts
    if args.ids and not args.all:
        wanted = {int(i) for i in args.ids.split(",")}
        posts = [p for p in a.posts if p["id"] in wanted]

    if SITE.exists():
        shutil.rmtree(SITE)
    for p in posts:
        a.build_post(p)
    n_pages = 0
    for pg in a.pages:
        if pg["content"]["rendered"].strip():
            a.build_static_page(pg)
            n_pages += 1
        else:  # partner-station widget pages (iframe-*): leave a pointer to the archive
            a.write(url_path(pg["link"]), IFRAME_STUB)
    print(f"built {n_pages} site pages")
    n_tax = a.build_taxonomies(posts)
    a.build_home(posts)
    a.build_search()
    (SITE / ".nojekyll").write_text("")
    # GitHub Pages custom domain. Keep this in sync with Settings -> Pages -> Custom domain,
    # or a rebuild would remove the domain.
    if (ROOT / "CNAME").exists():
        shutil.copy2(ROOT / "CNAME", SITE / "CNAME")
    missing = a.copy_assets()
    print(f"built {len(posts)} posts, {n_tax} author/category/tag pages")
    print(f"copied {len(a.uploads) - len(missing)} upload files; {len(missing)} not yet downloaded")
    if missing:
        (ROOT / "data" / "build_missing_uploads.txt").write_text("\n".join(missing) + "\n")


if __name__ == "__main__":
    main()
