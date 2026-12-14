#!/usr/bin/env python3
"""
build_sitemap.py

Generate sitemap.xml from the site's core routes and js/songs-catalog.js.
Run locally or automatically from .github/workflows/stamp-version.yml.
"""

import datetime
import os
from xml.sax.saxutils import escape

from catalog_utils import REPO, load_catalog_entries

OUT = os.path.join(REPO, "sitemap.xml")
BASE_URL = "https://koasu.poj.tw"


def build_url_block(loc, lastmod=None, changefreq=None, priority=None):
    parts = ["  <url>", f"    <loc>{escape(loc)}</loc>"]
    if lastmod:
        parts.append(f"    <lastmod>{escape(lastmod)}</lastmod>")
    if changefreq:
        parts.append(f"    <changefreq>{escape(changefreq)}</changefreq>")
    if priority:
        parts.append(f"    <priority>{escape(priority)}</priority>")
    parts.append("  </url>")
    return "\n".join(parts)


def main():
    songs = load_catalog_entries()
    today = datetime.date.today().isoformat()

    blocks = [
        build_url_block(f"{BASE_URL}/", lastmod=today, changefreq="weekly", priority="1.0"),
        build_url_block(f"{BASE_URL}/words", lastmod=today, changefreq="weekly", priority="0.8"),
        build_url_block(f"{BASE_URL}/editor", lastmod=today, changefreq="monthly", priority="0.5"),
    ]

    for song_id, published in songs:
        blocks.append(
            build_url_block(
                f"{BASE_URL}/?song={song_id}",
                lastmod=published or today,
                changefreq="monthly",
                priority="0.7",
            )
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(blocks)
        + "\n</urlset>\n"
    )

    with open(OUT, "w", encoding="utf-8") as f:
        f.write(xml)

    print(f"wrote {OUT} ({len(blocks)} URLs: 3 core pages + {len(songs)} songs)")


if __name__ == "__main__":
    main()
