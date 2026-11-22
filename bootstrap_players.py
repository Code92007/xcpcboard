"""One-time, idempotent import scoped to names already observed on this board.

CPC Finder directory responses are consumed as summaries only. No awards endpoint
is requested, and no non-target player records are retained.
"""
import argparse
from collections import defaultdict, Counter
import hashlib
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlencode
import server


def build_seed(store, summary_path):
    groups = defaultdict(list)
    for item in store.player_observations().values():
        if item['current_source']:
            groups[(item['member'], item['school'])].append(item)
    target = set(groups)
    summaries = defaultdict(list)
    report = dict(targets=len(groups), school_count=len({x[1] for x in target}), summaries=0,
                  ambiguous=0, handles=0, handle_conflicts=0, created=0, skipped=0)
    if summary_path.exists():
        for row in json.loads(summary_path.read_text())['students']:
            summaries[(row['name'],row['schoolName'])].append(row)
    existing = {a['id'] for p in store.players.all(True) for a in p['appearances']}
    used_handles = {h.casefold() for p in store.players.all(True) for h in p['handles']}
    used_cpc = {p.get('summary',{}).get('cpc_id') for p in store.players.all(True)}
    for (name,school),appearances in sorted(groups.items()):
        # Two teammates with the same name are distinct; don't merge them or
        # choose a third-party identity for either automatically.
        duplicate = max(Counter(a['source'] for a in appearances).values())>1
        buckets = [[a] for a in appearances] if duplicate else [appearances]
        if duplicate: report['ambiguous']+=1
        for records in buckets:
            if any(a['id'] in existing for a in records):
                report['skipped']+=1;continue
            handles = list(dict.fromkeys(h for a in sorted(records,key=lambda a:-(a['start'] or 0)) for h in a['handles']))
            selected = handles if len({h.casefold() for h in handles})==1 and handles[0].casefold() not in used_handles else []
            if handles and not selected: report['handle_conflicts']+=1
            if selected: selected=selected[:1];used_handles.add(selected[0].casefold());report['handles']+=1
            summary=dict(official=[sum(a['official'] and a['final'] and a['medal']==m for a in records) for m in ['gold','silver','bronze']],
                         star=[None]*3, official_source='board', star_source='manual', cpc_id='',
                         identity_note='同名同校榜单匹配；同名身份可在管理中拆分关联')
            candidates=summaries[(name,school)]
            if len(candidates)==1 and not duplicate and candidates[0]['studentId'] not in used_cpc:
                row=candidates[0];summary.update(cpc_id=row['studentId'],official=[row[k] for k in ['goldCount','silverCount','bronzeCount']],
                    official_source='cpcfinder', cpc_updated_at=row['fetched_at'])
                used_cpc.add(row['studentId']);report['summaries']+=1
            store.players.save(dict(name=name,school=school,handles=selected,appearance_ids=[a['id'] for a in records],summary=summary),store.player_observations())
            report['created']+=1
    return report


def fetch_summaries(store, output):
    targets={(a['member'],a['school']) for a in store.player_observations().values() if a['current_source']}
    selected=[];page=1;pages=1
    while page<=pages:
        url='https://cpcfinder.com/api/student?'+urlencode(dict(current=page,pageSize=500,sort='rating'))
        response=subprocess.run(['curl','-fsSL','--max-time','20','--retry','2',url],capture_output=True,check=True)
        payload=json.loads(response.stdout)
        pages=payload['pagination']['pages']
        for row in payload['data']:
            if (row.get('name'),row.get('schoolName')) not in targets:continue
            if any(type(row.get(k)) is not int for k in ['goldCount','silverCount','bronzeCount']):continue
            selected.append({k:row[k] for k in ['studentId','name','schoolName','goldCount','silverCount','bronzeCount']}|{'fetched_at':time.time()})
        output.write_text(json.dumps(dict(students=selected,pages=page,total_pages=pages),ensure_ascii=False))
        print(f'Summary page {page}/{pages}; retained {len(selected)} matching board players',flush=True)
        page+=1
        time.sleep(1)
    return selected


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--data',default='data');parser.add_argument('--summaries',default='player-summaries.json');parser.add_argument('--fetch',action='store_true');parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    store=server.Store(args.data);path=Path(args.summaries)
    if args.fetch:fetch_summaries(store,path)
    if args.apply:print(json.dumps(build_seed(store,path),ensure_ascii=False),flush=True)
