"""Independent player identities; only explicit roster links cross contests."""
import json
from contextlib import contextmanager
from pathlib import Path
import secrets
import sqlite3
import time
from datetime import date

from codeforces import HANDLE
import re


class Conflict(ValueError):
    pass


def observation_id(source, team, member):
    # JSON preserves boundaries even for names containing punctuation.
    return json.dumps([source, team, member], ensure_ascii=False, separators=(',', ':'))


def bound_candidates(observations, players, users):
    """Offer explicit station bindings without combining unrelated namesakes."""
    canonical = lambda h: users.get(h.casefold(), {}).get('handle', h).casefold()
    owned = {canonical(h) for p in players for h in p['handles']}
    owners = {a['id']: p for p in players for a in p['appearances']}
    norm = lambda value: ''.join(value.split()).casefold()
    groups = []
    for record in sorted(observations.values(), key=lambda a: (-(a['start'] or 0), a['id'])):
        if not record.get('current_source') or not record['handles']:
            continue
        owner = owners.get(record['id'])
        handles = {canonical(h) for h in record['handles']}
        if handles & owned or (owner and owner['handles']):
            continue
        pid = owner['id'] if owner else ''
        identity = (norm(record['member']), norm(record['school']))
        matches = [g for g in groups if (not pid or not g['player_id'] or pid == g['player_id']) and (
            (pid and pid == g['player_id']) or (identity == g['identity'] and handles & g['handle_keys']))]
        # An ambiguous unowned appearance must not bridge two explicit identities.
        if len({g['player_id'] for g in matches if g['player_id']}) > 1:
            continue
        group = matches[0] if matches else dict(identity=identity, player_id=pid, handle_keys=set(), records=[], handles={})
        if not matches:
            groups.append(group)
        for other in matches[1:]:
            group['records'].extend(other['records'])
            group['handles'].update(other['handles'])
            group['handle_keys'].update(other['handle_keys'])
            group['player_id'] = group['player_id'] or other['player_id']
            groups.remove(other)
        group['player_id'] = group['player_id'] or pid
        group['handle_keys'].update(handles)
        group['records'].append(record)
        for handle in record['handles']:
            group['handles'].setdefault(canonical(handle), handle)
    rows = []
    for group in groups:
        records = sorted(group['records'], key=lambda a: (-(a['start'] or 0), a['id']))
        handles = list(group['handles'].values())
        rows.append({**records[0], 'player_id': group['player_id'], 'handles': handles,
                     'bound_candidate': True, 'appearances': records,
                     'accounts': [dict(configured_handle=h, **users.get(h.casefold(), {})) for h in handles]})
    return rows


def representative_team(awards):
    """Reduce formal appearances to one team name; never retain award details."""
    teams, seen = {}, set()
    for award in awards:
        if not isinstance(award, dict) or award.get('official') is not True:
            continue
        name = award.get('teamName')
        if not isinstance(name, str) or not name.strip() or len(name)>200:
            continue
        name = ' '.join(name.split())
        key = str(award['awardId']) if award.get('awardId') is not None else json.dumps(
            [award.get(k) for k in ['contestId','teamId','date','medalType']],ensure_ascii=False)
        if key in seen:
            continue
        seen.add(key)
        item = teams.setdefault(name,dict(name=name,medals=[0,0,0],latest=''))
        medal = award.get('medalType')
        if medal in ['GOLD','SILVER','BRONZE']:
            item['medals'][['GOLD','SILVER','BRONZE'].index(medal)] += 1
        try:
            latest = date.fromisoformat(award.get('date','')).isoformat()
        except (TypeError,ValueError):
            latest = ''
        item['latest'] = max(item['latest'],latest)
    return max(teams.values(),key=lambda t:(*t['medals'],t['latest'],t['name']),default=dict(name='',medals=[0,0,0],latest=''))


