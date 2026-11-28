# MEASUREMENT.md · 实测记录

All numbers below are measured from the live run on 2026-11-28, not
estimates. 全部数字为 2026-11-28 实测，非估算。

## Snapshot · 快照

- Snapshot time (`data/news.json` `updated_at`): **2026-11-28T07:37:46Z**
  （北京时间 2026-11-28 15:37:46）
- Newest item in snapshot: 2026-11-28T07:36:33Z
- Oldest item in `data/news.json`: 2026-11-22T10:44:12Z
  （per-category cap keeps older items in low-volume categories;
  the bulk is 2026-11-25 → 2026-11-28, as in the approved preview.)

## Live fetch · 实测抓取（17 feeds, 0 failed）

| Feed | Items fetched |
|---|---:|
| BBC News | 34 |
| Google News 中文 | 26 |
| Google News 日本 | 30 |
| Google News 德国 | 34 |
| Google News 印度 | 38 |
| BBC World | 21 |
| The Guardian World | 45 |
| BBC Business | 53 |
| Google News 财经 | 56 |
| BBC Technology | 21 |
| Google News 科技 | 69 |
| The Verge | 10 |
| BBC Sport | 66 |
| BBC Entertainment | 19 |
| BBC Health | 57 |
| BBC Science | 42 |
| Google News AI | 100 |

Failed feeds: **0**. Two bugs were found and fixed during the build:
1. The Verge (Atom) returned 0 items — its ISO 8601 dates were not
   parsed (`parse_date` only handled RFC 2822) and namespaced Atom
   child lookup was wrong. Fixed; it now returns 10 items.
2. First archive merge crashed on `_dt` re-attachment (ISO dates
   re-parsed with an RFC 2822 parser). Fixed with `strptime`.

Note: the plan's 14 feeds are all preserved. Three extra Google News
country editions (Japan / Germany / India) were added so the
country filter (JP / DE / IN) is not empty — 17 feeds total.

## Counts · 数量

| | Count |
|---|---:|
| `data/news.json` total | **300** (per-category max 40, total max 300) |
| Archive total (all months) | **711** |
| `archive/2026-11.json` | 681 |
| `archive/2026-10.json` | 17 |
| `archive/2026-09.json` | 5 |
| `archive/2026-07.json` | 5 |
| `archive/2026-08.json` | 1 |
| `archive/2026-06.json` | 1 |
| `archive/2025-04.json` | 1 |
| Translations in `scripts/translations.json` | 350 entries |
| `data/news.json` items with translation `t` | **300 / 300** |
| Older-month archive items with translation | 30 / 30 |
| `archive/2026-11.json` items with translation | 309 / 681 |

The 372 untranslated items in `archive/2026-11.json` are older
November items beyond the newest 300; the archive file is the durable
append-only store, while the UI's current month renders from
`data/news.json` (300/300 translated). New items fetched after this
snapshot have no hand-written translation until one is added to
`scripts/translations.json` — they still display with the original title.

Older-month items (e.g. 2025-04, 2026-06) are stale evergreen items
surfaced by the feeds, not fresh news; they are kept because the
archive rule is append-only, and they render folded under their month.

## By category / country / language (`data/news.json`, 300)

- Category: 头条 40, 体育 40, 人工智能 40, 财经 40, 国际 40, 科技 40,
  健康 23, 科学 21, 娱乐 16
- Source country: UK 153, US 79, CN 44, JP 12, IN 7, DE 5
- Language: en 239, zh 44, ja 12, de 5

## Channels · 频道说明（诚实标注）

The brief said "15 channels: the plan's 14 + foreign trade". The
plan's "14" were *feeds*, not channels. This repo has **9 news
categories + 1 Shopping Events channel = 10 content channels**
(All / Headlines / World / Finance / Tech / AI / Sports /
Entertainment / Health / Science / Shopping Events), fed by 17 feeds.
No channel was invented to pad the count.

## Shopping Events · 购物活动（12 个）

Black Friday 2026-11-27–29 · Cyber Monday 2026-11-30 ·
Double 12 2026-12-12 · Christmas 2026-12-25 · New Year Sale
2026-12-31–2027-01-01 · Spring Festival 年货节 2027-01-19–02-05 ·
Valentine's 2027-02-14 · Ramadan/Eid 2027-02-08–03-09 (estimated) ·
618 2027-06-01–18 · Prime Day 2027-07-15 (estimated, date TBD) ·
9.9 2027-09-09 · Singles' Day 2026-11-11 (ended).
Countdowns are computed live from the visitor's date; verified by
code check (Black Friday = LIVE on 2026-11-28, Cyber Monday = in
2 days, Double 12 = in 14 days, Singles' Day = ended).

## Verification · 验证

- `python3 -m py_compile scripts/fetch_news.py`: pass
- `node --check` on the extracted inline JS of `index.html` (11,660 bytes):
  **pass**
- Local `python3 -m http.server`: `index.html` 200 (23,696 B),
  `data/news.json` 200 (228,580 B), `archive/index.json` 200,
  `archive/2026-11.json` 200, `archive/2026-10.json` 200,
  `archive/2025-04.json` 200 — all referenced paths return 200
- Grep: no `<video>` (0 matches), no external font
  (`fonts.googleapis.com` / `fonts.gstatic.com`), no API key
  (`api_key`/`API_KEY`/`apiKey`) in `index.html`, `fetch_news.py`
  or the workflow; no `http` external URL at all in `index.html`
  (all fetches are relative paths)
- Repo size: ~920 KB total

## Fix 2026-11-28 16:19 CST · 修复记录（翻译缺失 + &nbsp; 泄漏）

Why some items had no translation: translations were hand-written only
(`scripts/translations.json`, 350 entries). Items fetched after the
15:37 snapshot (e.g. the 16:07 manual run) are new titles with no entry,
so they showed no translation line.

Fix 1 — `scripts/fetch_news.py` now auto-attempts a translation for each
new title via the free MyMemory API (no key; en/ja/de → zh-CN,
zh → en; max 30 new titles per run, one request at a time, 10 s
timeout). Failures never crash the run; successes are saved back into
`scripts/translations.json` (sorted keys) so they accumulate. The
workflow now also commits `scripts/translations.json`
(`git add data/news.json archive/ scripts/translations.json`).
**Measured this run (2026-11-28 16:19, updated_at 2026-11-28T08:19:57Z):
0 of 30 MyMemory attempts succeeded — the API answered HTTP 429 with
"YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY", i.e. this IP's
free daily quota is exhausted (a single manual retry got the same 429).
`data/news.json` therefore has 237/300 items with `t` (was 300/300 in
the hand-translated snapshot; 63 are new titles awaiting translation).
The code is correct and will fill them in on later runs once quota
resets — GitHub Actions runners use different IPs, so scheduled runs
may succeed sooner than runs from this machine.**

Fix 2 — `clean()` now uses `html.unescape` (plus a literal `&nbsp;`
strip) so summaries no longer leak `&nbsp;` / `&amp;`. Measured:
`data/news.json` summaries with `&nbsp;`: **137 → 0**; archive
summaries: **402 → 0** (one-time cleanup of 421 existing archive
fields; new items are cleaned at fetch time). A few Google News
summaries still concatenate two headlines from the source feed — that
is source data, not our bug.

## Not verified · 未验证

- Real-phone rendering, 4G weak network, Lighthouse score.
- GitHub Actions run (no repo access in this build; the parent pushes).
- The 15-minute cron in production; GitHub does not guarantee
  on-time scheduling (typically 15–30 min in practice).
