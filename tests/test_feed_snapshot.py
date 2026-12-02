import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_news


class SnapshotTests(unittest.TestCase):
    def test_archive_index_keeps_months_no_longer_in_live_feeds(self):
        now = datetime(2026, 12, 2, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            archived = {"items": [{"title": "Older news", "link": "https://example.org/old"}]}
            path = folder / "2026-04.json"
            path.write_text(json.dumps(archived))
            with patch.object(fetch_news, "ARCHIVE_DIR", folder):
                fetch_news.merge_archive([], now)
            self.assertEqual(json.loads((folder / "index.json").read_text())["months"],
                             [{"month": "2026-04", "total": 1}])
            self.assertEqual(json.loads(path.read_text()), archived)

    def test_active_local_publisher_survives_a_busy_channel(self):
        now = datetime(2026, 12, 2, tzinfo=timezone.utc)
        rows = []
        for i in range(80):
            dt = now - timedelta(minutes=i)
            rows.append({"link": f"https://example.org/{i}", "source": "Wire" if i < 78 else "Local",
                         "category": "国际", "published_at": dt.isoformat(), "_dt": dt})
        picked = fetch_news.select_latest(rows, now)
        self.assertEqual(len(picked), 40)
        self.assertEqual(sum(it["source"] == "Local" for it in picked), 2)
        self.assertEqual(picked[0]["link"], rows[0]["link"])
        self.assertNotIn("_dt", picked[0])
        self.assertIn("_dt", rows[0])
