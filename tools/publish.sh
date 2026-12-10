#!/usr/bin/env bash
# Push the repository and create a GitHub release with the zip attached.
#   export GITHUB_TOKEN=...   (a fine-grained token with Contents: read/write on this repo)
#   tools/publish.sh
set -euo pipefail
: "${GITHUB_TOKEN:?set GITHUB_TOKEN first (never commit it)}"
REPO="WilmaStudio/Wilma4D"
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' wilma4d/blender_manifest.toml)
TAG="v${VERSION}"

python3 tests/run_all.py                      # never publish a failing build
ZIP=$(tools/build_zip.sh)

[ -d .git ] || git init -b main
git add -A
git -c user.name="Wilma Studio" -c user.email="noreply@wilmastudio.co" commit -m "Wilma4D ${VERSION}" || true
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/${REPO}.git"
AUTH="Authorization: Basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)"
git -c http.extraHeader="$AUTH" push ${FORCE_PUSH:+--force} -u origin main
git tag -f "$TAG"
git -c http.extraHeader="$AUTH" push -f origin "$TAG"

API="https://api.github.com/repos/${REPO}"
NOTES=$(python3 - "$VERSION" <<'PY'
import re, sys
v = sys.argv[1]; t = open("CHANGELOG.md").read()
m = re.search(r"## %s\n(.*?)(?=\n## |\Z)" % re.escape(v), t, re.S)
import json; print(json.dumps(m.group(1).strip() if m else f"Wilma4D {v}"))
PY
)
RESP=$(curl -fsS -X POST -H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github+json" \
  "$API/releases" -d "{\"tag_name\":\"$TAG\",\"name\":\"Wilma4D $VERSION\",\"body\":$NOTES}")
UPLOAD=$(printf '%s' "$RESP" | python3 -c 'import sys,json; print(json.load(sys.stdin)["upload_url"].split("{")[0])')
curl -fsS -X POST -H "Authorization: Bearer $GITHUB_TOKEN" -H "Content-Type: application/zip" \
  --data-binary @"$ZIP" "$UPLOAD?name=$(basename "$ZIP")" >/dev/null
echo "Released $TAG with $(basename "$ZIP")"
