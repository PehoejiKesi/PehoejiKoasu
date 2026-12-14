#!/usr/bin/env python3
"""
build_song_index.py

Bundle every songs/<song-id>.md into data/songs-index.json so the Songbook
can build its lyric search index from one request instead of one request
per song.

The bundle holds the raw Markdown; js/app.js parses it with the same parser
it uses for a single song. The player still fetches the song being opened
from songs/<song-id>.md, and fetches any catalog song missing from the bundle
on its own, so a stale bundle only delays search results for new songs.

.github/workflows/stamp-version.yml rebuilds the bundle on every push to main.

Output: data/songs-index.json
  { "songs": { "<song-id>": "<contents of songs/<song-id>.md>", ... } }
"""

import json
import os
import sys

from catalog_utils import REPO, load_catalog_ids

SONG_DIR = os.path.join(REPO, "songs")
OUT = os.path.join(REPO, "data", "songs-index.json")


def main():
    songs = {}
    missing = []
    for song_id in sorted(load_catalog_ids()):
        path = os.path.join(SONG_DIR, f"{song_id}.md")
        if not os.path.isfile(path):
            missing.append(song_id)
            continue
        with open(path, encoding="utf-8") as f:
            songs[song_id] = f.read()

    if missing:
        print(f"warning: {len(missing)} catalog song(s) missing .md: {', '.join(missing)}", file=sys.stderr)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"songs": songs}, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    print(f"bundled {len(songs)} songs")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
