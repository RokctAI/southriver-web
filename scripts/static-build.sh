#!/usr/bin/env bash
# Copyright (c) 2026 ROKCT INTELLIGENCE (PTY) LTD
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, version 3.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
# Build this site as plain files, one copy per language (out/en, out/af).
# No Node server is needed to serve the result: the web server picks the copy
# from the rk-lang cookie (English when unset). The admin and manager screens
# and their server actions need a server, so a static build leaves them out;
# public pages render from the site's bundled local data.
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/compose.sh
# The page reads data/ through lib/site-data/generated.ts. `npx next build` below skips the
# npm prebuild that writes it, so without this the export shows the bare backend-mode shell.
node lib/site-data/generate.mjs
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# A throwaway copy, so the composed tree in the repo is never changed.
tar --exclude=./node_modules --exclude=./.git --exclude=./.next --exclude=./out -cf - . | tar -xf - -C "$work"
cp -al node_modules "$work/node_modules"
python3 scripts/static_prepare.py "$work"
rm -rf out
for lang in en af; do
  (cd "$work" && rm -rf .next out && SITE_LOCALE=$lang npx next build)
  mkdir -p out && mv "$work/out" "out/$lang"
done
echo "static site in out/en and out/af"
