"""A conservative, reproducible 24-hour news-coverage ranking (stdlib only).

This measures coverage in the configured RSS feeds, not worldwide search traffic.
Titles and cached translations are lexical hints, not semantic fact checking.
"""

import html
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


WINDOW_HOURS = 24
METHOD = (
    "本站 RSS 新闻源最近 24 小时报道，按相似原标题及已有译文自动聚合；"
    "依次按独立媒体数、去重报道数、最新发布时间排名。"
    "仅代表已收录来源的报道热度，不是全网搜索榜；自动聚合可能有遗漏或误差。"
)
_TRACKING = {"fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "oc"}
_STOP = set("""
    a an and are as at be been being by can could did do does for from had has
    have how i in into is it its may more most new news of on or our says said
    that the their them these they this those to today was we were what when
    where which who why will with would you your after before over under about
    amid against across also all but latest breaking live updates update report
    reports reporting announces announced announce unveils unveiled launches
    launched launch introduces introduced introduction plans plan world global
""".split())
_CJK_STOP = {"新闻", "最新", "今日", "报道", "表示", "全球", "今天", "宣布"}
# Avoid conflating otherwise identical event templates in different countries.
_COUNTRIES = (
    ("china", "chinese", "中国"), ("japan", "japanese", "日本"),
    ("germany", "german", "德国"), ("india", "indian", "印度"),
    ("russia", "russian", "俄罗斯"), ("ukraine", "ukrainian", "乌克兰"),
    ("france", "french", "法国"), ("brazil", "brazilian", "巴西"),
    ("canada", "canadian", "加拿大"), ("australia", "australian", "澳大利亚"),
    ("israel", "israeli", "以色列"), ("iran", "iranian", "伊朗"),
    ("britain", "british", "united kingdom", "英国"),
    ("united states", "american", "美国"),
)


def _date(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def canonical_url(url):
    """Drop tracking and fragments, but retain article IDs in query strings."""
    try:
        parts = urlsplit(str(url).strip())
        if parts.scheme.lower() not in ("https", "http") or not parts.hostname:
            return ""
        host = parts.hostname.lower().removeprefix("www.")
        if parts.port and parts.port not in (80, 443):
            host += ":" + str(parts.port)
        query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if not k.lower().startswith("utm_") and k.lower() not in _TRACKING)
        # HTTP/HTTPS copies and feed tracking variants count as one article.
        return urlunsplit(("https", host, parts.path or "/", urlencode(query), ""))
    except ValueError:
        return ""


def _normalized(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", html.unescape(str(text or "")))).strip()


def publisher_name(item):
    """Prefer actual RSS publisher; never count Google country feeds as media."""
    name = _normalized(item.get("publisher") or item.get("source"))
    if name.casefold().startswith("google news"):
        # Older archives did not preserve the RSS <source> element.
        suffix = re.split(r"\s[-–—]\s", item.get("title", ""))
        name = _normalized(suffix[-1]) if len(suffix) > 1 else "Google News (publisher unknown)"
    lower = name.casefold()
    if re.match(r"^bbc(?:\b|中文)", lower):
        return "BBC"
    if re.match(r"^(?:the )?guardian(?:\b|$)", lower):
        return "The Guardian"
    if lower in {"reuters", "路透社", "路透"}:
        return "Reuters"
    if lower in {"associated press", "the associated press", "ap news", "美联社"}:
        return "Associated Press"
    return name or "Unknown publisher"


def _title(item, field="title"):
    text = _normalized(item.get(field))
    if field == "title":
        # Google News appends publisher names; they are not event keywords.
        parts = re.split(r"\s[-–—]\s", text)
        if len(parts) > 1:
            suffix = parts[-1].casefold()
            known = {_normalized(item.get("publisher")).casefold(), publisher_name(item).casefold()}
            if suffix in known or str(item.get("source", "")).casefold().startswith("google news"):
                text = " - ".join(parts[:-1])
    return text.casefold()


def _variant(text):
    words = {w for w in re.findall(r"[a-zà-ž]+|\d+(?:\.\d+)?", text)
             if (len(w) > 2 or w.isdigit()) and w not in _STOP}
    bigrams = set()
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        bigrams.update(run[i:i + 2] for i in range(len(run) - 1))
    tokens = words | (bigrams - _CJK_STOP)
    countries = set()
    for index, aliases in enumerate(_COUNTRIES):
        if any((alias in text if re.search(r"[\u3400-\u9fff]", alias)
                else re.search(r"\b" + re.escape(alias) + r"\b", text)) for alias in aliases):
            countries.add(index)
    return (text, tokens, countries, bool(bigrams))


def _similar(left, right):
    best = 0
    for a, ta, ca, cjk_a in left:
        for b, tb, cb, cjk_b in right:
            if not a or not b:
                continue
            if a == b and len(ta) >= 2:
                return 1.0
            if not ta or not tb or (ca and cb and ca.isdisjoint(cb)):
                continue
            common = ta & tb
            minimum = 6 if cjk_a and cjk_b else 3
            if len(common) < minimum:
                continue
            only_a, only_b = ta - tb, tb - ta
            # A one-word actor swap is often a different event with a generic
            # headline template (e.g. Google/Microsoft introducing a product).
            if len(only_a) == len(only_b) == 1:
                continue
            jaccard = len(common) / len(ta | tb)
            coverage = len(common) / min(len(ta), len(tb))
            if jaccard >= 0.60 and coverage >= 0.75:
                best = max(best, jaccard)
    return best


def build_hotspots(items, now, limit=20):
    """Return at most 20 ranked clusters from [now - 24h, now].

    ``items`` may contain both newly fetched records and archived records.
    The function does not mutate inputs and ignores invalid/future timestamps.
    A fixed newest-title anchor prevents transitive chains joining unrelated
    stories. Language pairs without similar translations may remain separate.
    """
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    now = now.astimezone(timezone.utc)
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    eligible = []
    for item in items:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        dt = _date(item.get("published_at"))
        url = canonical_url(item.get("link", ""))
        if dt is None or not cutoff <= dt <= now or not url:
            continue
        publisher = publisher_name(item)
        eligible.append((dt, url, publisher, item))
    eligible.sort(key=lambda x: (
        -x[0].timestamp(), x[1], x[2].casefold(), _title(x[3]),
        -bool(x[3].get("t")), -bool(x[3].get("publisher")),
        tuple(str(x[3].get(k, "")) for k in
              ("t", "publisher", "publisher_url", "source", "title", "summary", "category", "country", "lang"))
    ))

    unique, seen_urls, seen_titles = [], set(), set()
    for dt, url, publisher, item in eligible:
        identity = (publisher.casefold(), _title(item))
        if url in seen_urls or identity in seen_titles:
            continue
        seen_urls.add(url)
        seen_titles.add(identity)
        variants = [_variant(_title(item))]
        if item.get("t"):
            variants.append(_variant(_title(item, "t")))
        unique.append({"item": item, "date": dt, "publisher": publisher, "variants": variants})

    clusters, token_index, exact_index = [], {}, {}
    for record in unique:
        candidates = set()
        for title, tokens, _, _ in record["variants"]:
            candidates.update(exact_index.get(title, ()))
            for token in tokens:
                candidates.update(token_index.get(token, ()))
        scores = [(_similar(record["variants"], clusters[i][0]["variants"]), i)
                  for i in sorted(candidates)]
        score, index = max(scores, key=lambda x: (x[0], -x[1]), default=(0, -1))
        if score > 0:
            clusters[index].append(record)
            continue
        index = len(clusters)
        clusters.append([record])
        for title, tokens, _, _ in record["variants"]:
            exact_index.setdefault(title, set()).add(index)
            for token in tokens:
                token_index.setdefault(token, set()).add(index)

    result = []
    for group in clusters:
        newest = group[0]
        item = {k: v for k, v in newest["item"].items() if not k.startswith("_")}
        sources_by_key = {}
        for record in group:
            sources_by_key.setdefault(record["publisher"].casefold(), record["publisher"])
        item.update(source_count=len(sources_by_key), article_count=len(group),
                    sources=sorted(sources_by_key.values(), key=str.casefold))
        result.append(item)
    result.sort(key=lambda item: (-item["source_count"], -item["article_count"],
                                 -_date(item["published_at"]).timestamp(), canonical_url(item["link"])))
    result = result[:max(0, min(20, int(limit)))]
    for rank, item in enumerate(result, 1):
        item["rank"] = rank
    return {"updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "window_hours": WINDOW_HOURS, "method": METHOD, "items": result}
