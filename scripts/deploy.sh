#!/bin/sh
# Publish site/ to the gh-pages branch (GitHub Pages serves that branch).
# Run from the repository root after building: scripts/build.py --all && npx -y pagefind --site site
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WT="$ROOT/.deploy"
cd "$ROOT"
[ -f site/index.html ] || { echo "site/ is not built"; exit 1; }

if [ ! -d "$WT" ]; then
  if git ls-remote --exit-code --heads origin gh-pages >/dev/null 2>&1; then
    git fetch origin gh-pages
    git worktree add "$WT" gh-pages
  else
    git worktree add --orphan -b gh-pages "$WT"
  fi
fi

# Mirror site/ into the worktree (keep .git), then commit and push.
rsync -a --delete --exclude .git "$ROOT/site/" "$WT/"
[ -f "$ROOT/CNAME" ] && cp "$ROOT/CNAME" "$WT/CNAME"
cd "$WT"
git add -A
if git diff --cached --quiet; then
  echo "No changes to publish."
else
  git commit -q -m "Publish site $(date +%Y-%m-%d)"
fi
git push origin gh-pages
