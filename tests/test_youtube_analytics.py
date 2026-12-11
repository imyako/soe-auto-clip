from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

from soe_youtube_analytics import (
    _duration_band,
    _normalized_cohort_scores,
    _topic_group,
    _upload_time_band,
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

    def test_upload_metadata_stores_normalization_dimensions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "youtube_uploads.json"
            record_uploaded_video(
                "clip-normalized", "video-normalized",
                style_tags=["high_energy", "driving"],
                clip_duration=42,
                topic="GTA 6",
                uploaded_at="2026-12-01T20:15:00+00:00",
                path=path,
            )
            import json
            row = json.loads(path.read_text(encoding="utf-8"))["videos"]["clip-normalized"]
            self.assertEqual(row["duration_band"], "31-45s")
            self.assertEqual(row["topic_group"], "vehicles")
            self.assertEqual(row["upload_time_band_utc"], "18-23-utc")

    def test_duration_and_topic_bucketing_are_stable(self):
        self.assertEqual(_duration_band(12), "0-15s")
        self.assertEqual(_duration_band(28), "16-30s")
        self.assertEqual(_duration_band(44), "31-45s")
        self.assertEqual(_duration_band(55), "46-60s")
        self.assertEqual(_duration_band(75), "61s-plus")
        self.assertEqual(_topic_group("GTA 6", ["heist"]), "heist")
        self.assertEqual(_topic_group(None, ["car", "chase"]), "vehicles")
        self.assertEqual(_topic_group(None, ["high_energy"]), "gta6_general")
        self.assertEqual(
            _upload_time_band(datetime(2026, 12, 1, 20, tzinfo=timezone.utc)),
            "18-23-utc",
        )

    def test_normalization_compares_clips_within_duration_peers(self):
        rows = [
            {"clip_id":"short-1","raw_score":0.2,"duration_band":"0-15s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"short-2","raw_score":0.4,"duration_band":"0-15s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"short-3","raw_score":0.6,"duration_band":"0-15s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"long-1","raw_score":0.7,"duration_band":"46-60s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"long-2","raw_score":0.8,"duration_band":"46-60s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"long-3","raw_score":0.9,"duration_band":"46-60s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
        ]
        normalized = _normalized_cohort_scores(rows)
        self.assertAlmostEqual(normalized["short-2"], 0.5)
        self.assertAlmostEqual(normalized["long-2"], 0.5)
        self.assertAlmostEqual(normalized["short-2"], normalized["long-2"])

    def test_small_normalization_groups_fall_back_to_global_cohort(self):
        rows = [
            {"clip_id":"short-1","raw_score":0.1,"duration_band":"0-15s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"short-2","raw_score":0.3,"duration_band":"0-15s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"long-1","raw_score":0.2,"duration_band":"46-60s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"long-2","raw_score":0.4,"duration_band":"46-60s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"long-3","raw_score":0.6,"duration_band":"46-60s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
            {"clip_id":"long-4","raw_score":0.8,"duration_band":"46-60s","topic_group":"gta6_general","upload_time_band_utc":"12-17-utc"},
        ]
        normalized = _normalized_cohort_scores(rows)
        global_reference = [0.1,0.2,0.3,0.4,0.6,0.8]
        expected = (2 + 0.5) / len(global_reference)
        self.assertAlmostEqual(normalized["short-2"], expected)

    def test_duration_normalization_prevents_short_clip_penalty(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "youtube_uploads.json"
            import json
            retentions = [30, 40, 50, 60, 70, 80]
            durations = [12, 14, 15, 55, 56, 58]
            for index, (retention, duration) in enumerate(zip(retentions, durations)):
                record_uploaded_video(
                    f"clip-{index}", f"video-{index}",
                    style_tags=["funny"] if index < 3 else ["other"],
                    clip_duration=duration,
                    uploaded_at="2026-12-01T10:00:00+00:00",
                    path=path,
                )
                data = json.loads(path.read_text(encoding="utf-8"))
                item = data["videos"][f"clip-{index}"]
                # Keep topic and posting-time peers equal so this test isolates
                # the duration comparison.
                item["topic_group"] = "gta6_general"
                item["windows"] = {
                    "first_7_reporting_days": {
                        "status": "complete",
                        "metrics": {
                            "engagedViews": 600,
                            "averageViewPercentage": retention,
                            "likes": 60,
                            "shares": 12,
                        },
                    }
                }
                path.write_text(json.dumps(data), encoding="utf-8")

            adjustment, learned = performance_adjustment(["funny"], path)
            self.assertEqual(learned, ["funny"])
            self.assertAlmostEqual(adjustment, 0.0, delta=0.05)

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
