#!/usr/bin/env bash
# DESTRUCTIVE: wipes the GitHub repo (all history, tags and releases) and publishes this folder as a fresh start.
#   export GITHUB_TOKEN=...      # token with Contents + (release) write access on the repo
#   tools/reset_and_publish.sh
set -euo pipefail
: "${GITHUB_TOKEN:?set GITHUB_TOKEN first (never commit it)}"
REPO="WilmaStudio/Wilma4D"
API="https://api.github.com/repos/${REPO}"
H=(-H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github+json")
cd "$(dirname "$0")/.."

read -r -p "This DELETES all history, tags and releases of ${REPO}. Type YES to continue: " ok
[ "$ok" = "YES" ] || { echo "aborted"; exit 1; }

echo "Deleting releases..."
for id in $(curl -fsS "${H[@]}" "$API/releases?per_page=100" | python3 -c 'import sys,json; [print(r["id"]) for r in json.load(sys.stdin)]'); do
  curl -fsS -X DELETE "${H[@]}" "$API/releases/$id" >/dev/null
done
echo "Deleting tags..."
for ref in $(curl -fsS "${H[@]}" "$API/git/matching-refs/tags" | python3 -c 'import sys,json; [print(r["ref"]) for r in json.load(sys.stdin)]'); do
  curl -fsS -X DELETE "${H[@]}" "$API/git/${ref}" >/dev/null
done

echo "Publishing fresh history..."
rm -rf .git
FORCE_PUSH=1 tools/publish.sh
