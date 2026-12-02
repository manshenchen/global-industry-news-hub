import copy
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from hotspots import build_hotspots, canonical_url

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


if __name__ == "__main__":
    unittest.main()
