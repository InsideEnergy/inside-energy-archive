# Inside Energy archive

A static archive of [Inside Energy](https://insideenergy.org), a public media collaboration that reported on
America's energy issues from 2014 to 2018. It replaces the original WordPress site. Every story keeps its original URL.

## How it works

| Step | Command | What it does |
|---|---|---|
| 1. Back up content | `python3 scripts/fetch_wp.py` | Saves posts, pages, media metadata, categories, tags and authors from the WordPress REST API into `data/wp/` |
| 2. Back up images | `python3 scripts/download_uploads.py` | Downloads every `/wp-content/uploads/` file listed in `data/upload_urls.txt` into `media/` (about 3.7 GB, not in git) |
| 3. Build | `python3 scripts/build.py --all` | Writes the static site into `docs/`, with oversized images shrunk into `media_web/` |
| 4. Search | `npx -y pagefind --site docs` | Builds the search index in `docs/pagefind/` |
| 5. Preview | `cd docs && python3 -m http.server 8765` | Then open http://localhost:8765/ |
| 6. Publish | Commit and push `main` (e.g. in GitHub Desktop) | GitHub Pages serves the `docs/` folder of `main` |

Once the WordPress site is gone, steps 1–2 can't be re-run. `data/wp/` and the `media/` backup are the source of truth.
Series (`data/wp/series.json`) were scraped from the live sitemap because the REST API didn't expose them.

## Notes

- `rawgit.com` links are rewritten to `raw.githubusercontent.com` (rawgit shut down in 2019).
- Navis slideshows (images loaded by JavaScript) are shown as stacked images.
- SoundCloud embeds are kept as they were. Phase two moves the audio to the Internet Archive.
