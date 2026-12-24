#!/usr/bin/env python3
"""Bounded address discovery for the Bitcoin Main Thunderword.

Read only public data, verify transaction bytes, preserve annual custody.
No block completeness claims and no keys or broadcast.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.request import Request, urlopen

from archive_layout import active_path_base, ledger_root, raw_path, stage_transaction

ADDRESS = "1111111111111111111114oLvT2"
SCRIPT = "76a914" + "00" * 20 + "88ac"
BASE = "https://mempool.space/api"
CHECKPOINT = Path("data/coverage/bitcoin/thunderword.json")
CATALOG = Path("data/index/portal.index.json")
MANIFEST = Path("data/manifest.json")
MAX_RAW = 4_000_000

from content_guard import restricted, require_available


def hashid(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Invalid hash")
    return value

def dsha(raw):
    return hashlib.sha256(hashlib.sha256(raw).digest()).digest()

class Reader:
    def __init__(self, raw):
        self.raw, self.pos = raw, 0
    def take(self, n):
        if n < 0 or self.pos + n > len(self.raw):
            raise ValueError("Truncated transaction")
        result = self.raw[self.pos:self.pos+n]
        self.pos += n
        return result
    def num(self, n):
        return int.from_bytes(self.take(n), "little")
    def compact(self):
        tag = self.num(1)
        if tag < 253:
            return tag
        n = self.num({253:2,254:4,255:8}[tag])
        if n < {253:253,254:65536,255:4294967296}[tag]:
            raise ValueError("Noncanonical CompactSize")
        return n
    def script(self):
        return self.take(self.compact())

def pushes(raw):
    r = Reader(raw)
    out = []
    while r.pos < len(raw):
        opcode = r.num(1)
        if opcode <= 75:
            size = opcode
        elif opcode in (76,77,78):
            size = r.num(1 << (opcode-76))
        else:
            return out
        out.append(r.take(size))
    return out

def decode(raw):
    if len(raw) > MAX_RAW:
        raise ValueError("Bitcoin transaction exceeds wire limit")
    r = Reader(raw)
    version = r.take(4)
    witness = raw[r.pos:r.pos+2] == b"\0\1"
    if witness:
        r.take(2)
    start = r.pos
    count = r.compact()
    if not 1 <= count <= len(raw)//41:
        raise ValueError("Invalid input count")
    vin, vout = [], []
    for _ in range(count):
        prev, script, seq = r.take(36), r.script(), r.num(4)
        item = {"txid":prev[:32][::-1].hex(),"vout":int.from_bytes(prev[32:],"little"),
                "scriptSig":{"hex":script.hex()},"sequence":seq}
        if prev == b"\0"*32+b"\xff"*4:
            item["coinbase"] = script.hex()
        vin.append(item)
    count = r.compact()
    if not 1 <= count <= len(raw)//9:
        raise ValueError("Invalid output count")
    for n in range(count):
        sat, script = r.num(8), r.script()
        if sat > 21_000_000*100_000_000:
            raise ValueError("Invalid output value")
        spk = {"hex":script.hex()}
        if spk["hex"] == SCRIPT:
            spk.update(type="pubkeyhash", addresses=[ADDRESS])
        if script.startswith(b"\x6a"):
            spk["type"] = "nulldata"
            try:
                spk["asm"] = "OP_RETURN " + " ".join(p.hex() for p in pushes(script[1:]))
            except ValueError:
                pass
        vout.append({"n":n,"valueSat":sat,"value":sat/100000000,"scriptPubKey":spk})
    end = r.pos
    if witness:
        nonempty = False
        for item in vin:
            count = r.compact()
            if count > len(raw)-r.pos:
                raise ValueError("Invalid witness count")
            item["txinwitness"] = [r.script().hex() for _ in range(count)]
            nonempty |= bool(count)
        if not nonempty:
            raise ValueError("Superfluous witness encoding")
    lock = r.take(4)
    if r.pos != len(raw):
        raise ValueError("Trailing transaction bytes")
    stripped = version + raw[start:end] + lock
    return {"coin":"bitcoin","txid":dsha(stripped)[::-1].hex(),
            "wtxid":dsha(raw)[::-1].hex(),"txidAlgorithm":"sha256d-stripped" if witness else "sha256d",
            "version":int.from_bytes(version,"little",signed=True),"size":len(raw),
            "hex":raw.hex(),"vin":vin,"vout":vout,"locktime":int.from_bytes(lock,"little")}

class API:
    def __init__(self, delay=.25, seconds=100):
        self.delay, self.deadline = delay, time.monotonic()+seconds
    def get(self, path, binary=False):
        remaining = self.deadline-time.monotonic()
        if remaining < 2+self.delay:
            raise TimeoutError("Slice time budget reached; checkpoint unchanged")
        time.sleep(self.delay)
        with urlopen(Request(BASE+path, headers={"User-Agent":"Chisel-Thunderword/1",
                    "Accept":"application/octet-stream" if binary else "application/json"}),
                    timeout=min(15,remaining-self.delay)) as r:
            raw = r.read((MAX_RAW if binary else 24*1024*1024)+1)
        if len(raw) > (MAX_RAW if binary else 24*1024*1024):
            raise ValueError("Provider response exceeds size bound")
        return raw if binary else json.loads(raw)
    def page(self, cursor):
        suffix = "/"+hashid(cursor) if cursor else ""
        rows = self.get("/address/"+ADDRESS+"/txs/chain"+suffix)
        if not isinstance(rows,list) or len(rows)>25:
            raise ValueError("Unexpected confirmed history page")
        seen=set()
        for row in rows:
            txid=hashid(row.get("txid"))
            status=row.get("status",{})
            if txid in seen or txid==cursor or status.get("confirmed") is not True:
                raise ValueError("Invalid history pagination")
            seen.add(txid)
            hashid(status.get("block_hash"))
            for field in ("block_height","block_time"):
                if type(status.get(field)) is not int or status[field]<=0:
                    raise ValueError("Missing confirmed block metadata")
        return rows

def text_summary(tx):
    parts=[]
    for out in tx["vout"]:
        script=bytes.fromhex(out["scriptPubKey"]["hex"])
        if script[:1]!=b"\x6a":
            continue
        try:
            data=b"".join(pushes(script[1:]))
            text=data.decode("utf-8")
            if text and all(c.isprintable() or c in "\r\n\t" for c in text):
                parts.append(text)
        except (UnicodeError,ValueError):
            continue
    return "\n".join(parts)[:4096]

def get_record(api, row):
    txid=hashid(row["txid"])
    require_available(txid)
    tx=decode(api.get("/tx/"+txid+"/raw",binary=True))
    if tx["txid"]!=txid:
        raise ValueError("Raw TXID does not match requested history item")
    status=row["status"]
    # A history API may return spends too. Only retain actual marker outputs.
    if not any(out["scriptPubKey"]["hex"]==SCRIPT for out in tx["vout"]):
        return None
    tx.update(txidVerified=True, blockHeight=status["block_height"],
              blockHash=status["block_hash"],blockTime=status["block_time"],
              source=BASE,selectionReasons=["main-thunderword"])
    return tx

def load_checkpoint(root):
    p=root/CHECKPOINT
    if not p.exists():
        return {"schema":"chisel-thunderword-cursor-v1","coin":"bitcoin","address":ADDRESS,
                "backfillCursor":None,"backfillComplete":False,"headAnchor":None,
                "headCursor":None,"headCandidate":None}
    state=json.loads(p.read_text())
    if state.get("schema")!="chisel-thunderword-cursor-v1" or state.get("coin")!="bitcoin" or state.get("address")!=ADDRESS:
        raise ValueError("Wrong checkpoint")
    for field in ("backfillCursor","headAnchor","headCursor","headCandidate"):
        if state.get(field) is not None:
            hashid(state[field])
    return state

def plan_page(root,api,mode):
    year=int(root.name.removeprefix("chisel_"))
    state=load_checkpoint(root)
    if mode=="backfill" and state["backfillComplete"]:
        return state,[],0
    cursor=state["backfillCursor" if mode=="backfill" else "headCursor"]
    rows=api.page(cursor)
    anchor=state.get("headAnchor")
    candidate=state.get("headCandidate")
    require_available(cursor, anchor, candidate)
    eligible=[row for row in rows if not restricted(row["txid"])]
    if mode=="head" and not cursor and eligible:
        candidate=eligible[0]["txid"]
    records=[]
    examined=0
    reached=False
    last=None
    for row in rows:
        txid=row["txid"]
        # Stop at the previously committed head, not at any arbitrary known TXID.
        if mode=="head" and anchor and txid==anchor:
            reached=True
            break
        stamp=row["status"]["block_time"]
        row_year=datetime.fromtimestamp(stamp,timezone.utc).year
        if mode=="backfill" and row_year<year:
            reached=True
            break
        examined+=1
        if restricted(txid):
            continue
        last=txid
        if row_year==year:
            tx=get_record(api,row)
            if tx is not None:
                records.append(tx)
    if rows and not last and not reached and not eligible:
        raise ValueError("Content unavailable; no unrestricted continuation boundary.")
    # Bootstrap only one head page; historical cursor owns all earlier pages.
    if mode=="head" and anchor is None:
        reached=True
    if mode=="backfill":
        if not state.get("headAnchor") and not state.get("headCandidate") and eligible and cursor is None:
            state["headAnchor"]=eligible[0]["txid"]
        if last:
            state["backfillCursor"]=last
        if reached or len(rows)<25:
            state["backfillComplete"]=True
    else:
        if reached or len(rows)<25:
            # An absent anchor after paginating to the end is an explicit error.
            if state.get("headAnchor") and not reached and candidate!=state["headAnchor"]:
                raise ValueError("Head anchor disappeared; reconcile history before advancing")
            state["headAnchor"]=candidate or state.get("headAnchor")
            state["headCursor"]=state["headCandidate"]=None
        else:
            state["headCursor"]=last
            state["headCandidate"]=candidate
    return state,records,examined

def atomic_write(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    if any(p.is_symlink() for p in [path,*path.parents]):
        raise ValueError("Symlink in archive path")
    if path.exists() and path.read_bytes()==payload:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        f.write(payload)
    try:
        tmp.chmod(0o644)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def json_bytes(doc):
    return (json.dumps(doc,ensure_ascii=True,indent=2)+"\n").encode()

def preserve(root,state,records):
    path_base=active_path_base(root)
    custody=ledger_root("bitcoin",path_base)
    index=json.loads((root/CATALOG).read_text())
    manifest=json.loads((root/MANIFEST).read_text())
    rows={(row["coin"],row["txid"]):row for row in index["transactions"]}
    if len(rows)!=len(index["transactions"]):
        raise ValueError("Existing catalog contains duplicate identities")
    changed=0
    with tempfile.TemporaryDirectory(prefix="chisel-thunderword-") as tmp:
        stage=Path(tmp)
        for tx in records:
            require_available(tx["txid"])
            key=("bitcoin",tx["txid"])
            old=rows.get(key)
            if old:
                if old.get("archivePathBase","data")!=path_base:
                    raise ValueError("Existing catalog disagrees with Bitcoin custody layout")
                base=root if path_base=="root" else root/"data"
                path=base/old["rawPath"]
                if not path.is_relative_to(root/custody) or path.resolve()!=path or not path.is_file():
                    raise ValueError("Existing catalog custody missing or outside Bitcoin path")
                prior=json.loads(path.read_text())
                if prior.get("hex")!=tx["hex"] or prior.get("blockHash")!=tx["blockHash"]:
                    raise ValueError("Existing Bitcoin custody differs")
                continue
            rel=stage_transaction(root,stage,tx)
            text=text_summary(tx)
            summary={"txid":tx["txid"],"coin":"bitcoin","ticker":"BTC",
                     "blockTime":tx["blockTime"],"blockHeight":tx["blockHeight"],
                     "transactionBytes":tx["size"],"title":text.splitlines()[0][:120] if text else "Bitcoin Main Thunderword",
                     "thunderwordAddress":ADDRESS}
            if text:
                summary["opReturnText"]=text
            rows[key]={"txid":tx["txid"],"coin":"bitcoin","ticker":"BTC","sourceId":"bitcoin",
                       "rawPath":raw_path(rel,path_base),"archivePathBase":path_base,"streamLabel":"Bitcoin Main Thunderword",
                       "summary":summary}
            changed+=1
        for path in stage.rglob("*.json"):
            atomic_write(root/path.relative_to(stage),path.read_bytes())
        if changed:
            index["transactions"]=list(rows.values())
            manifest["records"]=len(rows)
            atomic_write(root/CATALOG,json_bytes(index))
            atomic_write(root/MANIFEST,json_bytes(manifest))
        atomic_write(root/CHECKPOINT,json_bytes(state))
    return changed

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,default=Path(__file__).resolve().parent)
    p.add_argument("--mode",choices=["head","backfill"],default="backfill")
    p.add_argument("--seconds",type=int,default=100)
    p.add_argument("--apply",action="store_true")
    args=p.parse_args()
    root=args.archive.resolve()
    if not re.fullmatch(r"chisel_\d{4}",root.name) or not 15<=args.seconds<=150:
        p.error("Expected chisel_YYYY and 15–150 seconds")
    state,records,examined=plan_page(root,API(seconds=args.seconds),args.mode)
    changed=preserve(root,state,records) if args.apply else 0
    print(json.dumps({"mode":args.mode,"examined":examined,"selected":len(records),
                      "newRecords":changed,"applied":args.apply,"checkpoint":state},indent=2))

if __name__=="__main__":
    main()
