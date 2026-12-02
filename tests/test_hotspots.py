import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from hotspots import build_hotspots, canonical_url, load_recent_events, save_event_snapshots

NOW = datetime(2026, 12, 2, 1, tzinfo=timezone.utc)


def story(title, source="BBC News", link="https://example.com/a", hours=1, **extra):
    item = {"title": title, "link": link, "source": source, "category": "国际",
            "country": "GLOBAL", "lang": "en",
            "published_at": (NOW - timedelta(hours=hours)).isoformat()}
    item.update(extra)
    return item


class HotspotTests(unittest.TestCase):
    def test_window_crosses_midnight_and_excludes_future_and_invalid(self):
        items = [story("Old expired", hours=24.01), story("Boundary included", hours=24),
                 story("Yesterday included", link="https://example.com/b", hours=2),
                 story("Future excluded", hours=-0.01),
                 story("Invalid excluded", published_at="not-a-date"),
                 story("No timezone", published_at="2026-12-02T00:00:00")]
        result = build_hotspots(items, NOW)
        self.assertEqual({x["title"] for x in result["items"]},
                         {"Boundary included", "Yesterday included"})
        self.assertEqual(result["window_hours"], 24)

    def test_query_article_ids_survive_but_tracking_does_not(self):
        self.assertNotEqual(canonical_url("https://x.test/story?id=1"),
                            canonical_url("https://x.test/story?id=2"))
        self.assertEqual(canonical_url("http://www.x.test/story?id=1&utm_source=rss#top"),
                         canonical_url("https://x.test/story?id=1"))
        self.assertEqual(canonical_url("javascript:alert(1)"), "")
        items = [story("Identical event headline", link="https://x.test/story?id=1"),
                 story("Different event headline", link="https://x.test/story?id=2")]
        self.assertEqual(len(build_hotspots(items, NOW)["items"]), 2)

    def test_same_publisher_duplicate_feeds_count_once(self):
        title = "NASA Artemis rocket reaches lunar orbit successfully"
        items = [story(title, "BBC News", "https://bbc.com/news/1?utm_source=rss"),
                 story(title, "BBC World", "https://bbc.com/news/1"),
                 story(title + " - BBC News", "Google News 日本", "https://news.google.com/rss/1"),
                 story(title + " - Reuters", "Google News 印度", "https://news.google.com/rss/2",
                       publisher="Reuters")]
        item = build_hotspots(items, NOW)["items"][0]
        self.assertEqual(item["sources"], ["BBC", "Reuters"])
        self.assertEqual(item["source_count"], 2)
        self.assertEqual(item["article_count"], 2)

    def test_similar_titles_and_cached_chinese_translations_cluster(self):
        items = [story("NASA Artemis rocket reaches lunar orbit successfully", "BBC", "https://bbc.com/1"),
                 story("NASA Artemis rocket reaches lunar orbit", "Reuters", "https://reuters.com/2"),
                 story("日本で新しい宇宙ミッションが月面着陸に成功", "NHK", "https://nhk.jp/3",
                       lang="ja", t="日本新型太空探测器成功登陆月球南极"),
                 story("日本新型太空探测器成功登陆月球南极", "新华社", "https://xinhua.cn/4", lang="zh")]
        result = build_hotspots(items, NOW)["items"]
        self.assertEqual(len(result), 2)
        self.assertEqual([x["source_count"] for x in result], [2, 2])

    def test_similar_templates_with_different_actors_do_not_merge(self):
        items = [story("Germany parliament approves renewable energy bill", link="https://x.test/1"),
                 story("Japan parliament approves renewable energy bill", link="https://x.test/2"),
                 story("Google introduces artificial intelligence model for enterprise customers", link="https://x.test/3"),
                 story("Microsoft introduces artificial intelligence model for enterprise customers", link="https://x.test/4")]
        self.assertEqual(len(build_hotspots(items, NOW)["items"]), 4)

    def test_source_count_outranks_article_count_and_recency(self):
        items = [story("NASA Artemis rocket reaches lunar orbit successfully", "BBC", "https://bbc.com/1", hours=9),
                 story("NASA Artemis rocket reaches lunar orbit", "Reuters", "https://reuters.com/1", hours=8),
                 story("Mars rover discovers ancient water lake sediments", "BBC", "https://bbc.com/2"),
                 story("Mars rover discovers ancient water lake sediments evidence", "BBC", "https://bbc.com/3"),
                 story("Mars rover discovers ancient water lake sediments today", "BBC", "https://bbc.com/4")]
        result = build_hotspots(items, NOW)["items"]
        self.assertEqual(result[0]["source_count"], 2)
        self.assertEqual(result[1]["source_count"], 1)
        self.assertEqual(result[1]["article_count"], 3)

    def test_cap_empty_and_input_order_are_deterministic(self):
        items = [story(f"Independent topic {i}", link=f"https://x.test/{i}") for i in range(25)]
        original = copy.deepcopy(items)
        a = build_hotspots(items, NOW)
        self.assertEqual(a, build_hotspots(list(reversed(items)), NOW))
        self.assertEqual(len(a["items"]), 20)
        self.assertEqual([x["rank"] for x in a["items"]], list(range(1, 21)))
        self.assertEqual(items, original)
        self.assertEqual(build_hotspots([], NOW)["items"], [])
        self.assertEqual(len(build_hotspots(items, NOW, limit=100)["items"]), 20)

    def test_internal_datetimes_are_not_serialized(self):
        item = story("A small distinct story", _dt=NOW)
        self.assertNotIn("_dt", build_hotspots([item], NOW)["items"][0])

    def test_translation_on_duplicate_is_preserved_regardless_of_input_order(self):
        plain = story("NASA Artemis rocket reaches lunar orbit successfully")
        translated = dict(plain, t="NASA 阿尔忒弥斯火箭成功进入月球轨道")
        a = build_hotspots([plain, translated], NOW)
        self.assertEqual(a, build_hotspots([translated, plain], NOW))
        self.assertEqual(a["items"][0]["t"], translated["t"])

    def test_similar_headline_chains_do_not_join_unrelated_endpoints(self):
        items = [story("Alpha mission lunar landing rocket orbit data", link="https://x.test/a"),
                 story("Alpha mission lunar landing rocket orbit data samples geology", link="https://x.test/b"),
                 story("Alpha mission landing rocket orbit data samples geology analysis telemetry", link="https://x.test/c")]
        result = build_hotspots(items, NOW)["items"]
        self.assertEqual(len(result), 2)
        self.assertEqual([x["article_count"] for x in result], [2, 1])

    def test_micro_drama_same_directive_different_details_merge(self):
        titles = [
            "广电总局部署微短剧专项治理，切实解决低俗化等问题 - 广西新闻网",
            "广电总局部署微短剧专项治理：大幅降低‘霸总’‘重生’等内容占比 - 21财经",
            "广电总局部署微短剧专项治理：切实解决流量至上、过度娱乐化等问题 - IT之家",
            "微短剧双周报：广电总局通报网络视听不良传播治理典型案例 - ThePaper.cn",
            "刘浩存工作室：部分网络微短剧未经授权使用肖像，已经取证 - Sohu",
            "广电总局取消微短剧专项治理：此前相关通知不再执行 - Test source",
        ]
        items = [story(title, "Google News 中文", f"https://x.test/{i}", lang="zh")
                 for i,title in enumerate(titles)]
        ranked = build_hotspots(items, NOW)["items"]
        self.assertEqual(len(ranked), 4)
        self.assertEqual(ranked[0]["article_count"], 3)
        self.assertEqual(ranked[0]["source_count"], 3)

    def test_event_id_survives_rank_headline_change_and_midnight(self):
        before_midnight = NOW.replace(hour=15, minute=30)
        after_midnight = before_midnight + timedelta(hours=1)
        a = story("NASA Artemis rocket reaches lunar orbit successfully", "BBC", "https://bbc.com/one",
                  published_at=before_midnight.isoformat())
        first = build_hotspots([a], before_midnight)
        b = story("NASA Artemis rocket reaches lunar orbit", "Reuters", "https://reuters.com/two",
                  published_at=after_midnight.isoformat())
        second = build_hotspots([a,b], after_midnight, previous_events=first["items"])
        self.assertEqual(first["items"][0]["id"], second["items"][0]["id"])
        self.assertEqual(second["items"][0]["title"], b["title"])
        self.assertEqual(second["items"][0]["first_published_at"], a["published_at"])
        self.assertEqual(second["items"][0]["latest_published_at"], b["published_at"])
        self.assertEqual(second["items"][0]["first_seen_at"], first["updated_at"])

    def test_original_report_urls_preserved_and_unsafe_urls_excluded(self):
        url = "https://example.com/story?id=1&utm_source=rss#section"
        result = build_hotspots([story("Original valid news title", link=url),
                                 story("Malicious title", link="javascript:alert(1)")], NOW)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["articles"][0]["link"], url)
        self.assertEqual(result["items"][0]["articles"][0]["publisher"], "BBC")

    def test_retired_event_remains_in_original_daily_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "events"
            old = build_hotspots([story("NASA Artemis rocket reaches lunar orbit successfully")], NOW)
            save_event_snapshots(old, root)
            event_id = old["items"][0]["id"]
            save_event_snapshots(build_hotspots([], NOW + timedelta(days=4)), root)
            snapshot = json.loads((root / (event_id[:10] + ".json")).read_text("utf-8"))
            self.assertEqual(snapshot["events"][event_id]["title"], old["items"][0]["title"])
            self.assertEqual(snapshot["events"][event_id]["articles"][0]["link"], "https://example.com/a")

    def test_long_running_event_loads_via_active_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "events"
            old = build_hotspots([story("NASA Artemis rocket reaches lunar orbit successfully")], NOW)
            save_event_snapshots(old, root)
            event_id = old["items"][0]["id"]
            for offset in range(1, 6):
                date = NOW + timedelta(hours=18 * offset)
                recent = story("NASA Artemis rocket reaches lunar orbit successfully",
                               link=f"https://example.com/update-{offset}", published_at=date.isoformat())
                previous = load_recent_events(root, date)
                ranking = build_hotspots([recent], date, previous_events=previous)
                self.assertEqual(ranking["items"][0]["id"], event_id)
                save_event_snapshots(ranking, root)
            self.assertEqual(len(list(root.glob("20*.json"))), 1)

    def test_legacy_previous_ranking_without_id_is_supported(self):
        item = story("NASA Artemis rocket reaches lunar orbit successfully")
        result = build_hotspots([item], NOW, previous_events=[item])
        self.assertRegex(result["items"][0]["id"], r"^2026-12-02-[0-9a-f]{20}$")
        self.assertEqual(result["items"][0]["total_article_count"], 1)

    def test_current_ranking_counts_exclude_older_preserved_reports(self):
        older = story("NASA Artemis rocket reaches lunar orbit successfully", "BBC", "https://bbc.com/old", hours=0)
        first = build_hotspots([older], NOW)
        followup = story("NASA Artemis rocket reaches lunar orbit", "Reuters", "https://reuters.com/new", hours=-20)
        second = build_hotspots([older,followup], NOW + timedelta(hours=20), previous_events=first["items"])
        newer = story("NASA Artemis rocket reaches lunar orbit", "NHK", "https://nhk.jp/new", hours=-25)
        third = build_hotspots([followup,newer], NOW + timedelta(hours=25), previous_events=second["items"])
        self.assertEqual(third["items"][0]["source_count"], 2)
        self.assertEqual(third["items"][0]["total_source_count"], 3)
        self.assertEqual(third["items"][0]["total_article_count"], 3)


if __name__ == "__main__":
    unittest.main()
