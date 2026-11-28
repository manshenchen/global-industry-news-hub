#!/usr/bin/env python3
"""Fetch RSS feeds -> data/news.json + append-only archive/YYYY-MM.json.

Stdlib only. One feed failing never stops the run.
Archive rule: merge by link, never delete old items, only add new ones.
news.json holds the newest items only (per-category max 40, total max 300);
archive/<month>.json keeps everything ever seen for that month.
"""
import html, json, re, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEEDS = json.loads((ROOT / "scripts" / "feeds.json").read_text("utf-8"))
OUT = ROOT / "data" / "news.json"
ARCHIVE_DIR = ROOT / "archive"
MAX_PER_CAT, MAX_TOTAL = 40, 300

def clean(text):
    # Decode HTML entities first (&nbsp; -> \xa0, &amp; -> &), then strip
    # tags, then catch any literal "&nbsp;" left from double-encoding.
    text = html.unescape(text or "")
    text = text.replace("&nbsp;", " ")
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()[:280]

def parse_date(raw):
    if not raw:
        return None
    # ISO 8601 first (Atom feeds), then RFC 2822 (RSS pubDate).
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None

def fetch(feed):
    req = urllib.request.Request(
        feed["url"], headers={"User-Agent": "Mozilla/5.0 (compatible; NewsBot/1.0)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    items = []
    nodes = root.findall(".//item") or root.findall(
        ".//{http://www.w3.org/2005/Atom}entry")
    def child(node, name):
        for e in node:
            if e.tag.split("}")[-1] == name:
                return e
        return None
    for n in nodes:
        def txt(name):
            e = child(n, name)
            return (e.text or "").strip() if e is not None and e.text else ""
        title = txt("title")
        link = txt("link")
        if not link:
            e = child(n, "link")
            link = e.get("href", "") if e is not None else ""
        dt = parse_date(txt("pubDate") or txt("published") or txt("updated"))
        if not title or not link or dt is None:
            continue
        items.append({
            "title": clean(title), "link": link,
            "summary": clean(txt("description")),
            "source": feed["source"], "category": feed["category"],
            "country": feed.get("country", "GLOBAL"),
            "published_at": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "lang": feed.get("lang", "en"), "_dt": dt})
    return items

def month_key(dt):
    # Beijing time month, so a late-night UTC item lands in the right month.
    from datetime import timedelta
    bj = dt + timedelta(hours=8)
    return f"{bj.year:04d}-{bj.month:02d}"

def merge_archive(all_items, now):
    """Append-only merge, grouped by Beijing month. Returns {month: count}."""
    from collections import defaultdict
    by_month = defaultdict(list)
    for it in all_items:
        by_month[month_key(it["_dt"])].append(it)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    counts = {}
    for month, items in sorted(by_month.items()):
        path = ARCHIVE_DIR / f"{month}.json"
        existing = []
        if path.exists():
            try:
                existing = json.loads(path.read_text("utf-8")).get("items", [])
            except Exception:
                existing = []
        seen = {e.get("link", "").split("?")[0].lower() for e in existing}
        seen |= {e.get("title", "").lower() for e in existing}
        merged = list(existing)
        for it in items:
            key = it["link"].split("?")[0].lower()
            if key in seen or it["title"].lower() in seen:
                continue
            seen.add(key); seen.add(it["title"].lower())
            merged.append({k: v for k, v in it.items() if k != "_dt"})
        merged.sort(key=lambda x: x["published_at"], reverse=True)
        path.write_text(json.dumps({
            "month": month,
            "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "total": len(merged), "items": merged},
            ensure_ascii=False, indent=2), "utf-8")
        counts[month] = len(merged)
    # index.json lets the frontend discover archive months without
    # directory listing (static hosts do not list directories).
    idx = [{"month": m, "total": c} for m, c in sorted(counts.items(), reverse=True)]
    (ARCHIVE_DIR / "index.json").write_text(json.dumps(
        {"updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "months": idx},
        ensure_ascii=False, indent=2), "utf-8")
    return counts

def translate_title(title, lang):
    """Translate one title with the free MyMemory API (no key).
    en/ja/de -> Chinese, zh -> English. Returns the translated text,
    or None on any failure / empty / identical result. Never raises."""
    pairs = {"en": "en|zh-CN", "ja": "ja|zh-CN", "de": "de|zh-CN",
             "zh": "zh-CN|en"}
    pair = pairs.get((lang or "en").lower())
    if not pair:
        return None
    url = ("https://api.mymemory.translated.net/get?q="
           + urllib.parse.quote(title) + "&langpair=" + pair)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        print(f"  translate failed ({title[:40]!r}): {e}", file=sys.stderr)
        return None
    try:
        if data.get("responseStatus") != 200:
            print(f"  translate API status {data.get('responseStatus')} "
                  f"({title[:40]!r})", file=sys.stderr)
            return None
        out = (data.get("responseData") or {}).get("translatedText", "").strip()
    except Exception:
        return None
    if not out or out.lower() == title.strip().lower():
        return None
    return out

def auto_translate_new_titles(final_items, limit=30):
    """Translate titles missing from scripts/translations.json (newest
    first, at most `limit` per run, one request at a time). New
    translations are saved back into translations.json so they
    accumulate and are not re-fetched next run. Returns
    (added, failed). Failures leave the item untranslated."""
    p = ROOT / "scripts" / "translations.json"
    tr = json.loads(p.read_text("utf-8")) if p.exists() else {}
    needed = [it for it in final_items if it["title"] not in tr][:limit]
    if not needed:
        return 0, 0
    added, failed = 0, 0
    for it in needed:
        out = translate_title(it["title"], it.get("lang", "en"))
        if out:
            tr[it["title"]] = out
            added += 1
        else:
            failed += 1
    if added:
        p.write_text(json.dumps(tr, ensure_ascii=False, indent=2,
                                sort_keys=True), "utf-8")
    print(f"  auto-translate: {added} new, {failed} failed "
          f"(of {len(needed)} attempted)")
    return added, failed

def apply_translations():
    """Apply hand-written title translations (scripts/translations.json)
    to news.json and archive files, keyed by exact title. New items
    without a translation simply show no translation line."""
    p = ROOT / "scripts" / "translations.json"
    if not p.exists():
        return
    tr = json.loads(p.read_text("utf-8"))
    targets = [OUT] + sorted(ARCHIVE_DIR.glob("*.json"))
    for path in targets:
        if path.name == "index.json" or not path.exists():
            continue
        d = json.loads(path.read_text("utf-8"))
        for it in d["items"]:
            if it.get("title") in tr:
                it["t"] = tr[it["title"]]
        path.write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf-8")

def main():
    all_items, seen, failed = [], set(), []
    for feed in FEEDS:
        try:
            got = fetch(feed)
        except Exception as e:
            failed.append(f'{feed["source"]}: {e}')
            continue
        print(f"  {feed['source']}: {len(got)} items")
        for it in got:
            key = it["link"].split("?")[0].lower()
            if key in seen or it["title"].lower() in seen:
                continue
            seen.add(key); seen.add(it["title"].lower())
            all_items.append(it)
    all_items.sort(key=lambda x: x["_dt"], reverse=True)
    per_cat, final = {}, []
    for it in all_items:
        if per_cat.get(it["category"], 0) >= MAX_PER_CAT:
            continue
        per_cat[it["category"]] = per_cat.get(it["category"], 0) + 1
        it.pop("_dt"); final.append(it)
        if len(final) >= MAX_TOTAL:
            break
    now = datetime.now(timezone.utc)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": len(final), "items": final}, ensure_ascii=False, indent=2), "utf-8")
    # Archive merge needs _dt; rebuild from final + dropped items is not
    # possible here, so re-attach _dt from all_items by link.
    for it in all_items:
        if "_dt" not in it:
            it["_dt"] = datetime.strptime(
                it["published_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    archive_counts = merge_archive(all_items, now)
    auto_translate_new_titles(final)
    apply_translations()
    print(f"OK: {len(final)} items in news.json; archive: {archive_counts}")
    for f in failed:
        print("FAILED:", f, file=sys.stderr)

if __name__ == "__main__":
    main()