def regional_best(awards):
    """Best official regional rank, excluding other contest levels."""
    candidates = []
    for award in awards:
        if not isinstance(award,dict) or award.get('official') is not True:
            continue
        title,rank = award.get('contestName'),award.get('officialRank')
        if not isinstance(title,str) or type(rank) is not int or rank<=0:
            continue
        if re.search(r'省赛|省级|邀请|女生|网络|选拔|热身|练习|决赛|冠军赛|final|world|invitational|online|girls|warmup|camp',title,re.I):
            continue
        if not (re.search(r'ICPC|CCPC|国际大学生程序设计竞赛|中国大学生程序设计竞赛',title,re.I)
                and re.search(r'区域赛|regional|站|赛区',title,re.I)):
            continue
        try:
            latest = date.fromisoformat(award.get('date','')).isoformat()
        except (TypeError,ValueError):
            latest = ''
        candidates.append(dict(rank=rank,contest=title,date=latest))
    return max(candidates,key=lambda a:(-a['rank'],a['date'],a['contest']),default=None)


def medal_cutoffs(teams, total=0, official_total=0):
    """Global rank boundaries of the last formal medalists, including ties."""
    if total and len(teams)!=total:
        raise ValueError('赛事榜单不完整，暂不折算打星成绩')
    formal = [t for t in teams if isinstance(t,dict) and t.get('official') is True
              and type(t.get('rank')) is int and t['rank']>0]
    formal.sort(key=lambda t:t['rank'])
    if not formal or (official_total and len(formal)!=official_total):
        raise ValueError('正式参赛名单不完整，暂不折算打星成绩')
    actual = any(t.get('medalType') in ['GOLD','SILVER','BRONZE'] for t in formal)
    if actual:
        cutoffs,previous = [],0
        for medal in ['GOLD','SILVER','BRONZE']:
            previous = max([previous]+[t['rank'] for t in formal if t.get('medalType')==medal])
            cutoffs.append(previous)
    else:
        n=len(formal)
        cutoffs=[formal[min(n,(fraction*n+9)//10)-1]['rank'] for fraction in [1,3,6]]
    return dict(ranks=cutoffs,official_teams=len(formal),total_teams=len(teams),
                source='formal-medals' if actual else '10-20-30-percent')


def star_medal(rank, cutoffs):
    if type(rank) is not int or rank<=0:
        return None
    return next((i for i,cutoff in enumerate(cutoffs['ranks']) if rank<=cutoff),3)


def text(value, label, limit, required=False):
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError(f'{label}格式错误，最多 {limit} 字')
    value = value.strip()
    if required and not value:
        raise ValueError('请填写' + label)
    return value


class Players:
    def __init__(self, directory):
        self.path = Path(directory) / 'players.sqlite3'
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS players (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, school TEXT NOT NULL,
                    aliases TEXT NOT NULL, bio TEXT NOT NULL, published INTEGER NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL,
                    created_at REAL NOT NULL, updated_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS accounts (
                    handle_key TEXT PRIMARY KEY, handle TEXT NOT NULL,
                    player_id TEXT NOT NULL REFERENCES players(id));
                CREATE TABLE IF NOT EXISTS appearances (
                    observation_id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id),
                    record TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS summaries (
                    player_id TEXT PRIMARY KEY REFERENCES players(id), record TEXT NOT NULL);
                CREATE UNIQUE INDEX IF NOT EXISTS cpc_identity ON summaries(json_extract(record, '$.cpc_id'))
                    WHERE json_extract(record, '$.cpc_id') IS NOT NULL AND json_extract(record, '$.cpc_id') != '';
                CREATE TABLE IF NOT EXISTS summary_sync (
                    player_id TEXT PRIMARY KEY REFERENCES players(id), attempted_at REAL NOT NULL,
                    error TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS representative_teams (
                    player_id TEXT PRIMARY KEY REFERENCES players(id), cpc_id TEXT NOT NULL,
                    name TEXT NOT NULL, medals TEXT NOT NULL, latest TEXT NOT NULL,
                    updated_at REAL NOT NULL, regional_best TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cpc_sources (
                    cpc_id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id),
                    school TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS medal_cutoffs (
                    contest_id INTEGER PRIMARY KEY, record TEXT NOT NULL, updated_at REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS account_player ON accounts(player_id);
                CREATE INDEX IF NOT EXISTS appearance_player ON appearances(player_id);
            ''')
        self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def all(self, admin=False):
        with self.connect() as db:
            players = {r['id']:dict(r) for r in db.execute('SELECT * FROM players')
                       if admin or (r['published'] and not r['archived'])}
            for p in players.values():
                p['aliases'] = json.loads(p['aliases'])
                p['published'], p['archived'] = bool(p['published']), bool(p['archived'])
                p['handles'], p['appearances'] = [], []
            for r in db.execute('SELECT * FROM accounts ORDER BY rowid'):
                if r['player_id'] in players:
                    players[r['player_id']]['handles'].append(r['handle'])
            for r in db.execute('SELECT * FROM appearances ORDER BY rowid'):
                if r['player_id'] in players:
                    players[r['player_id']]['appearances'].append(json.loads(r['record']))
            for r in db.execute('SELECT * FROM summaries'):
                if r['player_id'] in players:
                    players[r['player_id']]['summary'] = json.loads(r['record'])
            for r in db.execute('SELECT * FROM representative_teams'):
                p = players.get(r['player_id'])
                if p and p.get('summary',{}).get('cpc_id')==r['cpc_id']:
                    p['representative_team'] = dict(name=r['name'],medals=json.loads(r['medals']),
                        latest=r['latest'],updated_at=r['updated_at'])
                    p['regional_best'] = json.loads(r['regional_best'])
            for r in db.execute('SELECT * FROM cpc_sources ORDER BY rowid'):
                if r['player_id'] in players:
                    players[r['player_id']].setdefault('cpc_sources',[]).append(dict(cpc_id=r['cpc_id'],school=r['school']))
            return list(players.values())

    def handles(self):
        # Private drafts still need valid ratings ready before publication.
        with self.connect() as db:
            return [r[0] for r in db.execute('SELECT a.handle FROM accounts a JOIN players p ON p.id=a.player_id WHERE p.archived=0')]

    def summary_candidates(self, include_unlinked=False):
        with self.connect() as db:
            rows = db.execute("""SELECT p.id,p.name,p.school,p.version,s.record,COALESCE(t.attempted_at,0) AS attempted_at,
                r.cpc_id AS team_cpc_id,COALESCE(r.updated_at,0) AS team_updated_at
                FROM players p JOIN summaries s ON p.id=s.player_id
                JOIN accounts a ON p.id=a.player_id LEFT JOIN summary_sync t ON p.id=t.player_id
                LEFT JOIN representative_teams r ON p.id=r.player_id
                WHERE p.archived=0""").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item['summary'] = json.loads(item.pop('record'))
            if item['team_cpc_id']!=item['summary'].get('cpc_id'):
                item['team_updated_at'] = 0
            if item['summary'].get('cpc_id'):
                with self.connect() as db:
                    sources=[dict(r) for r in db.execute('SELECT cpc_id,school FROM cpc_sources WHERE player_id=? ORDER BY rowid',(item['id'],))]
                item['cpc_sources'] = sources or [dict(cpc_id=item['summary']['cpc_id'],school=item['school'])]
                result.append(item)
            elif include_unlinked and item['name'] and item['school']:
                result.append(item)
        return result

    def link_cpc_summary(self, expected, result, now):
        """Attach a unique exact name/school match without replacing manual totals."""
        cpc_id = result['cpc_id']
        if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', cpc_id):
            raise ValueError('CPC Finder 选手 ID 格式错误')
        counts = result['official']
        if len(counts) != 3 or any(type(n) is not int or not 0 <= n <= 1000 for n in counts):
            raise ValueError('CPC Finder 金银铜汇总格式错误')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM players WHERE id=?', (expected['id'],)).fetchone()
            record = db.execute('SELECT record FROM summaries WHERE player_id=?', (expected['id'],)).fetchone()
            if (not row or not record or row['archived'] or row['version'] != expected['version']
                    or row['name'] != expected['name'] or row['school'] != expected['school']
                    or not db.execute('SELECT 1 FROM accounts WHERE player_id=?', (expected['id'],)).fetchone()):
                return False
            summary = json.loads(record['record'])
            if summary.get('cpc_id'):
                return False
            owners = db.execute("SELECT player_id FROM summaries WHERE json_extract(record,'$.cpc_id')=? UNION SELECT player_id FROM cpc_sources WHERE cpc_id=?", (cpc_id, cpc_id)).fetchall()
            if any(owner['player_id'] != expected['id'] for owner in owners):
                raise Conflict('CPC Finder 身份已关联其他档案，请核对同名身份')
            summary.update(cpc_id=cpc_id, cpc_updated_at=now)
            if summary.get('official_source') != 'manual' or not any(n is not None for n in summary.get('official', [])):
                summary.update(official=counts, official_source='cpcfinder')
            db.execute('UPDATE summaries SET record=? WHERE player_id=?', (json.dumps(summary, ensure_ascii=False), expected['id']))
            db.execute('UPDATE players SET version=version+1,updated_at=? WHERE id=?', (now, expected['id']))
        return True

    def record_summary_attempt(self, pid, error, now):
        with self.connect() as db:
            db.execute('INSERT INTO summary_sync VALUES (?,?,?) ON CONFLICT(player_id) DO UPDATE SET attempted_at=excluded.attempted_at,error=excluded.error',
                       (pid,now,str(error)[:240]))

    def link_cpc_sources(self, expected, sources, school):
        """Only for identities explicitly verified as the same person."""
        if not isinstance(sources,list) or not 1<=len(sources)<=10:
            raise ValueError('身份来源数量错误')
        ids=[]
        for source in sources:
            value=source.get('cpc_id','')
            if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',value):
                raise ValueError('CPC Finder 来源 ID 格式错误')
            text(source.get('school'),'来源学校',120,True)
            if value in ids:raise ValueError('身份来源重复')
            ids.append(value)
        school=text(school,'学校',120,True)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM players WHERE id=?',(expected['id'],)).fetchone()
            if not row or row['version']!=expected['version'] or row['name']!=expected['name']:
                raise Conflict('选手资料已变更，请刷新后核对身份')
            for value in ids:
                owner=db.execute("SELECT player_id FROM summaries WHERE json_extract(record,'$.cpc_id')=?",(value,)).fetchone()
                linked=db.execute('SELECT player_id FROM cpc_sources WHERE cpc_id=?',(value,)).fetchone()
                if any(item and item['player_id']!=expected['id'] for item in [owner,linked]):
                    raise Conflict('身份来源已关联其他档案，请先核对合并目标')
            summary=json.loads(db.execute('SELECT record FROM summaries WHERE player_id=?',(expected['id'],)).fetchone()['record'])
            summary.update(cpc_id=ids[0],identity_note='已人工核对多个来源为同一人')
            db.execute('UPDATE summaries SET record=? WHERE player_id=?',(json.dumps(summary,ensure_ascii=False),expected['id']))
            db.execute('UPDATE players SET school=?,version=version+1,updated_at=? WHERE id=?',(school,time.time(),expected['id']))
            db.execute('DELETE FROM cpc_sources WHERE player_id=?',(expected['id'],))
            db.executemany('INSERT INTO cpc_sources VALUES (?,?,?)',[(s['cpc_id'],expected['id'],s['school']) for s in sources])
            db.execute('DELETE FROM representative_teams WHERE player_id=?',(expected['id'],))
            db.execute('DELETE FROM summary_sync WHERE player_id=?',(expected['id'],))

    def update_cpc_summary(self, expected, counts, now):
        """Refresh a backup without changing manual totals, accounts or roster links."""
        if not isinstance(counts,list) or len(counts)!=3 or any(type(n) is not int or not 0<=n<=1000 for n in counts):
            raise ValueError('CPC Finder 金银铜汇总格式错误')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT p.name,p.school,p.archived,s.record FROM players p
                JOIN summaries s ON s.player_id=p.id WHERE p.id=?""",(expected['id'],)).fetchone()
            if not row or row['archived'] or not db.execute('SELECT 1 FROM accounts WHERE player_id=?',(expected['id'],)).fetchone():
                return None
            summary = json.loads(row['record'])
            if (row['name']!=expected['name'] or row['school']!=expected['school']
                    or summary.get('cpc_id')!=expected['summary'].get('cpc_id')
                    or summary.get('official_source')!='cpcfinder'):
                return None
            previous = summary.get('official',[None]*3)
            if any(type(old) is int and new<old for old,new in zip(previous,counts)):
                raise ValueError('来源奖牌数低于已有记录，保留现有汇总待核对')
            summary.update(official=counts,cpc_updated_at=now)
            db.execute('UPDATE summaries SET record=? WHERE player_id=?',
                       (json.dumps(summary,ensure_ascii=False),expected['id']))
            db.execute('UPDATE players SET version=version+1,updated_at=? WHERE id=?',(now,expected['id']))
        return dict(updated=previous!=counts,official=counts)

    def update_representative_team(self, expected, team, now):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT name,school,archived FROM players WHERE id=?',(expected['id'],)).fetchone()
            summary = db.execute('SELECT record FROM summaries WHERE player_id=?',(expected['id'],)).fetchone()
            if (not row or row['archived'] or not summary or row['name']!=expected['name']
                    or row['school']!=expected['school']
                    or json.loads(summary['record']).get('cpc_id')!=expected['summary']['cpc_id']
                    or not db.execute('SELECT 1 FROM accounts WHERE player_id=?',(expected['id'],)).fetchone()):
                return False
            db.execute('''INSERT INTO representative_teams VALUES (?,?,?,?,?,?,?) ON CONFLICT(player_id)
                DO UPDATE SET cpc_id=excluded.cpc_id,name=excluded.name,medals=excluded.medals,
                latest=excluded.latest,updated_at=excluded.updated_at,regional_best=excluded.regional_best''',
                (expected['id'],expected['summary']['cpc_id'],team['name'],json.dumps(team['medals']),team['latest'],now,
                 json.dumps(team.get('regional_best'),ensure_ascii=False)))
        return True

    def update_star_summary(self, expected, counts, pending, now):
        if len(counts)!=3 or any(type(n) is not int or not 0<=n<=1000 for n in counts):
            raise ValueError('打星汇总格式错误')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT name,school,archived FROM players WHERE id=?',(expected['id'],)).fetchone()
            record=db.execute('SELECT record FROM summaries WHERE player_id=?',(expected['id'],)).fetchone()
            if not row or not record or row['archived'] or row['name']!=expected['name'] or row['school']!=expected['school']:
                return False
            summary=json.loads(record['record'])
            if summary.get('cpc_id')!=expected['summary']['cpc_id']:
                return False
            if not db.execute('SELECT 1 FROM accounts WHERE player_id=?',(expected['id'],)).fetchone():
                return False
            if summary.get('star_source') not in ['cpcfinder-estimated','manual',None] or (
                    summary.get('star_source')=='manual' and any(n is not None for n in summary.get('star',[]))):
                return False
            if pending and len(summary.get('star',[]))==3 and all(type(n) is int for n in summary['star']):
                counts=summary['star']
            summary.update(star=counts,star_source='cpcfinder-estimated',star_pending=pending,star_updated_at=now)
            db.execute('UPDATE summaries SET record=? WHERE player_id=?',(json.dumps(summary,ensure_ascii=False),expected['id']))
            db.execute('UPDATE players SET version=version+1,updated_at=? WHERE id=?',(now,expected['id']))
        return True

    def cached_medal_cutoffs(self, contest_id, now):
        with self.connect() as db:
            row=db.execute('SELECT record,updated_at FROM medal_cutoffs WHERE contest_id=?',(contest_id,)).fetchone()
        return json.loads(row['record']) if row and now-row['updated_at']<86400 else None

    def save_medal_cutoffs(self, contest_id, record, now):
        with self.connect() as db:
            db.execute('INSERT INTO medal_cutoffs VALUES (?,?,?) ON CONFLICT(contest_id) DO UPDATE SET record=excluded.record,updated_at=excluded.updated_at',
                       (contest_id,json.dumps(record,ensure_ascii=False),now))

    def set_archived(self, records, archived):
        if (type(archived) is not bool or not isinstance(records, list) or not 1 <= len(records) <= 500
                or any(not isinstance(r, dict) or not isinstance(r.get('id'), str)
                       or type(r.get('version')) is not int for r in records)
                or len({r['id'] for r in records}) != len(records)):
            raise ValueError('请选择有效的选手及资料版本')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for record in records:
                current = db.execute('SELECT version FROM players WHERE id=?', (record['id'],)).fetchone()
                if not current or current['version'] != record['version']:
                    raise Conflict('选手资料已变更，请刷新后重新选择')
            now = time.time()
            db.executemany('UPDATE players SET archived=?, version=version+1, updated_at=? WHERE id=?',
                           [(archived, now, r['id']) for r in records])
        return [r['id'] for r in records]

    def save(self, data, observations):
        pid = data.get('id') or 'p' + secrets.token_hex(12)
        if not isinstance(pid, str) or len(pid) > 60:
            raise ValueError('选手 ID 格式错误')
        name = text(data.get('name'), '姓名', 80, True)
        school = text(data.get('school', ''), '学校', 120)
        bio = text(data.get('bio', ''), '简介', 1000)
        aliases = data.get('aliases', [])
        if not isinstance(aliases, list) or len(aliases) > 10:
            raise ValueError('最多填写 10 个别名')
        aliases = list(dict.fromkeys(text(a, '别名', 80, True) for a in aliases))
        handles = data.get('handles', [])
        if not isinstance(handles, list) or len(handles) > 1:
            raise ValueError('每位选手只关联 1 个 CF 账号')
        if any(not isinstance(h, str) or not HANDLE.fullmatch(h.strip()) for h in handles):
            raise ValueError('CF 账号应为 1–24 位英文字母、数字、下划线、点或短横线')
        handles = [h.strip() for h in handles]
        if len(set(h.casefold() for h in handles)) != len(handles):
            raise ValueError('同一 CF 账号不能重复关联')
        published, archived = data.get('published', True), data.get('archived', False)
        if type(published) is not bool or type(archived) is not bool:
            raise ValueError('公开或归档选项格式错误')
        summary = data.get('summary', {})
        if not isinstance(summary, dict):
            raise ValueError('战绩格式错误')
        cpc_id = summary.get('cpc_id', '')
        if not isinstance(cpc_id, str) or (cpc_id and not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', cpc_id)):
            raise ValueError('CPC Finder 选手 ID 格式错误')
        clean_summary = dict(cpc_id=cpc_id)
        for scope in ['official', 'star']:
            counts = summary.get(scope, [None, None, None])
            if not isinstance(counts, list) or len(counts)!=3 or any(n is not None and (type(n) is not int or not 0<=n<=1000) for n in counts):
                raise ValueError('金银铜数量须为 0–1000 的整数，未核对项请留空')
            clean_summary[scope] = counts
            clean_summary[scope+'_source'] = text(summary.get(scope+'_source', 'manual'), '统计来源', 80)
        for field in ['cpc_updated_at','star_updated_at','star_pending','identity_note']:
            if field in summary:
                if field=='star_pending':
                    if type(summary[field]) is not int or not 0<=summary[field]<=1000:raise ValueError('待核对打星场次数量错误')
                    clean_summary[field]=summary[field]
                else:
                    clean_summary[field] = summary[field] if field in ['cpc_updated_at','star_updated_at'] and isinstance(summary[field], (int,float)) else text(summary[field], field, 200)
        links = data.get('appearance_ids', [])
        if not isinstance(links, list) or len(links) > 300 or any(not isinstance(a, str) for a in links):
            raise ValueError('参赛记录格式错误')
        links = list(dict.fromkeys(links))
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM players WHERE id=?', (pid,)).fetchone()
            if (old and data.get('version') != old['version']) or (not old and data.get('id')):
                raise Conflict('选手资料已变更，请刷新后重新编辑')
            prior_summary = db.execute('SELECT record FROM summaries WHERE player_id=?',(pid,)).fetchone()
            if old and prior_summary and json.loads(prior_summary['record']).get('cpc_id')!=cpc_id:
                db.execute('DELETE FROM cpc_sources WHERE player_id=?',(pid,))
            if old and (old['name']!=name or old['school']!=school or (
                    prior_summary and json.loads(prior_summary['record']).get('cpc_id')!=cpc_id)):
                db.execute('DELETE FROM representative_teams WHERE player_id=?',(pid,))
                db.execute('DELETE FROM summary_sync WHERE player_id=?',(pid,))
            if not cpc_id and handles and handles != [r['handle'] for r in db.execute('SELECT handle FROM accounts WHERE player_id=?', (pid,))]:
                db.execute('DELETE FROM summary_sync WHERE player_id=?', (pid,))
            existing = {r['observation_id']:json.loads(r['record']) for r in db.execute(
                'SELECT * FROM appearances WHERE player_id=?', (pid,))}
            records = []
            for oid in links:
                record = observations.get(oid) or existing.get(oid)
                if not record:
                    raise ValueError('参赛名单已更新，请重新选择参赛记录')
                # Store provenance and identity only, never stale unmasked scores.
                records.append({k:record[k] for k in ['id', 'source', 'team_id', 'member',
                                'station_id', 'title', 'board_url', 'team_name', 'school', 'start']})
                owner = db.execute('SELECT player_id FROM appearances WHERE observation_id=?', (oid,)).fetchone()
                if owner and owner['player_id'] != pid:
                    raise Conflict('所选参赛记录已关联其他选手，请先解除原关联')
            if cpc_id:
                owner = db.execute("SELECT player_id FROM summaries WHERE json_extract(record, '$.cpc_id')=?", (cpc_id,)).fetchone()
                if owner and owner['player_id'] != pid:
                    raise Conflict('该 CPC Finder 选手已关联其他档案，请先核对同名身份')
                owner=db.execute('SELECT player_id FROM cpc_sources WHERE cpc_id=?',(cpc_id,)).fetchone()
                if owner and owner['player_id']!=pid:
                    raise Conflict('该 CPC Finder 来源已合并至其他档案')
            for handle in handles:
                owner = db.execute('SELECT player_id FROM accounts WHERE handle_key=?', (handle.casefold(),)).fetchone()
                if owner and owner['player_id'] != pid:
                    raise Conflict('CF 账号 ' + handle + ' 已关联其他选手')
            now = time.time()
            version = old['version'] + 1 if old else 1
            db.execute('''INSERT INTO players VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name, school=excluded.school,
                aliases=excluded.aliases, bio=excluded.bio, published=excluded.published,
                archived=excluded.archived, version=excluded.version, updated_at=excluded.updated_at''',
                (pid, name, school, json.dumps(aliases, ensure_ascii=False), bio, published,
                 archived, version, old['created_at'] if old else now, now))
            db.execute('INSERT INTO summaries VALUES (?,?) ON CONFLICT(player_id) DO UPDATE SET record=excluded.record',
                       (pid, json.dumps(clean_summary, ensure_ascii=False)))
            db.execute('DELETE FROM accounts WHERE player_id=?', (pid,))
            db.executemany('INSERT INTO accounts VALUES (?,?,?)', [(h.casefold(), h, pid) for h in handles])
            db.execute('DELETE FROM appearances WHERE player_id=?', (pid,))
            db.executemany('INSERT INTO appearances VALUES (?,?,?)',
                           [(r['id'], pid, json.dumps(r, ensure_ascii=False)) for r in records])
        return pid
