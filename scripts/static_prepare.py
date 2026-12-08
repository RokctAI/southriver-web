#!/usr/bin/env python3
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
"""Turn a throwaway copy of the composed site into one `next build` can export
as plain files (called by scripts/static-build.sh; never run on the repo).

- next.config.mjs: output "export" when SITE_LOCALE is set.
- i18n: the build's language comes from SITE_LOCALE, not the request cookie.
- session: no visitor session at build time (public pages render as a guest).
- admin, manager and server actions need a server: left out.
- route handlers and metadata routes: rendered once at build time.
- /legal/[id]: one page per legal document in the local data.
"""
import re
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1])
app = root / "app"


def edit(path, old, new, count=1):
    t = path.read_text()
    if old not in t:
        raise SystemExit(f"static_prepare: {path}: expected text not found: {old[:60]!r}")
    path.write_text(t.replace(old, new, count))


edit(root / "next.config.mjs", "const nextConfig = {",
     'const nextConfig = {\n  output: "export",\n  trailingSlash: true,\n  images: { unoptimized: true },\n  // admin-only components stay on disk with their actions removed; the\n  // normal (server) build type-checks them.\n  typescript: { ignoreBuildErrors: true },')

srv = app / "lib/i18n/server.ts"
t = srv.read_text()
t = t.replace("(globalThis as Record<string, unknown>).__rokctLocaleResolver = (): Locale => {",
              "(globalThis as Record<string, unknown>).__rokctLocaleResolver = (): Locale => {\n"
              "  if (process.env.SITE_LOCALE) return normalizeLocale(process.env.SITE_LOCALE);", 1)
t = t.replace("export async function getRequestLocale(): Promise<Locale> {",
              "export async function getRequestLocale(): Promise<Locale> {\n"
              "  if (process.env.SITE_LOCALE) return normalizeLocale(process.env.SITE_LOCALE);", 1)
srv.write_text(t)

edit(app / "services/base/session.ts",
     "export async function getPlatformSession(): Promise<PlatformSession | null> {",
     "export async function getPlatformSession(): Promise<PlatformSession | null> {\n"
     "  if (process.env.SITE_LOCALE) return null;")

for d in ("admin", "manager"):
    shutil.rmtree(app / d, ignore_errors=True)
# Public reads stay (they fall back to local data when the backend is down) but
# run at build time or in the browser instead of as server actions; every
# other action belongs to the admin screens and is left out.
KEEP = {"base/landing.ts", "base/legal.ts", "base/network-sites.ts", "base/status.ts", "corporate/legal.ts"}
for f in list((app / "actions").rglob("*.ts")):
    rel = f.relative_to(app / "actions").as_posix()
    if rel not in KEEP:
        f.unlink()
        continue
    f.write_text(re.sub(r"^\s*['\"]use server['\"];?\s*$", "", f.read_text(), count=1, flags=re.M))

METADATA = {"robots.ts", "sitemap.ts", "manifest.ts", "opengraph-image.tsx", "twitter-image.tsx",
            "icon.tsx", "apple-icon.tsx"}
for f in app.rglob("*.ts*"):
    if not (f.name.startswith("route.") or f.name in METADATA or f.name == "page.tsx"):
        continue
    t = f.read_text()
    t2 = re.sub(r'^export const (dynamic|revalidate) = [^;]+;\n', "", t, flags=re.M)
    t2 = re.sub(r'^export const runtime = [^;]+;\n', "", t2, flags=re.M)
    if f.name != "page.tsx" or t2 != t:
        # first top-level import block ends before the first export: put it there
        m = re.search(r"^export ", t2, flags=re.M)
        if m:
            t2 = t2[:m.start()] + 'export const dynamic = "force-static";\n' + t2[m.start():]
    # no query string at build time: the defaults the route uses without one
    t2 = re.sub(r"\b(\w+)\.nextUrl\.searchParams\b", "new URLSearchParams()", t2)
    t2 = re.sub(r"\brequest\.headers\b", "new Headers()", t2)
    t2 = re.sub(r"\brequest\.url\b", "(process.env.NEXT_PUBLIC_SITE_URL || \"http://localhost\")", t2)
    f.write_text(t2)

legal = app / "legal/[id]/page.tsx"
if legal.exists():
    edit(legal, "interface LegalDocPageProps {",
         "export async function generateStaticParams() {\n"
         "  const ids = (await loadLegalIndex()).map((d) => ({ id: d.name }));\n"
         "  // export needs at least one path; an unknown id renders the not-found page\n"
         "  return ids.length ? ids : [{ id: \"none\" }];\n"
         "}\n\n"
         "interface LegalDocPageProps {")
# Read by client components at runtime: in a static site there is no server to
# ask, so they get the same answers the server gives with no backend.
net = app / "actions/base/network-sites.ts"
net_json = root / "data/network.json"
net.write_text(
    'import type { SiteNetwork } from "@/lib/site-data/kinds";\n'
    + (f'import network from "@/data/network.json";\n' if net_json.exists() else "")
    + "export async function getNetworkSites(): Promise<SiteNetwork> {\n"
    + ("  return JSON.parse(JSON.stringify(network)) as SiteNetwork;\n" if net_json.exists() else "  return { sites: [] };\n")
    + "}\n")
st = app / "actions/base/status.ts"
st.write_text('import type { PlatformStatus } from "@/components/custom/landing/footer-chrome-config";\n' + "export async function getPlatformStatus(): Promise<PlatformStatus> {\n"
              "  return { state: \"offline\", site: null };\n}\n")
# The language toggle: a static site has one copy per language and the web
# server picks it from the rk-lang cookie, so after writing the cookie the
# page reloads (a client refresh would only re-read the same language).
tog = root / "components/custom/language-toggle.tsx"
if tog.exists():
    edit(tog, "startTransition(() => router.refresh());", "window.location.reload();")
print("static_prepare: ready")

# "/" only redirects to /landing (corporate_sdk home). A static export can't
# send a redirect, so it ships Next's error shell with a client-side hop, and
# the server showed a bare "South River" header. Serve the landing page at "/".
(app / "page.tsx").write_text(
    'export { default, generateMetadata } from "./landing/page";\n'
)

# "/" only redirects to /landing (corporate_sdk home). A static export can't
# send a redirect (it ships Next's error shell and hops in the browser), so
# serve the landing page itself at "/".
(app / "page.tsx").write_text(
    'export { default, generateMetadata } from "./landing/page";\n'
)
