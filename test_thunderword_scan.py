import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
TXID = "a" * 64
MARKER = '{"schema":"chisel-archive-layout-v2","pathBase":"root"}'
ADDRESS = "1111111111111111111114oLvT2"


class ThunderwordLayoutTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name) / "chisel_2026"
        self.root.mkdir()
        for name in ("thunderword_scan.py", "archive_layout.py", "content_guard.py"):
            shutil.copyfile(SOURCE / name, self.root / name)
        self.harness = self.root / "fixture.py"
        self.harness.write_text(
            "import json, os, thunderword_scan as scanner\n"
            "scanner.get_page = lambda before: json.loads(os.environ['FIXTURE'])\n"
            "scanner.main()\n"
        )

    def run_fixture(self, *args, checked=True, fixture=None):
        import os
        if fixture is None:
            fixture = [dict(txid=TXID, vin=[], vout=[dict(scriptpubkey_address=ADDRESS)],
                            status=dict(confirmed=True, block_height=1000,
                                        block_hash="b"*64, block_time=int(datetime(
                                            2026, 12, 17, tzinfo=timezone.utc).timestamp())))]
        return subprocess.run([sys.executable, str(self.harness), *args], cwd=self.root,
                              env={**os.environ, "FIXTURE": json.dumps(fixture)}, text=True,
                              capture_output=True, check=checked)

    def test_v2_preview_write_and_repeat(self):
        (self.root / "archive-layout.json").write_text(MARKER)
        rel = f"bitcoin/1/1000/{TXID}.json"
        lines = self.run_fixture().stdout.splitlines()
        self.assertEqual(json.loads(lines[0])["path"], rel)
        self.assertFalse((self.root / rel).exists())
        written = self.run_fixture("--write").stdout.splitlines()
        self.assertEqual(json.loads(written[-1])["written"], 1)
        saved = (self.root / rel).read_bytes()
        self.assertEqual(json.loads(saved)["txid"], TXID)
        repeat = self.run_fixture("--write").stdout.splitlines()
        self.assertTrue(json.loads(repeat[0])["exists"])
        self.assertEqual(json.loads(repeat[-1])["written"], 0)
        self.assertEqual((self.root / rel).read_bytes(), saved)
        self.assertFalse((self.root / "data/transactions").exists())

    def test_unmigrated_archive_keeps_legacy_path(self):
        self.run_fixture("--write")
        self.assertTrue((self.root / f"data/transactions/bitcoin/1/1000/{TXID}.json").is_file())
        self.assertFalse((self.root / "bitcoin").exists())

    def test_mixed_tree_is_rejected_before_provider(self):
        (self.root / "archive-layout.json").write_text(MARKER)
        (self.root / "data/transactions/bitcoin").mkdir(parents=True)
        result = self.run_fixture("--write", checked=False, fixture={"invalid": True})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Mixed custody trees", result.stderr)
        self.assertFalse((self.root / "bitcoin").exists())


if __name__ == "__main__":
    unittest.main()
