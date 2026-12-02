#!/usr/bin/env python3
"""Fetch RSS feeds -> data/news.json + rolling six-month archive/YYYY-MM.json.

RSS parsing uses the stdlib; optional offline models translate titles.
One feed or translation failure never stops the run.
Merge by link within the inclusive six-calendar-month Beijing date window.
news.json holds the newest items only (per-category max 40, total max 300);
archive/<month>.json keeps the month's records still in that window.
"""
import html, json, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from offline_translate import translate_title
from hotspots import build_hotspots, canonical_url, load_recent_events, save_event_snapshots
from retention import cutoff_for, prune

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
        if not title or not canonical_url(link) or dt is None:
            continue
        items.append({
            "title": clean(title), "link": link,
            "summary": clean(txt("description")),
            "source": feed["source"], "category": feed["category"],
            "publisher": clean(txt("source")) or feed.get("publisher") or feed["source"],
            **({"coverage": feed["coverage"]} if "coverage" in feed else {}),
            "publisher_url": child(n, "source").get("url", "") if child(n, "source") is not None else "",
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
    """Merge retained stories by Beijing month. Returns {month: count}."""
    from collections import defaultdict
    by_month = defaultdict(list)
    cutoff = cutoff_for(now)
    for it in all_items:
        if it["_dt"] >= cutoff:
            by_month[month_key(it["_dt"])].append(it)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    counts = {}
    for month, items in sorted(by_month.items()):
        path = ARCHIVE_DIR / f"{month}.json"
        existing = []
        if path.exists():
            existing = json.loads(path.read_text("utf-8"))["items"]
        seen = {canonical_url(e.get("link", "")) for e in existing}
        seen |= {e.get("title", "").lower() for e in existing}
        merged = list(existing)
        for it in items:
            key = canonical_url(it["link"])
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
    # A month can leave the live feeds while its archived stories remain searchable.
    for path in ARCHIVE_DIR.glob("????-??.json"):
        if path.stem not in counts:
            counts[path.stem] = len(json.loads(path.read_text("utf-8"))["items"])
    idx = [{"month": m, "total": c} for m, c in sorted(counts.items(), reverse=True)]
    (ARCHIVE_DIR / "index.json").write_text(json.dumps(
        {"updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "months": idx,
         "retention_cutoff": cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")},
        ensure_ascii=False, indent=2), "utf-8")
    return counts

def auto_translate_new_titles(final_items, time_budget=180):
    """Translate missing non-Chinese titles offline within a CPU-time budget.
    Successful results persist; remaining titles can resume on the next run."""
    p = ROOT / "scripts" / "translations.json"
    tr = json.loads(p.read_text("utf-8")) if p.exists() else {}
    seen = set(tr)
    needed = []
    for it in final_items:
        if it.get("lang", "en") not in {"en", "ja", "de"} or it["title"] in seen:
            continue
        needed.append(it)
        seen.add(it["title"])
    if not needed:
        return 0, 0
    added, failed = 0, 0
    started = time.monotonic()
    for it in needed:
        if time.monotonic() - started >= time_budget:
            break
        out = translate_title(it["title"], it.get("lang", "en"))
        if out:
            tr[it["title"]] = out
            added += 1
        else:
            failed += 1
    if added:
        p.write_text(json.dumps(tr, ensure_ascii=False, indent=2,
                                sort_keys=True), "utf-8")
    print(f"  offline-translate: {added} new, {failed} unavailable/failed, "
          f"{len(needed) - added - failed} deferred")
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
        changed = False
        for it in d["items"]:
            if it.get("title") in tr and it.get("t") != tr[it["title"]]:
                it["t"] = tr[it["title"]]
                changed = True
        if changed:
            path.write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf-8")

def select_latest(items, now):
    """Give each recently active feed a place before filling by recency."""
    by_category, by_feed = Counter(), Counter()
    chosen = {}
    def add(item):
        key = item["link"]
        if len(chosen) < MAX_TOTAL and key not in chosen and by_category[item["category"]] < MAX_PER_CAT:
            chosen[key] = {k: v for k, v in item.items() if k != "_dt"}
            by_category[item["category"]] += 1
            by_feed[item["source"]] += 1
    for item in items:
        if now - timedelta(days=14) <= item["_dt"] <= now and by_feed[item["source"]] < 2:
            add(item)
    for item in items:
        add(item)
        if len(chosen) == MAX_TOTAL:
            break
    return sorted(chosen.values(), key=lambda item: item["published_at"], reverse=True)

def main():
    all_items, seen, failed = [], set(), []
    # Bound concurrency so a slow source doesn't hold up the other regions.
    batches = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(fetch, feed): i for i, feed in enumerate(FEEDS)}
        for future in as_completed(futures):
            i = futures[future]
            try:
                batches[i] = future.result()
            except Exception as exc:
                failed.append(f'{FEEDS[i]["source"]}: {exc}')
    now = datetime.now(timezone.utc)
    cutoff = cutoff_for(now)
    for i, got in sorted(batches.items()):
        feed = FEEDS[i]
        print(f"  {feed['source']}: {len(got)} items")
        for it in got:
            if it["_dt"] < cutoff:
                continue
            key = canonical_url(it["link"])
            if key in seen or it["title"].lower() in seen:
                continue
            seen.add(key); seen.add(it["title"].lower())
            all_items.append(it)
    all_items.sort(key=lambda x: x["_dt"], reverse=True)
    retention = prune(ROOT, now, incoming=all_items)
    print("Retention:", json.dumps(retention, ensure_ascii=False))
    if not all_items:
        if not OUT.exists():
            raise RuntimeError("No usable RSS items or previous snapshot")
        print("::warning::No in-window RSS items. Kept the previous snapshot within the retention window.")
        for f in failed:
            print("FAILED:", f, file=sys.stderr)
        return
    final = select_latest(all_items, now)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": len(final), "items": final}, ensure_ascii=False, indent=2), "utf-8")
    archive_counts = merge_archive(all_items, now)
    # Include archive stories from the rolling window, not only the 300-item view.
    recent = []
    for key in {month_key(now), month_key(now - timedelta(days=1))}:
        path = ARCHIVE_DIR / (key + ".json")
        if not path.exists():
            continue
        for it in json.loads(path.read_text("utf-8")).get("items", []):
            dt = parse_date(it.get("published_at"))
            if dt and now - timedelta(hours=24) <= dt <= now:
                recent.append(it)
    recent.sort(key=lambda it: it["published_at"], reverse=True)
    auto_translate_new_titles(final + recent, time_budget=float(os.getenv("TRANSLATION_BUDGET_SECONDS", "180")))
    apply_translations()
    translations_path = ROOT / "scripts" / "translations.json"
    translations = json.loads(translations_path.read_text("utf-8")) if translations_path.exists() else {}
    candidates = [{**it, "t": translations.get(it["title"], it.get("t", ""))}
                  for it in all_items + recent]
    events_dir = OUT.parent / "events"
    ranking = build_hotspots(candidates, now, previous_events=load_recent_events(events_dir, now))
    save_event_snapshots(ranking, events_dir)
    (OUT.parent / "hotspots.json").write_text(json.dumps(ranking, ensure_ascii=False, indent=2), "utf-8")
    print(f"OK: {len(final)} items in news.json; archive: {archive_counts}")
    for f in failed:
        print("FAILED:", f, file=sys.stderr)

if __name__ == "__main__":
    main()

