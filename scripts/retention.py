"""Apply a six-calendar-month Beijing publication-date window to site data."""
import calendar
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

BEIJING = timezone(timedelta(hours=8))


def cutoff_for(now):
    """Inclusive UTC timestamp of Beijing midnight six calendar months ago."""
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    local = now.astimezone(BEIJING).date()
    year, zero_month = divmod(local.year * 12 + local.month - 1 - 6, 12)
    month = zero_month + 1
    day = min(local.day, calendar.monthrange(year, month)[1])
    return datetime(year, month, day, tzinfo=BEIJING).astimezone(timezone.utc)


def read(path):
    return json.loads(path.read_text("utf-8"))


def published(row):
    # A malformed record should stop publication before anything is removed.
    value = datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError(f"Missing timezone in published_at: {row['published_at']}")
    return value


def trim_event(event, keep):
    """Return live content under its original share ID, even when that ID is old."""
    own_report_stays = keep(event)
    if "articles" not in event:
        return event if own_report_stays else None
    articles = [a for a in event["articles"] if keep(a)]
    if own_report_stays and len(articles) == len(event["articles"]):
        return event
    if not articles and not own_report_stays:
        return None
    if own_report_stays and not any(a.get("link") == event.get("link") for a in articles):
        articles.append({key: event[key] for key in REPORT_FIELDS if key in event})
    rows = sorted(articles, key=published, reverse=True)
    output = dict(event)
    if not own_report_stays:
        for key in REPORT_FIELDS:
            output.pop(key, None)
        output.update({key: rows[0][key] for key in REPORT_FIELDS if key in rows[0]})
    output.update(articles=rows, first_published_at=rows[-1]["published_at"],
                  latest_published_at=rows[0]["published_at"], total_article_count=len(rows))
    publishers = {str(a.get("publisher") or a.get("source") or "").casefold() for a in rows}
    output["total_source_count"] = len(publishers - {""})
    # The source/article counts on a ranking describe its original 24-hour window.
    ranked = output.get("last_ranked_at") or output["latest_published_at"]
    ranked_at = datetime.fromisoformat(ranked.replace("Z", "+00:00"))
    counted = [a for a in rows if ranked_at - timedelta(days=1) <= published(a) <= ranked_at]
    sources = {}
    for a in counted:
        name = a.get("publisher") or a.get("source")
        if name:
            sources.setdefault(name.casefold(), name)
    output.update(article_count=len(counted), source_count=len(sources),
                  sources=sorted(sources.values(), key=str.casefold))
    return output


REPORT_FIELDS = ("title", "t", "summary", "link", "published_at", "source", "publisher",
                 "publisher_url", "country", "coverage", "lang", "category")


def prune(root, now, incoming=()):
    """Validate and plan changes before replacing files; prune even on same-day retries."""
    root = Path(root)
    cutoff = cutoff_for(now)
    stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cutoff_stamp = cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
    expired_titles = set()
    retained_titles = {it["title"] for it in incoming if it.get("title")}
    writes, deletions, counts = {}, [], {}
    event_ids = set()
    stats = dict(cutoff=cutoff_stamp, archive_items=0, news_items=0, events=0,
                 translations=0, deleted_files=[])

    def keep(item):
        retained = published(item) >= cutoff
        title = item.get("title")
        if title:
            (retained_titles if retained else expired_titles).add(title)
        return retained

    archive = root / "archive"
    for path in sorted(archive.glob("????-??.json")):
        data = read(path)
        items = [it for it in data["items"] if keep(it)]
        removed = len(data["items"]) - len(items)
        stats["archive_items"] += removed
        if items:
            counts[path.stem] = len(items)
            if removed or data.get("total") != len(items):
                writes[path] = dict(data, updated_at=stamp, total=len(items), items=items)
        else:
            deletions.append(path)

    index_path = archive / "index.json"
    index = read(index_path) if index_path.exists() else {}
    months = [{"month": month, "total": counts[month]} for month in sorted(counts, reverse=True)]
    if index.get("months") != months or index.get("retention_cutoff") != cutoff_stamp:
        writes[index_path] = dict(index, updated_at=stamp, months=months, retention_cutoff=cutoff_stamp)

    news_path = root / "data/news.json"
    if news_path.exists():
        data = read(news_path)
        kept = [it for it in data["items"] if keep(it)]
        stats["news_items"] = len(data["items"]) - len(kept)
        if stats["news_items"]:
            # updated_at is the time the news was fetched, not when old items expired.
            writes[news_path] = dict(data, total=len(kept), items=kept)

    events = root / "data/events"
    for path in sorted(events.glob("????-??-??.json")):
        data = read(path)
        kept = {}
        for key, item in data["events"].items():
            trimmed = trim_event(item, keep)
            if trimmed is not None:
                kept[key] = trimmed
                event_ids.add(key)
        stats["events"] += len(data["events"]) - len(kept)
        if not kept:
            deletions.append(path)
        elif kept != data["events"]:
            writes[path] = dict(data, events=kept)

    event_index = events / "index.json"
    if event_index.exists():
        data = read(event_index)
        kept = [entry for entry in data["active_events"] if entry["id"] in event_ids]
        if kept != data["active_events"]:
            writes[event_index] = dict(data, updated_at=stamp, active_events=kept)

    ranking_path = root / "data/hotspots.json"
    if ranking_path.exists():
        data = read(ranking_path)
        kept = []
        for event in data["items"]:
            result = trim_event(event, keep)
            if result is not None:
                kept.append(result)
        if kept != data["items"]:
            writes[ranking_path] = dict(data, items=[dict(e, rank=i) for i, e in enumerate(kept, 1)])

    cache_path = root / "scripts/translations.json"
    unused = expired_titles - retained_titles
    cache_update = {}
    if unused and cache_path.exists():
        cache = read(cache_path)
        doomed = unused.intersection(cache)
        if doomed:
            for title in doomed:
                del cache[title]
            stats["translations"] = len(doomed)
            # Clear proven expired keys before dropping their final source references.
            cache_update[cache_path] = cache
    for path, data in {**cache_update, **writes}.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(path)
    for path in deletions:
        path.unlink()
        stats["deleted_files"].append(path.relative_to(root).as_posix())
    return stats
