"""Bounded read-only WhatsOnChain raw batching for the annual BSV scanner."""
import hashlib
import json
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, HTTPRedirectHandler, build_opener
from content_guard import restricted, require_available

URL = "https://api.whatsonchain.com/v1/bsv/main/txs/hex"
ID = re.compile(r"[a-f0-9]{64}")
MAX_RESPONSE = 16 * 1024 * 1024
BATCH_SIZE = 8


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_batch(ids, *, delay, deadline):
    ids = list(ids)
    if not 1 <= len(ids) <= BATCH_SIZE or len(ids) != len(set(ids)) or not all(ID.fullmatch(i) for i in ids):
        raise ValueError("Invalid BSV batch IDs")
    require_available(*ids)
    if deadline - time.monotonic() < delay + 2:
        raise TimeoutError("BSV batch deadline")
    time.sleep(delay)
    req = Request(URL, json.dumps({"txids": ids}).encode("ascii"),
                  {"Content-Type": "application/json", "Accept": "application/json",
                   "User-Agent": "Chisel-BSV/1"}, method="POST")
    with build_opener(NoRedirect()).open(req, timeout=min(15, deadline-time.monotonic())) as response:
        data = response.read(MAX_RESPONSE + 1)
    if len(data) > MAX_RESPONSE:
        raise ValueError("BSV batch exceeds response budget")
    return json.loads(data)


class RawSource:
    def __init__(self, api, ordered_ids, *, read=read_batch, batch_size=BATCH_SIZE):
        if not 1 <= batch_size <= BATCH_SIZE:
            raise ValueError("Invalid BSV batch size")
        self.batch_size = batch_size
        self.api, self.ids, self.read = api, ordered_ids, read
        self.stop, self.window_end, self.cache = False, 0, {}
        self.attempts = self.hits = self.single = 0

    def raw(self, ordinal, txid):
        require_available(txid)
        if self.ids[ordinal] != txid:
            raise ValueError("BSV batch ordinal does not match verified block inventory")
        if not self.stop and ordinal >= self.window_end:
            self.cache.clear()
            self.window_end = ordinal + self.batch_size
            ids = [t for t in self.ids[ordinal:self.window_end] if not restricted(t)]
            if len(ids) > 1:
                self.attempts += 1
                try:
                    rows = self.read(ids, delay=self.api.delay, deadline=self.api.deadline - 5)
                    if not isinstance(rows, list) or len(rows) > len(ids):
                        raise ValueError("Invalid BSV bulk response")
                    seen = set()
                    valid = {}
                    for row in rows:
                        tid = row.get("txid") if isinstance(row, dict) else None
                        if not isinstance(tid, str) or tid not in ids or tid in seen:
                            raise ValueError("Unexpected or duplicate BSV batch result")
                        seen.add(tid)
                        hex_bytes = row.get("hex")
                        if not isinstance(hex_bytes, str):
                            continue
                        try:
                            raw = bytes.fromhex(hex_bytes)
                        except ValueError:
                            continue
                        if hashlib.sha256(hashlib.sha256(raw).digest()).digest()[::-1].hex() == tid:
                            valid[tid] = raw
                    self.cache = valid
                except HTTPError as exc:
                    if exc.code == 429 or exc.code >= 500:
                        raise                  # no immediate fallback after throttling
                    self.stop = exc.code in (400, 401, 403, 404, 405)
                except TimeoutError:
                    raise                      # preserve the current ordinal on budget exhaustion
                except ValueError:
                    self.stop = True           # revert to the established paced single path
        if txid in self.cache:
            self.hits += 1
            return self.cache.pop(txid)
        self.single += 1
        return bytes.fromhex(self.api.get("/tx/" + txid + "/raw")["hex"])
