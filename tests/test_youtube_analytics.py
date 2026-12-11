from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

from soe_youtube_analytics import (
    analytics_summary,
    performance_adjustment,
    record_uploaded_video,
    reporting_windows,
    sync_analytics,
)


class FakeQuery:
    def __init__(self, kwargs):
        self.kwargs = kwargs

    def execute(self):
        start = date.fromisoformat(self.kwargs["startDate"])
        end = date.fromisoformat(self.kwargs["endDate"])
        rows = []
        current = start
        while current <= end:
            rows.append([
                current.isoformat(), 120, 80, 10, 3, 2, 1, 40.0, 20.0, 60.0
            ])
            current += timedelta(days=1)
        return {
            "columnHeaders": [
                {"name": "day"}, {"name": "views"}, {"name": "engagedViews"},
                {"name": "likes"}, {"name": "comments"}, {"name": "shares"},
                {"name": "subscribersGained"}, {"name": "estimatedMinutesWatched"},
                {"name": "averageViewDuration"}, {"name": "averageViewPercentage"},
            ],
            "rows": rows,
        }


class FakeReports:
    def query(self, **kwargs):
        return FakeQuery(kwargs)


class FakeService:
    def reports(self):
        return FakeReports()


class YouTubeAnalyticsTests(unittest.TestCase):
    def test_reporting_windows_are_first_day_and_first_seven_days_after_upload_day(self):
        windows = reporting_windows("2026-12-01T18:30:00+00:00")
        self.assertEqual(windows["first_reporting_day"], (date(2026, 12, 2), date(2026, 12, 2)))
        self.assertEqual(windows["first_7_reporting_days"], (date(2026, 12, 2), date(2026, 12, 8)))

    def test_upload_link_and_analytics_windows_are_persisted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "youtube_uploads.json"
            record_uploaded_video(
                "clip-001", "video123",
                style_tags=["funny", "high_energy"],
                clip_duration=42,
                editorial_score=84,
                uploaded_at="2026-12-01T18:30:00+00:00",
                path=path,
            )
            result = sync_analytics(
                FakeService(), path=path, today=date(2026, 12, 12)
            )
            self.assertEqual(result["linked_videos"], 1)
            self.assertEqual(result["completed_windows"], 2)
            summary = analytics_summary(path)
            self.assertEqual(summary["completed_windows"], 2)
            self.assertFalse(summary["learning_ready"])

    def test_incomplete_reporting_window_is_pending_not_zero_filled(self):
        class PartialQuery:
            def execute(self):
                return {
                    "columnHeaders": [{"name": "day"}, {"name": "views"}],
                    "rows": [["2026-12-02", 7]],
                }

        class PartialReports:
            def query(self, **kwargs):
                return PartialQuery()

        class PartialService:
            def reports(self):
                return PartialReports()

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "youtube_uploads.json"
            record_uploaded_video(
                "clip-002", "video456",
                uploaded_at="2026-12-01T10:00:00+00:00", path=path
            )
            sync_analytics(PartialService(), path=path, today=date(2026, 12, 12))
            import json
            data = json.loads(path.read_text(encoding="utf-8"))
            first = data["videos"]["clip-002"]["windows"]["first_reporting_day"]
            week = data["videos"]["clip-002"]["windows"]["first_7_reporting_days"]
            self.assertEqual(first["status"], "complete")
            self.assertEqual(first["metrics"], {"views": 7.0})
            self.assertEqual(week["status"], "pending")
            self.assertNotIn("metrics", week)

    def test_performance_learning_waits_for_a_minimum_cohort(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "youtube_uploads.json"
            for i in range(4):
                record_uploaded_video(
                    f"clip-{i}", f"video{i}", style_tags=["funny"],
                    uploaded_at="2026-12-01T10:00:00+00:00", path=path
                )
            adjustment, tags = performance_adjustment(["funny"], path)
            self.assertEqual(adjustment, 0.0)
            self.assertEqual(tags, [])

    def test_performance_learning_is_bounded_and_uses_verified_cohort(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "youtube_uploads.json"
            for i, retention in enumerate([88, 82, 76, 34, 28, 20]):
                tag = "funny" if i < 3 else "rage"
                record_uploaded_video(
                    f"clip-{i}", f"video{i}", style_tags=[tag],
                    uploaded_at="2026-12-01T10:00:00+00:00", path=path
                )
                import json
                data = json.loads(path.read_text(encoding="utf-8"))
                data["videos"][f"clip-{i}"]["windows"] = {
                    "first_7_reporting_days": {
                        "status": "complete",
                        "metrics": {
                            "engagedViews": 600,
                            "averageViewPercentage": retention,
                            "likes": 60 if i < 3 else 8,
                            "shares": 12 if i < 3 else 1,
                        },
                    }
                }
                path.write_text(json.dumps(data), encoding="utf-8")

            positive, positive_tags = performance_adjustment(["funny"], path)
            negative, negative_tags = performance_adjustment(["rage"], path)
            self.assertGreater(positive, 0)
            self.assertLess(negative, 0)
            self.assertLessEqual(abs(positive), 4.0)
            self.assertLessEqual(abs(negative), 4.0)
            self.assertEqual(positive_tags, ["funny"])
            self.assertEqual(negative_tags, ["rage"])


if __name__ == "__main__":
    unittest.main()
