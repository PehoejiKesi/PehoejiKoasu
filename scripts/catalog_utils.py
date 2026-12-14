"""
catalog_utils.py

Shared parser for js/songs-catalog.js used by build_sitemap.py and build_song_index.py.
"""

import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_JS = os.path.join(REPO, "js", "songs-catalog.js")

_SONGS_ARRAY_RE = re.compile(r"window\.PEHOEJI_SONGS\s*=\s*\[(.*?)\];", re.DOTALL)
_ID_RE = re.compile(r"id:\s*'([^']+)'")
_PUBLISHED_RE = re.compile(r"published:\s*'(\d{4}-\d{2}-\d{2})'")


def load_catalog_entries(catalog_path=CATALOG_JS):
    """Return deduplicated list of (song_id, published_date_or_None) in catalog order."""
    with open(catalog_path, encoding="utf-8") as f:
        text = f.read()
    match = _SONGS_ARRAY_RE.search(text)
    if not match:
        raise RuntimeError(f"Could not locate PEHOEJI_SONGS in {catalog_path}")

    entries = []
    seen = set()
    for line in match.group(1).splitlines():
        id_match = _ID_RE.search(line)
        if not id_match:
            continue
        song_id = id_match.group(1)
        if song_id in seen:
            continue
        seen.add(song_id)
        pub_match = _PUBLISHED_RE.search(line)
        entries.append((song_id, pub_match.group(1) if pub_match else None))
    return entries


def load_catalog_ids(catalog_path=CATALOG_JS):
    """Return deduplicated list of song IDs in catalog order."""
    return [song_id for song_id, _ in load_catalog_entries(catalog_path)]
