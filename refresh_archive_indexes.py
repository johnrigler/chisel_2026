#!/usr/bin/env python3
"""Build derived custody lookup and annual catalog. No network or raw writes."""
import argparse
from collections import defaultdict, Counter
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from urllib.parse import quote

TXID = re.compile(r'(?:0x)?([0-9a-f]{64})', re.I)
MARK = '<!-- chisel-custody-directory-v1 -->'
TICKERS = {'mvc':'SPACE','bsv':'BSV','litecoin':'LTC','digibyte':'DGB','ravencoin':'RVN','bitcoin':'BTC','dogecoin':'DOGE','ecash':'XEC','evm':'POL'}

def emit(path, content):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Symlink destination: ' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding='utf-8') != content:
        path.write_text(content, encoding='utf-8')

def dump(path, value):
    emit(path, json.dumps(value, ensure_ascii=False, separators=(',', ':')) + '\n')

def identity(rel):
    p = PurePosixPath(rel)
    if len(p.parts) < 4 or p.parts[:2] != ('data','transactions') or p.suffix not in ('.json','.tx'):
        return None
    m = TXID.fullmatch(p.stem)
    coin = p.parts[2]
    if not m or not re.fullmatch(r'[a-z0-9_-]+(?:\.old)?', coin):
        return None
    return coin.removesuffix('.old'), m[1].lower()

def dated(raw, year):
    summary = raw.get('summary') or {}
    if summary.get('blockTimeEstimated') or raw.get('blockTimeEstimated'):
        return None
    stamp = next((v for v in (summary.get('blockTime'),raw.get('blockTime'),raw.get('blocktime')) if type(v) in (int,float) and v > 0),None)
    try:
        return stamp if datetime.fromtimestamp(stamp, timezone.utc).year == year else None
    except (ValueError, OverflowError, OSError, TypeError):
        return None

def order_path(rel):
    p=PurePosixPath(rel)
    return (p.suffix != '.tx',p.parts[2].endswith('.old'),len(p.parts),rel)

def merge_curated(root, tracked, groups, rows, year):
    """Merge explicitly selected, preserved transaction rows; never select bulk activity."""
    selected = set()
    positions = {}
    for i, row in enumerate(rows):
        summary = row.get('summary') or {}
        positions[(row.get('coin') or summary.get('coin'), row.get('txid') or summary.get('txid'))] = i
    changes = 0
    for rel in sorted(p for p in tracked if re.fullmatch(r'data/index/selected/[a-z0-9_-]+\.json', p)):
        path = root / rel
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError('Symlink in curated selection: '+rel)
        doc = json.loads(path.read_text(encoding='utf-8'))
        if doc.get('schema') != 'chisel-curated-portal-selection-v1' or not isinstance(doc.get('transactions'), list):
            raise ValueError('Invalid curated selection: '+rel)
        for row in doc['transactions']:
            coin, txid = row.get('coin'), row.get('txid')
            key = (coin,txid)
            rawpath = 'data/' + str(row.get('rawPath') or '')
            summary = row.get('summary') or {}
            if key in selected or rawpath not in groups.get(key, []) or summary.get('coin') != coin or summary.get('txid') != txid:
                raise ValueError('Invalid, duplicate or unpreserved curated record: '+str(key))
            raw = json.loads((root/rawpath).read_text()) if rawpath.endswith('.json') else __import__('native_custody').read_native_metadata(root/rawpath)
            if (raw.get('txid') != txid or raw.get('txidVerified') is not True or
                dated(raw, year) is None or dated(raw,year) != summary.get('blockTime') or
                raw.get('blockHeight') != summary.get('blockHeight')):
                raise ValueError('Curated record identity/time not verified: '+txid)
            selected.add(key)
            if key in positions:
                previous = rows[positions[key]]
                merged = {**previous, **row, 'summary':{**(previous.get('summary') or {}), **summary}}
                if merged != previous:
                    rows[positions[key]] = merged
                    changes += 1
            else:
                positions[key] = len(rows)
                rows.append(row)
                changes += 1
    return changes


