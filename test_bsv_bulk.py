import hashlib
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from bsv_bulk import RawSource
from selective_scan import select_slice


def txid(raw):
    return hashlib.sha256(hashlib.sha256(raw).digest()).digest()[::-1].hex()


class FakeAPI:
    delay = 1.1
    deadline = float("inf")
    def __init__(self, data):
        self.data, self.paths = data, []
    def get(self, path):
        self.paths.append(path)
        return {"hex": self.data[path.split("/")[2]].hex()}


class BatchTests(TestCase):
    def setUp(self):
        self.data = {txid(x): x for x in (b"fixture A", b"fixture B", b"fixture C")}
        self.ids = list(self.data)
        self.api = FakeAPI(self.data)
    def test_no_duplicate_calls_and_unsorted_response(self):
        ids = self.ids
        calls = []
        def read(items, **kwargs):
            calls.append(items)
            self.assertEqual(kwargs["delay"], 1.1)
            return [{"txid": t, "hex": self.data[t].hex()} for t in reversed(items)]
        s = RawSource(self.api, ids, read=read)
        self.assertEqual([s.raw(i, t) for i,t in enumerate(ids)], list(self.data.values()))
        self.assertEqual(calls, [ids])
        self.assertEqual((s.hits,s.single,self.api.paths),(3,0,[]))
    def test_bad_and_missing_bytes_fall_back_to_single(self):
        a,b,c=self.ids
        def read(*a,**k):
            return [{"txid": b,"hex":self.data[b].hex()}, {"txid": c,"hex":"0000"}]
        s=RawSource(self.api,self.ids,read=read)
        self.assertEqual([s.raw(i,t) for i,t in enumerate(self.ids)], list(self.data.values()))
        self.assertEqual(s.hits,1)
        self.assertEqual(len(self.api.paths),2)
    def test_429_no_single_and_no_ordinal_advance(self):
        def read(*a,**k):
            raise HTTPError("https://example.invalid",429,"rate limited",{},None)
        s=RawSource(self.api,self.ids,read=read)
        c=select_slice(self.ids,s.raw,lambda _:[],lambda _:None,stop_on_rate_limit=True)
        self.assertEqual((c["stop"],c["nextOrdinal"],c["unavailable"]),("provider-rate-limit",0,[]))
        self.assertEqual(self.api.paths,[])
    def test_restricted_id_not_requested(self):
        a,b,c=self.ids
        def read(items,**kw):
            self.assertEqual(items,[a,c])
            return [{"txid":t,"hex":self.data[t].hex()} for t in items]
        with patch("bsv_bulk.restricted", side_effect=lambda t:t==b):
            s=RawSource(self.api,self.ids,read=read)
            self.assertEqual(s.raw(0,a),self.data[a])
            self.assertEqual(s.raw(2,c),self.data[c])
        self.assertEqual(self.api.paths,[])

    def test_single_only_policy_never_calls_bulk(self):
        def forbidden(*a, **k):
            self.fail("Conservative pacing must never call the bulk endpoint")
        s = RawSource(self.api, self.ids, read=forbidden, batch_size=1)
        self.assertEqual([s.raw(i, t) for i, t in enumerate(self.ids)], list(self.data.values()))
        self.assertEqual((s.attempts, s.hits, s.single), (0, 0, 3))

    def test_timeout_keeps_ordinal_retryable(self):
        def fetch(i, t):
            if i == 1:
                raise TimeoutError("request budget")
            return {"txid": t, "hex": self.data[t].hex(), "size": len(self.data[t])}
        c = select_slice(self.ids, fetch, lambda _: [], lambda _: None, stop_on_rate_limit=True)
        self.assertEqual((c["stop"], c["nextOrdinal"], c["verified"], c["unavailable"]),
                         ("scan-budget", 1, 1, []))

    def test_retry_after_is_logged_without_untrusted_header_values(self):
        for header, expected in (("120", 120), ("Thu, 24 Dec 2026 18:00:00 GMT", "2026-12-24T18:00:00+00:00"),
                                 ("arbitrary untrusted value", None)):
            def fetch(i, t):
                raise HTTPError("https://example.invalid", 429, "limited", {"Retry-After": header}, None)
            c = select_slice(self.ids, fetch, lambda _: [], lambda _: None, stop_on_rate_limit=True)
            self.assertEqual((c["nextOrdinal"], c["providerRetryAfter"]), (0, expected))

    def test_bulk_timeout_does_not_fall_back(self):
        def read(*a, **k):
            raise TimeoutError("batch deadline")
        s = RawSource(self.api, self.ids, read=read)
        with self.assertRaises(TimeoutError):
            s.raw(0, self.ids[0])
        self.assertEqual(self.api.paths, [])
