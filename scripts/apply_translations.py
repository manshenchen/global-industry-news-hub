#!/usr/bin/env python3
"""Merge translations_p*.json (keyed by exact original title) into one
scripts/translations.json, then inject 't' into data/news.json and all
archive/*.json items whose title has a translation.
Translations are hand-written, faithful and concise; original prevails.
"""
import json
from pathlib import Path

ROOT = Path("/home/hatch/workspace/global-news-hub")
tr = json.load(open(ROOT / "scripts" / "translations.json", encoding="utf-8"))
print(f"loaded {len(tr)} translations")

def apply_to(path):
    d = json.load(open(path, encoding="utf-8"))
    n = 0
    for it in d["items"]:
        if it.get("title") in tr:
            it["t"] = tr[it["title"]]
            n += 1
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf-8")
    return n, len(d["items"])

n, total = apply_to(ROOT / "data" / "news.json")
print(f"news.json: {n}/{total} translated")
missing = []
d = json.load(open(ROOT / "data" / "news.json", encoding="utf-8"))
for it in d["items"]:
    if "t" not in it:
        missing.append(it["title"])
print("news.json missing translations:", len(missing))
for m in missing:
    print("  MISSING:", m)
for f in sorted((ROOT / "archive").glob("*.json")):
    if f.name == "index.json":
        continue
    n, total = apply_to(f)
    print(f"{f.name}: {n}/{total} translated")
