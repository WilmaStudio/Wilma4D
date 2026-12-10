#!/usr/bin/env bash
# Build the installable Blender extension zip (manifest at the zip root).
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' wilma4d/blender_manifest.toml)
mkdir -p dist
rm -f "dist/wilma4d-${VERSION}.zip"
(cd wilma4d && find . -name '__pycache__' -prune -o -type f -print | sed 's|^\./||' | zip -q "../dist/wilma4d-${VERSION}.zip" -@)
echo "dist/wilma4d-${VERSION}.zip"