def refresh(root, rebuild_portal=False):
    year = int(root.name.removeprefix('chisel_'))
    tracked = subprocess.check_output(['git','-C',str(root),'ls-files','-z']).decode().split('\0')
    groups = defaultdict(list)
    for rel in tracked:
        key = identity(rel)
        if key:
            p = root / rel
            if not p.is_file() or any(x.is_symlink() for x in (p,*p.parents)):
                raise ValueError('Missing or symlinked tracked transaction: '+rel)
            groups[key].append(rel)
    index_path = root / 'data/index/portal.index.json'
    manifest_path = root / 'data/manifest.json'
    index = json.loads(index_path.read_text())
    manifest = json.loads(manifest_path.read_text())
    rows = index if isinstance(index,list) else index['transactions']
    curated_changes = merge_curated(root, tracked, groups, rows, year)
    keys = set()
    shards = defaultdict(list)
    issue = Counter()
    if curated_changes: issue['changedCuratedRows'] = curated_changes
    for row in rows:
        s = row.get('summary') or {}
        match = TXID.fullmatch(str(row.get('txid') or s.get('txid') or ''))
        if match:
            keys.add((row.get('coin') or s.get('coin'),match[1].lower()))
    for (coin,txid),paths in sorted(groups.items()):
        paths.sort(key=order_path)
        item = {'coin':coin,'txid':txid,'paths':[p.removeprefix('data/') for p in paths]}
        shards[txid[:2]].append(item)
        if len(paths)>1: issue['duplicatePaths']+=1
        if not rebuild_portal or (coin,txid) in keys: continue
        for rel in paths:
            if PurePosixPath(rel).parts[2] != coin: continue
            try:
                raw=json.loads((root/rel).read_text()) if not rel.endswith('.tx') else __import__('native_custody').read_native_metadata(root/rel)
                if not isinstance(raw,dict): raise ValueError('not an object')
                match=TXID.fullmatch(str(raw.get('txid') or raw.get('hash') or ''))
                if not match or match[1].lower()!=txid: raise ValueError('identity mismatch')
                stamp=dated(raw,year)
                if stamp is None: raise ValueError('unknown or wrong year')
            except (OSError,ValueError,TypeError,AttributeError):
                continue
            ticker=TICKERS.get(coin,coin.upper())
            s={'txid':txid,'coin':coin,'ticker':ticker,'blockTime':stamp,'title':ticker+' transaction'}
            height=raw.get('blockHeight',raw.get('blockheight'))
            if type(height) is int: s['blockHeight']=height
            if type(raw.get('size')) is int: s['transactionBytes']=raw['size']
            rows.append({'txid':txid,'coin':coin,'ticker':ticker,'sourceId':coin,'rawPath':rel.removeprefix('data/'),'streamLabel':ticker+' archive','summary':s})
            keys.add((coin,txid)); issue['addedPortalRows']+=1
            break
        else: issue['notEligibleForPortal']+=1
    base=root/'data/index/custody'
    for n in range(256):
        prefix=f'{n:02x}'
        dump(base/(prefix+'.json'),{'schema':'chisel-custody-shard-v1','year':year,'prefix':prefix,'records':shards[prefix]})
    dump(base/'manifest.json',{'schema':'chisel-custody-v1','year':year,'records':len(groups),'files':sum(map(len,groups.values())),'shardPattern':'{prefix}.json','portalRows':len(rows),'observations':dict(issue),'scope':'Tracked paths; not consensus verification or complete ledger coverage'})
    if issue['addedPortalRows'] or curated_changes:
        dump(index_path,index)
    if manifest.get('records')!=len(rows) and not manifest.get('pages'):
        manifest['records']=len(rows); dump(manifest_path,manifest)
    dirs=defaultdict(set)
    for rels in groups.values():
        for rel in rels:
            p=PurePosixPath(rel)
            dirs[str(p.parent)].add(p.name)
            for parent in p.parents:
                if parent.as_posix() in ('data','.'):
                    break
                dirs[str(parent.parent)].add(parent.name+'/')
    dirs['data'].update(('transactions/','index/'))
    dirs['data/index'].add('custody/')
    dirs['data/transactions']
    dirs['data/index/custody'].update(['manifest.json']+[f'{n:02x}.json' for n in range(256)])
    for folder,entries in sorted(dirs.items()):
        path=root/folder/'index.html'
        if path.exists() and MARK not in path.read_text(encoding='utf-8'): continue
        entries=sorted(entries)
        pages=max(1,(len(entries)+499)//500)
        for i in range(pages):
            dest=path if i==0 else path.with_name(f'custody-page-{i+1}.html')
            links=' '.join(f'<a href="{("index.html" if n==0 else f"custody-page-{n+1}.html")}">{n+1}</a>' for n in range(pages))
            body=''.join('<li><a href="'+quote(x+('index.html' if x.endswith('/') else ''),safe='/')+'">'+escape(x)+'</a></li>' for x in entries[i*500:(i+1)*500])
            emit(dest,MARK+'\n<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+escape(folder)+'</title><style>:root{color-scheme:light dark;font:16px system-ui}body{margin:1rem}a{overflow-wrap:anywhere}li{margin:.25rem}</style><h1>'+escape(folder)+'</h1><p><a href="../index.html">Parent</a></p><nav>'+links+'</nav><ul>'+body+'</ul></html>\n')
    return {'year':year,'records':len(groups),'portalRows':len(rows),'observations':dict(issue)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path)
    p.add_argument('--rebuild-portal',action='store_true')
    a=p.parse_args(); print(json.dumps(refresh(a.archive.resolve(),a.rebuild_portal),indent=2))

if __name__=='__main__': main()
