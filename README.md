# GLOBAL INDUSTRY NEWS HUB · 全球多行业新闻站

Global multi-industry news, auto-updated from public RSS — free, no API key,
no agent, no server. 全球多行业最新消息，公开 RSS 自动更新，免费、不用 API Key、不用智能体。

## What this is · 这是什么

A static news aggregator. Every 15 minutes GitHub Actions fetches 17 RSS
feeds, dedupes them, writes `data/news.json`, and append-merge archives them
by month into `archive/YYYY-MM.json`. The single-page frontend reads those
JSON files — it never calls the media sites directly.

- **15 content areas, 10 channels**: 9 news categories (Headlines 头条 /
  World 国际 / Finance 财经 / Tech 科技 / AI 人工智能 / Sports 体育 /
  Entertainment 娱乐 / Health 健康 / Science 科学) + 1 Shopping Events
  购物活动 calendar. (The free plan's "14" were *feeds*, not channels;
  this repo keeps all 14 plan feeds and adds 3 country editions for
  Japan / Germany / India, 17 feeds total.)
- **Country / region filter** by *source* country/region (media edition),
  not where the event happened: Global / China / US / UK / Japan /
  Germany / India.
- **Bilingual**: big English title with small Chinese below; every UI
  label is English + small Chinese. Every news item shows its original
  title plus a small translation line underneath (Chinese for non-Chinese
  items, English for Chinese items). Translations start hand-written
  (`scripts/translations.json`), marked "translation, original prevails /
  译文以原文为准". New English, Japanese and German titles are now translated
  **offline on the GitHub Actions runner**, using Argos models and CTranslate2.
  English translates directly to Chinese; Japanese and German go through English.
  No translation API, API key or per-character service quota is needed.
  Models/dependencies use Actions caches, and successful title translations persist
  in `scripts/translations.json`. Each run allows 180 seconds for missing titles;
  remaining or failed titles can be retried on later runs. Existing translations,
  including hand-written English translations of Chinese titles, are preserved.
- **Global Daily Top 20 · 全球每日热点前二十**: choose the Daily Top 20 channel.
  A rolling 24-hour view of collected news, conservatively grouped by similar
  original/translated titles and ranked by independent publisher count, article
  count, then newest report time. Multiple BBC feeds count as one publisher;
  Google News entries use the RSS publisher when available. Each event links to
  an original report and lists its media sources. The ranking reflects this site's
  RSS coverage, not global search volume. Fewer than 20 events are shown as-is.
- **Monthly archive, folded**: news is grouped by publication month
  (Beijing time). The current month is open by default, older months are
  collapsed; click a month header to toggle, or use Expand all /
  Collapse all. Filtering/search auto-expands matching months. Updates
  only *add* to the current month's archive — nothing is ever deleted.
- **Shopping Events (foreign trade)**: not news — a promo calendar of
  12 real events (Black Friday, Cyber Monday, Double 12, Christmas,
  New Year, Spring Festival 年货节， Valentine's, Ramadan/Eid, 618,
  Prime Day, 9.9, Singles' Day), each with English big name + Chinese
  name, market, date range, platform note and a Chinese prep tip.
  Countdowns are computed live from the visitor's date (LIVE / starts
  in N days / ended), nearest first, ended last.

## Repo layout · 仓库结构

```text
global-industry-news-hub/
├─ index.html                  Frontend (single file, no build, no external fonts/frameworks)
├─ data/
│  ├─ news.json                Generated: newest 300 items (per-category max 40)
│  └─ hotspots.json            Generated: rolling 24-hour Top 20
├─ archive/
│  ├─ index.json               Archive month index (month + count)
│  └─ YYYY-MM.json             Append-only monthly archive, never deleted
├─ scripts/
│  ├─ feeds.json               17 RSS feeds (14 from the plan + JP/DE/IN editions)
│  ├─ fetch_news.py            RSS fetcher and offline translation/ranking pipeline
│  ├─ hotspots.py              Conservative event grouping and publisher ranking
│  ├─ offline_translate.py     Cached CPU inference, no remote translation API
│  ├─ setup_translation.py     Install models and smoke-test three source languages
│  └─ translations.json        Hand-written title translations, keyed by exact title
└─ .github/workflows/update-news.yml   Every 15 min: fetch → commit data + archive
```

## Free setup · 免费部署（GitHub Pages，默认推荐）

1. Create a **Public** repo named `global-industry-news-hub` on GitHub
   (public = Actions minutes free and unlimited; a private repo's free
   plan is ~2,000 min/month, and 15-minute runs need ~2,880).
2. Push this folder's contents to the `main` branch.
3. In the repo, open **Actions → Update news → Run workflow** once
   manually and confirm `data/news.json` is updated.
4. Enable hosting: **Settings → Pages → Deploy from a branch →
   `main` / `/ (root)`**. The site appears at
   `https://<user>.github.io/global-industry-news-hub/` in a minute or two.
5. Done. The workflow then runs every 15 minutes on its own; no one
   needs to open the site for it to keep collecting news.

Why not Cloudflare Pages by default: its free plan allows only 500
builds/month, but 15-minute data commits trigger ~2,880 builds/month.
Use Cloudflare only with a 2-hour interval, or use GitHub Pages.

## How updates work · 更新原理

RSS (no key) → GitHub Actions cron `7,22,37,52 * * * *` → Python
fetcher (one feed failing never stops the run; dedupe by link/title) →
`data/news.json` + `archive/YYYY-MM.json` (append-only merge) →
commit `[skip ci]` → GitHub Pages serves the new JSON. "Real-time"
here means minutes, typically 15–30 min including GitHub's scheduling
delay — not seconds.

## Copyright · 版权

Only titles, short summaries, source names and original links are
shown; click a title to read the original. Copyright belongs to the
original media. 只展示标题、简短摘要、来源与原文链接，版权归原媒体所有。

## Limits · 已知限制

- The preview/snapshot in this repo is a static snapshot (see
  MEASUREMENT.md for its time); it updates only after deployment.
- Offline translation quality varies, especially for names and titles translated
  through English. The original title/link remains available. Model preparation
  takes longer on the first run; if installation fails, collection continues with
  cached translations and the workflow reports a warning. This removes a translation
  service quota, but runtime, storage and GitHub Actions service limits still apply.
- Hotspot grouping is heuristic: some events may remain split or be merged
  incorrectly. Media/language coverage is limited to the configured feeds.
- Archive items beyond the newest 300 (in `archive/2026-11.json`)
  are the durable store; the UI's current month renders from
  `data/news.json`. Older months render fully from their archive files.
- Prime Day and Ramadan 2027 dates are estimates until officially announced.

