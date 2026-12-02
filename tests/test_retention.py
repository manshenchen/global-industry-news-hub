import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_news
from retention import cutoff_for, prune

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 16, tzinfo=UTC)  # Dec 3 in Beijing
LAST = "2026-06-02T15:59:59Z"
FIRST = "2026-06-02T16:00:00Z"


def article(title, dt):
    return {"title": title, "published_at": dt, "link": "https://example.org/" + title,
            "source": "Wire", "lang": "en", "category": "国际"}


class RetentionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def save(self, path, data):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def get(self, path):
        return json.loads((self.root / path).read_text("utf-8"))

    def test_cutoff_beijing_midnight_and_month_ends(self):
        self.assertEqual(cutoff_for(NOW).isoformat(), "2026-06-02T16:00:00+00:00")
        self.assertEqual(cutoff_for(datetime(2024,8,31,0,tzinfo=UTC)).isoformat(),
                         "2024-02-28T16:00:00+00:00")
        self.assertEqual(cutoff_for(datetime(2025,8,31,0,tzinfo=UTC)).isoformat(),
                         "2025-02-27T16:00:00+00:00")
        self.assertEqual(cutoff_for(datetime(2026,1,1,0,tzinfo=UTC)).isoformat(),
                         "2025-06-30T16:00:00+00:00")

    def test_snapshot_archives_index_cache_and_same_day_restore(self):
        old, live = article("old", LAST), article("live", FIRST)
        later = [article("new-appearance", FIRST)]
        self.save("archive/2026-06.json", {"items":[old, live, article("new-appearance",LAST)]})
        self.save("archive/2025-04.json", {"items":[article("archived", LAST)]})
        self.save("data/news.json", {"updated_at":FIRST,"total":2,"items":[old, live]})
        self.save("scripts/translations.json", {t:t for t in ("old","live","new-appearance","archived","manual")})
        first = prune(self.root, NOW, later)
        self.assertEqual(first["archive_items"], 3)
        self.assertEqual(self.get("archive/index.json")["months"], [{"month":"2026-06","total":1}])
        self.assertEqual(self.get("archive/2026-06.json")["items"], [live])
        self.assertEqual(self.get("data/news.json"), {"updated_at":FIRST,"total":1,"items":[live]})
        self.assertEqual(set(self.get("scripts/translations.json")), {"live","manual","new-appearance"})
        self.assertFalse((self.root/"archive/2025-04.json").exists())
        again = prune(self.root, NOW)
        self.assertEqual(again["deleted_files"], [])
        self.save("archive/2025-05.json", {"items":[old]})
        self.assertEqual(prune(self.root, NOW)["deleted_files"], ["archive/2025-05.json"])

    def test_event_path_age_does_not_expire_active_reporting(self):
        old, live = article("old", LAST), article("live", FIRST)
        now = article("liveAgain", "2026-12-01T09:30:00Z")
        event = dict(old, id="2026-04-01-old", articles=[old,live,now], summary="old summary",
                     first_seen_at=LAST, last_ranked_at=now["published_at"], total_article_count=3)
        archive = {"events":{event["id"]:event}}
        self.save("data/events/2026-04-01.json", archive)
        self.save("data/events/2026-06-03.json", {"events":{"expired":old}})
        self.save("data/events/index.json", {"active_events":[{"id":event["id"]},{"id":"expired"}]})
        self.save("data/hotspots.json", {"items":[dict(old,rank=1),dict(event,rank=2)]})
        # A translation once attached to an expired copy may still be required by a live event.
        self.save("archive/2025-01.json", {"items":[article("live", LAST)]})
        self.save("scripts/translations.json", {"old":"old","live":"live"})
        prune(self.root, NOW)
        saved = self.get("data/events/2026-04-01.json")["events"][event["id"]]
        self.assertEqual(saved["title"], now["title"])
        self.assertEqual(saved["total_article_count"], 2)
        self.assertEqual(saved["article_count"], 1)
        self.assertNotIn("summary", saved)
        self.assertEqual(saved["first_published_at"], FIRST)
        self.assertEqual(self.get("data/events/index.json")["active_events"], [{"id":event["id"]}])
        self.assertFalse((self.root/"data/events/2026-06-03.json").exists())
        ranked = self.get("data/hotspots.json")["items"]
        self.assertEqual([(r["title"],r["rank"]) for r in ranked], [(now["title"],1)])
        self.assertEqual(self.get("scripts/translations.json"), {"live":"live"})

    def test_failure_during_validation_preserves_prior_data(self):
        self.save("archive/2025-01.json", {"items":[article("expired", LAST)]})
        self.save("data/events/2026-01-01.json", {"events":{"bad":article("bad", "invalid")}})
        with self.assertRaises(ValueError):
            prune(self.root,NOW)
        self.assertTrue((self.root/"archive/2025-01.json").exists())

    def test_fetch_only_stale_feeds_or_outage_cannot_reintroduce_old_data(self):
        old = article("old","2000-03-01T00:00:00Z")
        live = article("live",datetime.now(UTC).isoformat())
        feed = {"source":"Local"}
        for result in [[], [dict(old,_dt=datetime.fromisoformat(old["published_at"]))]]:
            self.save("data/news.json", {"items":[old, live],"total":2})
            self.save("archive/2000-03.json", {"items":[old]})
            with patch.multiple(fetch_news, ROOT=self.root, OUT=self.root/"data/news.json",
                                ARCHIVE_DIR=self.root/"archive", FEEDS=[feed]), \
                 patch.object(fetch_news, "fetch", return_value=result):
                fetch_news.main()
            self.assertEqual(self.get("data/news.json")["items"], [live])
            self.assertFalse((self.root/"archive/2000-03.json").exists())


if __name__ == "__main__":
    unittest.main()
