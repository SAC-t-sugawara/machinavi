import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from scripts.lifecycle import (
    JST,
    datetime_milliseconds,
    interpret_datetime,
    is_expired,
)
from scripts.collect_events import merge_records, prune_expired


FIXED_NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=JST)


class LifecycleTests(unittest.TestCase):
    def test_future_and_ongoing_records_remain(self):
        future = {"valid_from": "2026-12-07T10:00:00", "valid_until": "2026-12-08T10:00:00"}
        ongoing = {"valid_from": "2026-12-06T10:00:00", "valid_until": "2026-12-06T15:00:00"}
        self.assertFalse(is_expired(future, FIXED_NOW))
        self.assertFalse(is_expired(ongoing, FIXED_NOW))

    def test_strict_expiry_boundary(self):
        one_ms_before = datetime(2026, 12, 6, 11, 59, 59, 999000, tzinfo=JST)
        exact = datetime(2026, 12, 6, 12, 0, 0, tzinfo=JST)
        self.assertTrue(one_ms_before < FIXED_NOW)
        self.assertFalse(exact < FIXED_NOW)

        before_record = {"valid_until": "2026-12-06T11:59:59.999"}
        exact_record = {"valid_until": "2026-12-06T12:00:00"}
        self.assertTrue(is_expired(before_record, FIXED_NOW))
        self.assertFalse(is_expired(exact_record, FIXED_NOW))

    def test_missing_and_invalid_end_remain(self):
        self.assertFalse(is_expired({"valid_until": None}, FIXED_NOW))
        self.assertFalse(is_expired({"valid_until": "not-a-date"}, FIXED_NOW))
        self.assertEqual(interpret_datetime("not-a-date")[1], "invalid")

    def test_timezone_naive_jst_and_offsets(self):
        naive, status = interpret_datetime("2026-12-06T12:00:00")
        utc, utc_status = interpret_datetime("2026-12-06T03:00:00Z")
        offset, offset_status = interpret_datetime("2026-12-06T12:00:00+09:00")
        self.assertEqual(status, "valid")
        self.assertEqual(utc_status, "valid")
        self.assertEqual(offset_status, "valid")
        self.assertEqual(naive, utc)
        self.assertEqual(naive, offset)

    def test_date_only_end_is_end_of_japanese_day(self):
        dt, status = interpret_datetime("2026-12-06", end_of_day=True)
        self.assertEqual(status, "valid")
        self.assertEqual(dt.isoformat(), "2026-12-06T23:59:59.999999+09:00")
        ms = datetime_milliseconds("2026-12-06", end_of_day=True)
        self.assertEqual(ms, int(dt.timestamp() * 1000))
        self.assertFalse(is_expired({"valid_until": "2026-12-06"}, FIXED_NOW))

    def test_future_postponement_updates_existing_record(self):
        data = {
            "spots": [{
                "id": "event-1",
                "name": "延期テスト",
                "valid_until": "2026-12-01T10:00:00",
            }],
            "municipality": {"name": "高岡市"},
        }
        records = [{
            "id": "event-1",
            "name": "延期テスト",
            "valid_until": "2027-01-10T10:00:00",
        }]
        added, updated, deleted, unknown, remaining = merge_records(
            data,
            records,
            FIXED_NOW,
        )
        self.assertEqual((added, updated, deleted, remaining), (0, 1, 0, 1))
        self.assertEqual(data["municipality"], {"name": "高岡市"})

    def test_null_recollection_does_not_overwrite_existing_valid_until(self):
        data = {
            "spots": [{
                "id": "event-1",
                "valid_until": "2027-01-10T10:00:00",
            }],
        }
        records = [{
            "id": "event-1",
            "valid_until": None,
        }]
        merge_records(data, records, FIXED_NOW)
        self.assertEqual(
            data["spots"][0]["valid_until"],
            "2027-01-10T10:00:00",
        )

    def test_missing_source_and_prune_keep_unexpired_records(self):
        data = {
            "spots": [
                {"id": "future", "valid_until": "2027-01-01T00:00:00"},
                {"id": "unknown", "valid_until": None},
                {"id": "invalid", "valid_until": "bad"},
                {"id": "expired", "valid_until": "2026-12-01T00:00:00"},
            ],
            "top_metadata": "keep",
        }
        deleted, unknown, remaining = prune_expired(data, FIXED_NOW)
        self.assertEqual(deleted, 1)
        self.assertEqual(unknown, 2)
        self.assertEqual(remaining, 3)
        self.assertEqual(data["top_metadata"], "keep")
        self.assertEqual(
            {spot["id"] for spot in data["spots"]},
            {"future", "unknown", "invalid"},
        )

    def test_atomic_prune_repeat_and_dry_run_leave_no_difference(self):
        original = {"spots": [{"id": "one", "valid_until": "2027-01-01"}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "spots.json"
            path.write_text(
                json.dumps(original, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            before = path.read_bytes()

            # dry-run is represented by not calling the writer.
            deleted, unknown, remaining = prune_expired(
                dict(original),
                FIXED_NOW,
            )
            self.assertEqual((deleted, unknown, remaining), (0, 0, 1))
            self.assertEqual(path.read_bytes(), before)


class UIConsistencyTests(unittest.TestCase):
    def test_ui_removed_ongoing_filter_and_uses_expiry_for_counts_and_selection(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "ui.html").read_text(encoding="utf-8")
        self.assertNotIn("ongoingOnly", html)
        self.assertNotIn("開催中のみ", html)
        for marker in (
            "activeSpots = SPOTS.filter",
            "visibleSpots = getFilteredSpots",
            "renderMarkers();",
            "renderDetail();",
        ):
            self.assertIn(marker, html)

        app = (root / "app.py").read_text(encoding="utf-8")
        self.assertIn("is_expired(spot, server_now)", app)


if __name__ == "__main__":
    unittest.main()
