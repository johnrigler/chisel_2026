import unittest
from datetime import datetime, timezone
from pathlib import Path
from archive_layout import archive_bucket, archive_year_for_root, checked_block_stamp, PinnedBlockAPI


def ts(year, month=1, day=1):
    return int(datetime(year, month, day, tzinfo=timezone.utc).timestamp())


def header(year):
    return dict(height=7, blockHash="0"*64, merkleRoot="1"*64, timestamp=ts(year)*1000, txCount=2)


class ArchiveAdmissionTests(unittest.TestCase):
    def test_utc_boundary_and_legacy(self):
        self.assertEqual(archive_bucket(ts(2019)-1), "legacy")
        self.assertEqual(archive_bucket(ts(2019)), "2019")
        self.assertEqual(archive_bucket(ts(2025)-1), "2024")
        self.assertEqual(archive_bucket(ts(2025)), "2025")

    def test_named_archive_roots(self):
        for y in ("2019", "2024", "2025", "2026", "2027", "2031", "legacy"):
            self.assertEqual(archive_year_for_root(Path("/verified/") / ("chisel_"+y)), y)
        for name in ("chisel_2018", "chisel_20xx", "unknown"):
            with self.assertRaises(ValueError):
                archive_year_for_root(Path(name))

    def test_mismatch_and_invalid_fields(self):
        for data, height, bucket in (
            (header(2024), 7, "2025"),
            (header(2024), 8, "2024"),
            ({**header(2025), "timestamp": True}, 7, "2025"),
            ({**header(2025), "blockHash": "bad"}, 7, "2025"),
        ):
            with self.assertRaises(ValueError):
                checked_block_stamp(data, height, bucket)

    def test_matching_headers_each_year(self):
        for year in (2019, 2024, 2025, 2026):
            self.assertEqual(checked_block_stamp(header(year), 7, str(year)), ts(year))
        self.assertEqual(checked_block_stamp(header(2018), 7, "legacy"), ts(2018))

    def test_reuses_exact_header_without_second_provider_request(self):
        class Fake:
            def __init__(self):
                self.paths = []
            def get(self, path):
                self.paths.append(path)
                return []
        api = Fake()
        old = header(2025)
        pinned = PinnedBlockAPI(api, 7, old)
        self.assertEqual(pinned.get("/block/7"), old)
        pinned.get("/block/7")["height"] = 8
        self.assertEqual(pinned.get("/block/7")["height"], 7)
        pinned.get("/block/7/tx")
        self.assertEqual(api.paths, ["/block/7/tx"])


if __name__ == "__main__":
    unittest.main()
