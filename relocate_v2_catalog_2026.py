"""Apply the audited physical relocation map to the original 2026 Portal rows."""
import argparse
import json
from pathlib import Path,PurePosixPath
import sys
from refresh_v2_custody import dump, physical_identity, row_identity

def index_map(plan):
    if plan.get("year")!=2026 or plan.get("schema")!="chisel-archive-v2-relocation-plan-v1" or plan.get("issues"):
        raise ValueError("Wrong or blocked 2026 relocation plan")
    reverse={}
    for destination,sources in plan["groups"].items():
        for source,mode,oid in sources:
            if source in reverse or mode!="100644":
                raise ValueError("Repeated or non-public-format catalog source")
            reverse[source]=destination
    return reverse

def migrate(doc,reverse):
    allocated=set()
    rows=doc if isinstance(doc,list) else doc["transactions"]
    for row in rows:
        key=row_identity(row)
        if key in allocated:
            raise ValueError("Duplicate Portal identity")
        allocated.add(key)
        old=row.get("rawPath")
        if row.get("archivePathBase","data")!="data" or not isinstance(old,str):
            raise ValueError("Unrecognized original Portal path")
        if PurePosixPath(old).as_posix()!=old or ".." in PurePosixPath(old).parts or old.startswith("/"):
            raise ValueError("Unsafe original Portal path")
        target=reverse.get("data/"+old)
        if target is None or physical_identity(target)!=key:
            raise ValueError("Original Portal row has no exact custody mapping")
        block=(row.get("summary") or {}).get("blockHeight")
        if type(block) is int and block!=int(PurePosixPath(target).parts[-2]):
            raise ValueError("Portal row disagrees with audited block")
        row.update(rawPath=target,archiveYear=2026,archivePathBase="root")
    return len(rows)

def main(a):
    root=a.root.resolve(strict=True)
    if root.name!="chisel_2026" or not root.is_dir():
        raise ValueError("Expected private 2026 candidate root")
    reverse=index_map(json.loads(a.plan.read_text()))
    paths=[(root/"data/index/portal.index.json",True)]
    paths += [(p,False) for p in sorted((root/"data/index/selected").glob("*.json"))]
    results=[]
    # Validate every row before replacing any index, leaving no half-migration.
    for p,is_main in paths:
        if p.resolve(strict=True)!=p:
            raise ValueError("Unverified catalog source path")
        data=json.loads(p.read_text())
        count=migrate(data,reverse)
        if is_main and count!=a.expected:
            raise ValueError("Unexpected source Portal count")
        results.append((p,data,count))
    for p,data,_ in results:dump(p,data)
    print(json.dumps({"catalogCount":len(results),"rows":sum(n for _,_,n in results)}))

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",required=True,type=Path)
    ap.add_argument("--plan",required=True,type=Path)
    ap.add_argument("--expected",required=True,type=int)
    try:main(ap.parse_args())
    except (ValueError,KeyError,OSError,TypeError) as e:
        print(json.dumps({"status":"catalog-relocation-held","reason":str(e) if type(e)is ValueError else type(e).__name__}))
        raise SystemExit(2)
