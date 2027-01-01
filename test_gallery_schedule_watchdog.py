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

    def test_dispatches_only_stale_chain_without_active_run(self):
        result = plan(self.status, [], [], now=self.now)
        self.assertEqual(result, {"bsv": True, "mvc": False})

    def test_active_run_suppresses_duplicate_dispatch(self):
        active = [{"status": "in_progress"}]
        result = plan(self.status, active, [], now=self.now)
        self.assertEqual(result, {"bsv": False, "mvc": False})

    def test_queued_run_suppresses_duplicate_dispatch(self):
        queued = [{"status": "queued"}]
        result = plan(self.status, queued, [], now=self.now)
        self.assertFalse(result["bsv"])

    def test_pending_run_suppresses_duplicate_dispatch(self):
        pending = [{"status": "pending"}]
        result = plan(self.status, pending, [], now=self.now)
        self.assertFalse(result["bsv"])

    def test_unknown_terminal_run_does_not_suppress_recovery(self):
        failed = [{"status": "completed", "conclusion": "failure"}]
        result = plan(self.status, failed, [], now=self.now)
        self.assertTrue(result["bsv"])

    def test_uses_chain_specific_timestamps(self):
        result = plan(self.status, [], [], now=self.now, stale_minutes=45)
        self.assertTrue(result["bsv"])
        self.assertFalse(result["mvc"])

    def test_timezone_is_required(self):
        self.status["chains"]["bsv"]["updatedAt"] = "2027-01-01T18:00:00"
        with self.assertRaises(ValueError):
            plan(self.status, [], [], now=self.now)


if __name__ == "__main__":
    unittest.main()
