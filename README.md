# GLOBAL INDUSTRY NEWS HUB · 全球多行业新闻站

Global multi-industry news, auto-updated from public RSS — free, no API key,
no agent, no server. 全球多行业最新消息，公开 RSS 自动更新，免费、不用 API Key、不用智能体。

## What this is · 这是什么

A static news aggregator. Every 15 minutes GitHub Actions fetches 27 RSS
feeds, dedupes them, writes `data/news.json`, and append-merge archives them
by month into `archive/YYYY-MM.json`. The single-page frontend reads those
JSON files — it never calls the media sites directly.

- **Channels**: ten news categories, including Trade & Supply Chains, plus a Global News view, Daily Top 20 and the Shopping Events calendar. Open `?channel=world` to read international desks including UN News (English and Chinese), BBC World, The Guardian World, Al Jazeera English, and France 24 English. RNZ Pacific adds Pacific island reporting to the international channel.
- **Source filters**: editions include the Philippines, Qatar, Nigeria and Argentina. Official trade announcements come from the WTO and Panama Canal Authority. Source labels describe the publisher or edition.
- **Mobile**: the homepage opens with news visible. Tap 筛选与搜索 to change filters and choose 收起筛选 · 查看结果 to return to the list.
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
  a shareable detail view with original reports and publication times. Daily event
  snapshots in `data/events/` keep shared links available after an event leaves the chart while it has reports in the retention window.
- **Monthly archive**: the homepage loads recent news and the month index. Opening a month
  loads its archive on demand with pagination. The current month includes a link to its
  complete archive. Choose 近半年归档 to search across retained months. Each run removes news published before the start of the Beijing calendar date six months ago (clamped to the last day of a shorter month). The boundary date is inclusive. It deletes empty monthly files and rebuilds the directory. The client applies the same date window to cached files. This policy applies to the published dataset; Git retains prior commits.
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
├─ index.html                  Frontend (HTML and companion scripts, no build step)
├─ data/
│  ├─ news.json                Generated: up to 300 recent items (max 40 per category, with active-source representation)
│  └─ hotspots.json            Generated: rolling 24-hour Top 20
├─ archive/
│  ├─ index.json               Archive month index (month + count)
│  └─ YYYY-MM.json             Monthly files within the rolling six-month window
├─ scripts/
│  ├─ feeds.json               27 RSS feeds including world desks, regional publishers and trade authorities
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
`data/news.json` + `archive/YYYY-MM.json` (merge and expire by publication date) →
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
- Prime Day and Ramadan 2027 dates are estimates until officially announced.

