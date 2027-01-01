import unittest
from datetime import datetime, timezone

from gallery_schedule_watchdog import plan


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 20, 0, tzinfo=timezone.utc)
        self.status = {
            "schema": "chisel-gallery-status-v1",
            "lastSuccessfulUpdate": "2027-01-01T19:45:00Z",
            "chains": {
                "bsv": {"updatedAt": "2027-01-01T18:00:00Z"},
                "mvc": {"updatedAt": "2027-01-01T19:30:00Z"},
            },
        }

    def test_dispatches_only_stale_chain_without_active_run(self):
        result = plan(self.status, [], [], [], now=self.now)
        self.assertEqual(result, {"bsv": True, "mvc": False, "pages": True})

    def test_active_run_suppresses_duplicate_dispatch(self):
        active = [{"status": "in_progress"}]
        result = plan(self.status, active, [], [], now=self.now)
        self.assertEqual(result, {"bsv": False, "mvc": False, "pages": False})

    def test_queued_run_suppresses_duplicate_dispatch(self):
        queued = [{"status": "queued"}]
        result = plan(self.status, queued, [], [], now=self.now)
        self.assertFalse(result["bsv"])

    def test_pending_run_suppresses_duplicate_dispatch(self):
        pending = [{"status": "pending"}]
        result = plan(self.status, pending, [], [], now=self.now)
        self.assertFalse(result["bsv"])

    def test_unknown_terminal_run_does_not_suppress_recovery(self):
        failed = [{"status": "completed", "conclusion": "failure"}]
        result = plan(self.status, failed, [], [], now=self.now)
        self.assertTrue(result["bsv"])

    def test_uses_chain_specific_timestamps(self):
        result = plan(self.status, [], [], [], now=self.now, stale_minutes=45)
        self.assertTrue(result["bsv"])
        self.assertFalse(result["mvc"])

    def test_pages_dispatches_when_publication_is_behind(self):
        published = [{"status": "completed", "conclusion": "success", "created_at": "2027-01-01T19:30:00Z"}]
        result = plan(self.status, [], [], published, now=self.now)
        self.assertTrue(result["pages"])

    def test_pages_dispatch_waits_for_active_ingestion(self):
        active = [{"status": "in_progress"}]
        result = plan(self.status, active, [], [], now=self.now)
        self.assertFalse(result["pages"])

    def test_pages_dispatch_waits_for_active_publication(self):
        active = [{"status": "in_progress"}]
        result = plan(self.status, [], [], active, now=self.now)
        self.assertFalse(result["pages"])

    def test_recent_failed_pages_run_is_not_retried_immediately(self):
        failed = [{"status": "completed", "conclusion": "failure", "created_at": "2027-01-01T19:55:00Z"}]
        result = plan(self.status, [], [], failed, now=self.now)
        self.assertFalse(result["pages"])

    def test_old_failed_pages_run_is_retried(self):
        failed = [{"status": "completed", "conclusion": "failure", "created_at": "2027-01-01T19:30:00Z"}]
        result = plan(self.status, [], [], failed, now=self.now)
        self.assertTrue(result["pages"])

    def test_timezone_is_required(self):
        self.status["chains"]["bsv"]["updatedAt"] = "2027-01-01T18:00:00"
        with self.assertRaises(ValueError):
            plan(self.status, [], [], [], now=self.now)


if __name__ == "__main__":
    unittest.main()
