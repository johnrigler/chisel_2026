import unittest
from datetime import datetime, timezone

from gallery_schedule_watchdog import plan


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 20, 0, tzinfo=timezone.utc)
        self.status = {
            "schema": "chisel-gallery-status-v1",
            "chains": {
                "bsv": {"updatedAt": "2027-01-01T18:00:00Z"},
                "mvc": {"updatedAt": "2027-01-01T19:30:00Z"},
            },
        }

    def fresh_status(self):
        return {
            "schema": "chisel-gallery-status-v1",
            "chains": {
                "bsv": {"updatedAt": "2027-01-01T19:45:00Z"},
                "mvc": {"updatedAt": "2027-01-01T19:45:00Z"},
            },
        }

    def test_dispatches_only_stale_chain_without_active_run(self):
        result = plan(self.status, [], [], [], "current-main", now=self.now)
        self.assertEqual(result, {"bsv": True, "mvc": False, "pages": False})

    def test_active_run_suppresses_duplicate_dispatch(self):
        active = [{"status": "in_progress"}]
        result = plan(self.status, active, [], [], "current-main", now=self.now)
        self.assertEqual(result, {"bsv": False, "mvc": False, "pages": False})

    def test_queued_run_suppresses_duplicate_dispatch(self):
        queued = [{"status": "queued"}]
        result = plan(self.status, queued, [], [], "current-main", now=self.now)
        self.assertFalse(result["bsv"])

    def test_pending_run_suppresses_duplicate_dispatch(self):
        pending = [{"status": "pending"}]
        result = plan(self.status, pending, [], [], "current-main", now=self.now)
        self.assertFalse(result["bsv"])

    def test_recent_failed_ingestion_waits_fifteen_minutes(self):
        failed = [{
            "status": "completed",
            "conclusion": "failure",
            "created_at": "2027-01-01T19:50:00Z",
            "updated_at": "2027-01-01T19:55:00Z",
        }]
        result = plan(self.status, failed, [], [], "current-main", now=self.now)
        self.assertFalse(result["bsv"])

    def test_old_failed_ingestion_is_retried_after_backoff(self):
        failed = [{
            "status": "completed",
            "conclusion": "failure",
            "created_at": "2027-01-01T19:20:00Z",
            "updated_at": "2027-01-01T19:30:00Z",
        }]
        result = plan(self.status, failed, [], [], "current-main", now=self.now)
        self.assertTrue(result["bsv"])

    def test_consecutive_failures_increase_backoff(self):
        failed = [
            {"status": "completed", "conclusion": "failure",
             "created_at": "2027-01-01T19:50:00Z", "updated_at": "2027-01-01T19:55:00Z"},
            {"status": "completed", "conclusion": "failure",
             "created_at": "2027-01-01T19:40:00Z", "updated_at": "2027-01-01T19:45:00Z"},
        ]
        result = plan(self.status, failed, [], [], "current-main", now=self.now)
        self.assertFalse(result["bsv"])

    def test_successful_run_resets_failure_backoff(self):
        runs = [
            {"status": "completed", "conclusion": "success",
             "created_at": "2027-01-01T19:58:00Z", "updated_at": "2027-01-01T19:59:00Z"},
            {"status": "completed", "conclusion": "failure",
             "created_at": "2027-01-01T19:50:00Z", "updated_at": "2027-01-01T19:55:00Z"},
        ]
        result = plan(self.status, runs, [], [], "current-main", now=self.now)
        self.assertTrue(result["bsv"])

    def test_uses_chain_specific_timestamps(self):
        result = plan(self.status, [], [], [], "current-main", now=self.now, stale_minutes=45)
        self.assertTrue(result["bsv"])
        self.assertFalse(result["mvc"])

    def test_pages_dispatches_when_main_is_ahead_of_publication(self):
        published = [{"status": "completed", "conclusion": "success", "created_at": "2027-01-01T19:30:00Z", "head_sha": "old-main"}]
        result = plan(self.fresh_status(), [], [], published, "current-main", now=self.now)
        self.assertTrue(result["pages"])

    def test_pages_dispatch_skips_when_publication_matches_main(self):
        published = [{"status": "completed", "conclusion": "success", "created_at": "2027-01-01T19:30:00Z", "head_sha": "current-main"}]
        result = plan(self.fresh_status(), [], [], published, "current-main", now=self.now)
        self.assertFalse(result["pages"])

    def test_pages_dispatch_waits_for_active_ingestion(self):
        active = [{"status": "in_progress"}]
        result = plan(self.status, active, [], [], "current-main", now=self.now)
        self.assertFalse(result["pages"])

    def test_pages_dispatch_waits_for_active_publication(self):
        active = [{"status": "in_progress"}]
        result = plan(self.fresh_status(), [], [], active, "current-main", now=self.now)
        self.assertFalse(result["pages"])

    def test_recent_failed_pages_run_is_not_retried_immediately(self):
        failed = [{"status": "completed", "conclusion": "failure", "created_at": "2027-01-01T19:55:00Z", "head_sha": "old-main"}]
        result = plan(self.fresh_status(), [], [], failed, "current-main", now=self.now)
        self.assertFalse(result["pages"])

    def test_old_failed_pages_run_is_retried(self):
        failed = [{"status": "completed", "conclusion": "failure", "created_at": "2027-01-01T19:30:00Z", "head_sha": "old-main"}]
        result = plan(self.fresh_status(), [], [], failed, "current-main", now=self.now)
        self.assertTrue(result["pages"])

    def test_consecutive_pages_failures_increase_backoff(self):
        failed = [
            {"status": "completed", "conclusion": "failure", "created_at": "2027-01-01T19:50:00Z", "updated_at": "2027-01-01T19:55:00Z", "head_sha": "old-main"},
            {"status": "completed", "conclusion": "failure", "created_at": "2027-01-01T19:40:00Z", "updated_at": "2027-01-01T19:45:00Z", "head_sha": "older-main"},
        ]
        result = plan(self.fresh_status(), [], [], failed, "current-main", now=self.now)
        self.assertFalse(result["pages"])

    def test_timezone_is_required(self):
        self.status["chains"]["bsv"]["updatedAt"] = "2027-01-01T18:00:00"
        with self.assertRaises(ValueError):
            plan(self.status, [], [], [], "current-main", now=self.now)


if __name__ == "__main__":
    unittest.main()
