#!/usr/bin/env python3
"""Bounded BSV forward selection; independently verify retained native bytes."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
from archive_layout import stage_native_transaction
import tempfile
import shutil

ROOT = Path(__file__).resolve().parent
BASE = "https://api.whatsonchain.com/v1/bsv/main"
CURSOR = ROOT / "data/coverage/bsv/forward.json"
ANCHOR = 976666
HASH = re.compile(r"[0-9a-f]{64}")
MAX_RAW = 80 * 1024 * 1024


def get(path, binary=False):
    time.sleep(.4)
    with urlopen(Request(BASE+path, headers={"User-Agent":"Chisel-BSV-forward/1"}), timeout=15) as response:
        limit = MAX_RAW if binary else 4 * 1024 * 1024
        data = response.read(limit+1)
    if len(data)>limit:
        raise ValueError("Provider response exceeds byte budget")
    return data if binary else json.loads(data)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
    temp.replace(path)


def main():
    state=json.loads(CURSOR.read_text()) if CURSOR.exists() else {"nextHeight":ANCHOR,"nextOrdinal":0}
    tip=get("/chain/info")
    height, ordinal=state["nextHeight"],state["nextOrdinal"]
    if tip.get("chain")!="main":
        raise ValueError("Not BSV mainnet")
    if height>int(tip["blocks"])-6:
        print("Confirmed tip reached",height,flush=True)
        return
    block=get("/block/height/"+str(height))
    bh=block["hash"]; stamp=int(block["time"])
    count=int(block.get("txcount",block.get("num_tx",0)))
    if block["height"]!=height or not HASH.fullmatch(bh) or count<1 or not 0<=ordinal<count:
        raise ValueError("Invalid BSV block inventory")
    if datetime.fromtimestamp(stamp,timezone.utc).year!=int(ROOT.name.removeprefix("chisel_")):
        raise ValueError("Archive year boundary")
    if ordinal and state.get("blockHash")!=bh:
        raise ValueError("Partial block hash changed")
    deadline=time.monotonic()+100
    ids=block.get("tx") or []
    manifest_path=ROOT/"data/manifest.json"
    index_path=ROOT/"data/index/portal.index.json"
    index=json.loads(index_path.read_text())
    manifest=json.loads(manifest_path.read_text())
    rows={(r["coin"],r["txid"]):r for r in index["transactions"]}
    with tempfile.TemporaryDirectory(prefix="chisel-bsv-") as tmp:
        stage=Path(tmp)
        end=ordinal
        retained=0
        for i in range(ordinal,min(count,ordinal+40)):
            if time.monotonic()>deadline:
                break
            if i<len(ids):
                txid=ids[i]
                tx=get("/tx/hash/"+txid)
            else:
                tx=get(f"/block/height/{height}/txindex/{i}")
                txid=tx.get("txid","")
            if not HASH.fullmatch(txid) or tx.get("txid")!=txid or tx.get("blockhash")!=bh:
                raise ValueError("Transaction identity or block mismatch")
            if i and (int(tx.get("size",0))>=1024 or any(
                str(o.get("scriptPubKey",{}).get("hex","")).startswith(("6a","006a"))
                for o in tx.get("vout",[]))):
                if ("bsv",txid) not in rows:
                    raw=get("/tx/"+txid+"/bin",binary=True)
                    if hashlib.sha256(hashlib.sha256(raw).digest()).digest()[::-1].hex()!=txid:
                        raise ValueError("BSV wire TXID mismatch")
                    record={"coin":"bsv","txid":txid,"size":len(raw),"version":tx["version"],
                            "blockHeight":height,"blockHash":bh,"blockTime":stamp,
                            "blockOrdinal":i,"source":BASE,"txidVerified":True,"txidAlgorithm":"sha256d",
                            "selectionReasons":["size-or-data-output"]}
                    rel=stage_native_transaction(ROOT,stage,record|{"hex":raw.hex()})
                    rows[("bsv",txid)]={"coin":"bsv","txid":txid,"ticker":"BSV","sourceId":"bsv",
                        "rawPath":rel.relative_to("data").as_posix(),"streamLabel":"BSV forward archive",
                        "summary":{"coin":"bsv","txid":txid,"ticker":"BSV","title":"BSV transaction",
                                   "blockHeight":height,"blockTime":stamp,"transactionBytes":len(raw)}}
                    # Preserve readable provider preview only when it is actual valid UTF-8.
                    from thunderword_ingest import text_summary
                    try:
                        text=text_summary(tx)
                    except (ValueError, KeyError, TypeError):
                        text=""
                    if text:
                        rows[("bsv",txid)]["summary"]["opReturnText"]=text
                    retained+=1
            end=i+1
        if end==ordinal:
            return
        if get("/block/height/"+str(height))["hash"]!=bh:
            raise ValueError("BSV block changed during scan")
        for item in stage.rglob("*"):
            if item.is_file():
                dest=ROOT/item.relative_to(stage)
                if any(p.is_symlink() for p in (dest,*dest.parents)):
                    raise ValueError("Symlink in archive")
                dest.parent.mkdir(parents=True,exist_ok=True)
                if not dest.exists():
                    shutil.copyfile(item,dest)
        index["transactions"]=list(rows.values())
        manifest["records"]=len(rows)
        if retained:
            save(index_path,index);save(manifest_path,manifest)
        next_state={"nextHeight":height+1 if end==count else height,
                    "nextOrdinal":0 if end==count else end,
                    "blockHash":bh,"lastExaminedHeight":height,
                    "lastExaminedOrdinal":end,"observedTip":int(tip["blocks"]),
                    "scope":"Provider position scan; retained native bytes TXID-verified; not a complete Merkle receipt"}
        save(CURSOR,next_state)
        print(json.dumps({"height":height,"examined":end-ordinal,"retained":retained,**next_state}),flush=True)


if __name__=="__main__":
    main()
