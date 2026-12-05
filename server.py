#!/usr/bin/env python3
"""Reusable XCPCIO spectator board. Python 3.10+, standard library only."""
import copy
import gzip
import hashlib
import hmac
import json
import logging
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime
from io import BytesIO
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit, unquote, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from codeforces import Ratings, clean_bindings
from public_import import plan_import
from players import Players, Conflict, observation_id, bound_candidates, representative_team, regional_best, medal_cutoffs, star_medal

ROOT = Path(__file__).resolve().parent
POLL = max(10, int(os.getenv('POLL_SECONDS', '15')))
LOG = logging.getLogger('xcpcboard')
CHENGDU_STATION = dict(id='chengdu', title='ICPC 成都',
                       board_url='https://board.xcpcio.com/icpc/51st/chengdu?group=official',
                       room='', freeze_after=4, reveal=False, profiles={})
WUHAN_STATION = dict(id='wuhan', title='ICPC 武汉',
                     board_url='https://board.xcpcio.com/icpc/51st/wuhan?group=official',
                     pinned=True, room='', freeze_after=4, reveal=False, profiles={})
GIRLS_STATION = dict(id='girls', title='CCPC 女生赛',
                     board_url='https://rank.iccpc.cn/r/e5697b3a-8326-4818-84ca-e2ce1688af23',
                     warmup_board_url='https://rank.iccpc.cn/r/6277d913-846a-4259-92a5-f61bf54c0783',
                     room='', freeze_after=4, reveal=False, profiles={})
NANJING_STATION = dict(id='nanjing', title='ICPC 南京',
                       board_url='https://board.xcpcio.com/icpc/51st/nanjing?group=official',
                       room='', freeze_after=4, reveal=False, profiles={})
LESHAN_STATION = dict(id='leshan', title='CCPC 乐山',
                      board_url='https://rank.iccpc.cn/r/6503f86d-8281-4d33-9da0-b41e6fff4726',
                      warmup_board_url='https://rank.iccpc.cn/r/a3bce2bc-1c4d-4b81-af38-fa51badaeec2',
                      room='', freeze_after=4, reveal=False, archive_mode='auto', profiles={})
SHENYANG_STATION = dict(id='shenyang', title='ICPC 沈阳',
                        board_url='https://board.xcpcio.com/icpc/51st/shenyang?group=official',
                        room='', freeze_after=4, reveal=False, archive_mode='auto', profiles={})
JINGZHOU_STATION = dict(id='jingzhou', title='CCPC 荆州',
                       board_url='https://rank.iccpc.cn/r/a2a73311-951a-498c-b5f1-2e6bcc81de36',
                       room='', freeze_after=4, reveal=False, archive_mode='auto', profiles={})
XIAMEN_STATION = dict(id='xiamen', title='CCPC 厦门',
                     board_url='https://rank.iccpc.cn/r/1989b4be-6119-4676-86bd-3fb465f558ca',
                     warmup_board_url='https://rank.iccpc.cn/r/ac42d11a-2067-4a9f-a3d1-d70b7d26c708',
                     room='', freeze_after=4, reveal=False, archive_mode='auto', profiles={})
VOCATIONAL_STATION = dict(id='vocational', title='CCPC 高职赛',
                         board_url='https://rank.iccpc.cn/r/f0b3bd23-0367-4b40-84dd-e0f493fb48f2',
                         warmup_board_url='https://rank.iccpc.cn/r/c94c743d-c9bd-40c2-9eae-ddbbaa30cbe8',
                         room='', freeze_after=4, reveal=False, archive_mode='auto', profiles={})
SHANGHAI_STATION = dict(id='shanghai', title='ICPC 上海',
                      board_url='https://xcpcio.com/board/icpc/51st/shanghai?group=official',
                      room='', freeze_after=4, reveal=False, archive_mode='auto', profiles={})
AC = {'AC', 'OK', 'CORRECT', 'ACCEPTED'}
PENDING = {'PD', 'PENDING', 'WAITING', 'COMPILING', 'JUDGING', 'FROZEN'}
REJECTED = {'WA', 'WRONG_ANSWER', 'RJ', 'REJECTED', 'INCORRECT', 'NO', 'NO_OUTPUT',
            'TL', 'TLE', 'TIME_LIMIT_EXCEEDED', 'ML', 'MLE', 'MEMORY_LIMIT_EXCEEDED',
            'RE', 'RT', 'RTE', 'RUNTIME_ERROR', 'OL', 'OLE', 'OUTPUT_LIMIT_EXCEEDED',
            'IL', 'ILE', 'IDLENESS_LIMIT_EXCEEDED', 'JE', 'JUDGEMENT_FAILED', 'HACKED'}
SHORT = {'ACCEPTED': 'AC', 'CORRECT': 'AC', 'OK': 'AC', 'WRONG_ANSWER': 'WA',
         'TIME_LIMIT_EXCEEDED': 'TLE', 'MEMORY_LIMIT_EXCEEDED': 'MLE', 'RUNTIME_ERROR': 'RE',
         'COMPILATION_ERROR': 'CE', 'PRESENTATION_ERROR': 'PE', 'OUTPUT_LIMIT_EXCEEDED': 'OLE',
         'JUDGEMENT_FAILED': 'JE', 'REJECTED': 'RJ', 'INCORRECT': 'RJ', 'TL': 'TLE',
         'ML': 'MLE', 'RT': 'RE', 'RTE': 'RE', 'OL': 'OLE', 'PD': 'PENDING'}


def localized(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        texts = value.get('texts', {})
        return str(texts.get('zh-CN') or texts.get(value.get('fallback_lang')) or
                   value.get('fallback') or next(iter(texts.values()), ''))
    return '' if value is None else str(value)


def epoch(value):
    if isinstance(value, (int, float)):
        return value / 1000 if value > 10**11 else float(value)
    return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()


def entries(data, id_field='team_id'):
    if isinstance(data, list):
        return [dict(v, id=v.get('id', v.get(id_field, str(i)))) for i, v in enumerate(data)]
    if isinstance(data, dict):
        return [dict(v, id=v.get('id', k)) for k, v in data.items()]
    raise ValueError('榜单数据应为数组或对象')


def board_source(value):
    """Only accept paths under the known public data host; never proxy arbitrary URLs."""
    value = str(value).strip()
    if not value:
        return '', '', ''
    u = urlsplit(value)
    path = unquote(u.path).strip('/')
    if u.scheme != 'https' or u.fragment:
        raise ValueError('请输入 XCPCIO 或 rank.iccpc.cn 的 HTTPS 榜单链接')
    if u.netloc == 'rank.iccpc.cn':
        match = re.fullmatch(r'(?:r/|upload/outrank_attach/)([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})(?:/rank\.json)?', path)
        if not match:
            raise ValueError('CCPC 榜单链接应为 https://rank.iccpc.cn/r/榜单ID')
        uid = match[1].lower()
        return 'iccpc:' + uid, 'https://rank.iccpc.cn/r/' + uid, 'official'
    if u.netloc == 'xcpcio.com' and path.startswith('board/'):
        path = path[6:]
        board_base = 'https://xcpcio.com/board/'
    elif u.netloc == 'board.xcpcio.com':
        board_base = 'https://board.xcpcio.com/'
    else:
        raise ValueError('支持 board.xcpcio.com、xcpcio.com/board 和 rank.iccpc.cn 的榜单链接')
    if path.startswith('data/'):
        path = path[5:]
    path = re.sub(r'/config\.json$', '', path)
    if not re.fullmatch(r'[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)+', path):
        raise ValueError('榜单路径格式不正确')
    group = parse_qs(u.query).get('group', ['official'])[0][:80]
    return path, f'{board_base}{path}?group={group}', group


def source_key(path):
    return hashlib.sha256(path.encode()).hexdigest()[:20]


def contest_type(station):
    selected = station.get('contest_type', 'auto')
    if selected in ('regional', 'provincial'):
        return selected
    path = board_source(station.get('board_url', ''))[0]
    return 'provincial' if path.startswith('provincial-contest/') else 'regional'


def warmup_path(path):
    # Only this naming convention identifies the same contest, year and site.
    return path + '-warmup' if path and not path.startswith('iccpc:') and not path.endswith('-warmup') else ''


def iccpc_team_id(value):
    text = str(value)
    return text.split('_', 1)[1] if text.startswith('#cpc') and '_' in text else text


def iccpc_members(team):
    return [name.strip() for name in re.split(r'[、,，]', str(team.get('tmember') or '')) if name.strip()]


def same_iccpc_contest(old, new):
    """UUID boards need an explicit parent plus matching contest title and year."""
    if old.get('provider') != 'iccpc' or new.get('provider') != 'iccpc':
        return False
    before, after = old.get('config', {}), new.get('config', {})
    title = str(before.get('title', '')).strip()
    formal = re.sub(r'\s*[-—–:：]?\s*热身赛\s*$', '', title).strip()
    target = re.sub(r'\s*[-—–:：]?\s*正式赛\s*$', '', str(after.get('title', '')).strip()).strip()
    return bool(formal and formal != title and formal == target
                and str(before.get('start_time', ''))[:4] == str(after.get('start_time', ''))[:4]
                and re.fullmatch(r'\d{4}', str(before.get('start_time', ''))[:4]))


def matching_teams(old, new):
    """Verify team identity before carrying preferences across scoreboard IDs."""
    def identities(raw):
        orgs = {str(o['id']): localized(o.get('name')) for o in entries(raw.get('organizations', []))}
        team_id = iccpc_team_id if raw.get('provider') == 'iccpc' else str
        return {team_id(t['id']): tuple(''.join(v.split()).casefold() for v in (
            localized(t.get('name', t.get('team_name'))),
            orgs.get(str(t.get('organization_id', '')), localized(t.get('organization', t.get('school', t.get('organization_id')))))))
                for t in entries(raw['teams'])}
    before, after = identities(old), identities(new)
    by_identity, old_counts = {}, {}
    for identity in before.values():
        old_counts[identity] = old_counts.get(identity, 0) + 1
    for tid, identity in after.items():
        by_identity.setdefault(identity, []).append(tid)
    result = {}
    for tid, identity in before.items():
        if not identity[0]:
            continue
        if after.get(tid) == identity:
            result[tid] = tid
        elif len(by_identity.get(identity, [])) == 1 and old_counts[identity] == 1:
            result[tid] = by_identity[identity][0]
    return result


def cf_entries(profile):
    return {(tid, b['member'], b['handle'].casefold()):b['handle']
            for tid, members in profile.get('cf_bindings', {}).items() for b in members}


def raw_member_map(raw):
    result = {}
    for team in entries(raw['teams']):
        if raw.get('provider') == 'iccpc':
            tid, members = iccpc_team_id(team['id']), iccpc_members(team)
        else:
            tid, members = str(team['id']), team.get('members') or []
            if isinstance(members, str):
                members = [members]
            members = [localized(m.get('name') if isinstance(m, dict) else m) for m in members]
        result[tid] = [m for m in members if m]
    return result


def merge_public_profile(target, previous, team_map, members=None):
    """Keep current edits and merge verified members into existing named groups."""
    notes = target.setdefault('notes', {})
    for tid, note in previous.get('notes', {}).items():
        if tid in team_map:
            notes.setdefault(team_map[tid], note)
    bindings = target.setdefault('cf_bindings', {})
    for tid, accounts in previous.get('cf_bindings', {}).items():
        if tid in team_map:
            roster = (members or {}).get(team_map[tid], [])
            verified = [b for b in accounts if not roster or b['member'] in roster]
            if verified:
                bindings.setdefault(team_map[tid], copy.deepcopy(verified))
    groups = target.setdefault('public_groups', [])
    group_map = {}
    for old in previous.get('public_groups', []):
        members = [team_map[t] for t in old['teams'] if t in team_map]
        if old['teams'] and not members:
            continue
        same_name = [g for g in groups if g['name'] == old['name']]
        group = next((g for g in groups if g['id'] == old['id']), None)
        if group is None and len(same_name) == 1:
            group = same_name[0]
        if group is None:
            group = dict(id=old['id'], name=old['name'], teams=[])
            groups.append(group)
        group['teams'] = list(dict.fromkeys(group['teams'] + members))
        group_map[old['id']] = group['id']
    if 'default_group' not in target:
        target['default_group'] = group_map.get(previous.get('default_group'), 'all')


def room_id(value):
    value = str(value).strip()
    if not value:
        return ''
    if value.isdigit() and len(value) <= 16:
        return value
    u = urlsplit(value)
    if u.scheme == 'https' and u.netloc == 'live.bilibili.com':
        part = u.path.strip('/').split('/')[0]
        if part.isdigit() and len(part) <= 16:
            return part
    raise ValueError('直播请填写 B 站房间号或 https://live.bilibili.com/房间号')


def media_item(value):
    """Normalize Bilibili identifiers; embed URLs are always constructed here."""
    if not isinstance(value, dict) or not isinstance(value.get('url'), str):
        raise ValueError('播放列表格式不正确')
    text = value['url'].strip()
    title = str(value.get('title', '')).strip()[:100]
    page = 1
    video = ''
    room = ''
    if text.isascii() and text.isdigit() and len(text) <= 16:
        room = text
    elif re.fullmatch(r'(?i)(BV[0-9a-z]{10}|av[0-9]{1,20})', text):
        video = text
    else:
        u = urlsplit(text)
        if u.scheme not in ['http', 'https'] or u.netloc not in ['live.bilibili.com', 'www.bilibili.com', 'bilibili.com', 'm.bilibili.com', 'player.bilibili.com'] or u.fragment:
            raise ValueError('请填写 B 站直播间、视频完整链接或 BV/av 号')
        query = parse_qs(u.query)
        if u.netloc == 'live.bilibili.com':
            room = room_id('https://live.bilibili.com' + u.path)
        else:
            if u.netloc == 'player.bilibili.com' and u.path == '/player.html':
                video = query.get('bvid', [''])[0] or ('av' + query.get('aid', [''])[0])
            else:
                match = re.fullmatch(r'/video/((?i:BV[0-9a-z]{10}|av[0-9]{1,20}))/?', u.path)
                if match:
                    video = match[1]
            p = query.get('p', ['1'])[0]
            if not re.fullmatch(r'[0-9]{1,4}', p) or not 1 <= int(p) <= 1000:
                raise ValueError('视频分 P 序号应在 1–1000 之间')
            page = int(p)
    if room:
        url = 'https://live.bilibili.com/' + room
        embed = 'https://www.bilibili.com/blackboard/live/live-activity-player.html?' + urlencode(dict(cid=room, quality=4, autoplay=0))
        kind, fallback = 'live', 'B 站直播 · ' + room
    elif re.fullmatch(r'(?i)BV[0-9a-z]{10}', video) or re.fullmatch(r'(?i)av[0-9]{1,20}', video):
        video = ('BV' + video[2:]) if video[:2].upper() == 'BV' else ('av' + str(int(video[2:])))
        url = 'https://www.bilibili.com/video/' + video + ('?p=' + str(page) if page != 1 else '')
        params = {'bvid': video} if video.startswith('BV') else {'aid': video[2:]}
        embed = 'https://player.bilibili.com/player.html?' + urlencode(dict(params, p=page, autoplay=0, poster=1))
        kind, fallback = 'video', 'B 站视频 · ' + video + (' · P' + str(page) if page != 1 else '')
    else:
        raise ValueError('仅支持 B 站直播间和 BV/av 普通视频，请复制完整链接')
    return dict(id='m' + hashlib.sha256(url.encode()).hexdigest()[:16], type=kind,
                title=title or fallback, url=url, embed_url=embed)


def station_media(station):
    items = station.get('media')
    if items is None:
        items = [dict(url=station['room'])] if station.get('room') else []
    return [media_item(item) for item in items]


def clean_media(items):
    if not isinstance(items, list) or len(items) > 20:
        raise ValueError('每个赛站最多支持 20 个直播或视频')
    result, seen = [], set()
    for item in items:
        clean = media_item(item)
        if clean['id'] in seen:
            raise ValueError('播放列表中有重复链接，同一视频不同分 P 可分别添加')
        seen.add(clean['id'])
        result.append({key: clean[key] for key in ['type', 'title', 'url']})
    return result


def apply_medals(rows, cutoffs):
    """Use the whole official standings, never a spectator's selected teams."""
    for team in rows:
        rank = team['ranks'].get('official')
        team['medal'] = next((medal for medal in ['gold', 'silver', 'bronze']
                              if rank and 'unofficial' not in team['groups'] and rank <= cutoffs.get(medal, 0)), '')


def submission_key(team_id, problem_id):
    # Team-scoped keys let hidden ICCPC cells open their history without exposing
    # provider IDs or allowing spectators to align hidden problems across teams.
    return hashlib.sha256((str(team_id) + '\0' + str(problem_id)).encode()).hexdigest()[:20]


def build_board(raw, station, now=None, *, full_events=False):
    if raw.get('provider') == 'iccpc':
        return build_iccpc(raw, station, now, full_events=full_events)
    now = time.time() if now is None else now
    c = raw['config']
    start, end = epoch(c['start_time']), epoch(c['end_time'])
    duration = end - start
    if duration <= 0:
        raise ValueError('比赛起止时间不正确')
    upstream_freeze = epoch(c['freeze_time']) - start if c.get('freeze_time') is not None else duration - float(c.get('frozen_time') or 0)
    freeze = max(0, min(duration, upstream_freeze, float(station.get('freeze_after', 4)) * 3600))
    reveal = bool(station.get('reveal', False))
    frozen = not reveal and freeze < duration and now >= start + freeze
    ps = c.get('problems')
    if ps is None:
        ps = [dict(id=str(i), label=p, balloon_color=(c.get('balloon_color', []) + [{}] * 30)[i])
              for i, p in enumerate(c.get('problem_id', []))]
    problems = [dict(id=str(p['id']), label=str(p.get('label', p['id'])), accepted=0,
                     color=p.get('balloon_color', {}).get('background_color', '#e6e9ef')) for p in ps]
    runs = entries(raw['runs'], 'submission_id')
    if not problems and runs:
        raise ValueError('未找到题目信息')
    pmap = {p['id']: i for i, p in enumerate(problems)}
    orgs = {str(o['id']): localized(o.get('name')) for o in entries(raw.get('organizations', []))}
    teams = {}
    for t in entries(raw['teams']):
        groups = t.get('group', [])[:]
        for g in ['official', 'unofficial', 'girl']:
            if t.get(g) and g not in groups:
                groups.append(g)
        members = t.get('members') or []
        if isinstance(members, str):
            members = [members]
        teams[str(t['id'])] = dict(id=str(t['id']), name=localized(t.get('name', t.get('team_name'))),
            organization=orgs.get(str(t.get('organization_id', '')), localized(t.get('organization'))),
            groups=groups, location=str(t.get('location', '')), members=[localized(m.get('name') if isinstance(m, dict) else m) for m in members],
            solved=0, penalty=0, last_solve=0, problems=[dict(state='none', wrong=0, pending=0, minute=None, first=False,
                last_submit_second=None, history_key=submission_key(t['id'], p['id'])) for p in problems])
    unit = c.get('options', {}).get('submission_timestamp_unit', 'second')
    penalty_mode = c.get('options', {}).get('calculation_of_penalty', 'in_minutes')
    first = {}
    events = []
    runs.sort(key=lambda r: (float(r['timestamp']), str(r['team_id']), str(r.get('status', '')).upper() not in AC, str(r['id'])))
    seen = set()
    for r in runs:
        rid, tid, pid = str(r['id']), str(r['team_id']), str(r['problem_id'])
        if rid in seen:
            continue
        seen.add(rid)
        sec = float(r['timestamp']) / (1000 if unit == 'millisecond' else 1)
        if tid not in teams or pid not in pmap or sec < 0 or sec >= duration or sec > now - start:
            continue
        status = str(r.get('status', 'UNKNOWN')).upper().replace(' ', '_')
        if frozen and sec >= freeze:
            status = 'FROZEN'
        status_short = 'AC' if status in AC else SHORT.get(status, status)
        if status in PENDING and status != 'FROZEN':
            status_short = 'PENDING'
        team = teams[tid]
        p = team['problems'][pmap[pid]]
        p['last_submit_second'] = sec
        events.append(dict(id=rid, team_id=tid, problem=problems[pmap[pid]]['label'], status=status_short, second=sec,
                           history_key=p['history_key'], language=localized(r.get('language'))))
        if p['state'] == 'ac' or r.get('is_ignore'):
            continue
        if status in AC:
            p.update(state='ac', minute=math.floor(sec / 60), pending=0)
            p['first'] = sec == first.setdefault(pid, sec)
            problems[pmap[pid]]['accepted'] += 1
            team['solved'] += 1
            solve_penalty = sec if penalty_mode != 'in_minutes' else math.floor(sec / 60) * 60
            team['penalty'] += solve_penalty + p['wrong'] * float(c.get('penalty', 1200))
            team['last_solve'] = math.floor(sec / 60)
        elif status in PENDING:
            p['pending'] += 1
            p['state'] = 'frozen' if status == 'FROZEN' else 'pending'
        elif status in REJECTED:
            p['wrong'] += 1
            if not p['pending']:
                p['state'] = 'wa'
    rows = list(teams.values())
    if penalty_mode == 'accumulate_in_seconds_and_finally_to_the_minute':
        for t in rows:
            t['penalty'] = math.floor(t['penalty'] / 60) * 60
    rows.sort(key=lambda t: (-t['solved'], t['penalty'], t['last_solve'], t['name']))
    # Ranks are computed across the upstream group, independently of spectator views.
    for group in ['all'] + sorted({g for t in rows for g in t['groups']}):
        subset = rows if group == 'all' else [t for t in rows if group in t['groups']]
        prev = None
        rank = 0
        for i, t in enumerate(subset, 1):
            score = (t['solved'], t['penalty'], t['last_solve'])
            if score != prev:
                rank = i
            t.setdefault('ranks', {})[group] = rank
            prev = score
    medal = c.get('medal') or {}
    cutoffs = {}
    if medal == 'ccpc':
        base = sum(t['solved'] > 0 for t in rows if 'official' in t['groups'] and 'unofficial' not in t['groups'])
        cutoffs = {name: (base * pct + 99) // 100 for name, pct in [('gold', 10), ('silver', 30), ('bronze', 60)]}
    elif isinstance(medal, dict):
        cumulative = 0
        for name in ['gold', 'silver', 'bronze']:
            cumulative += max(0, int(medal.get('official', {}).get(name, 0)))
            cutoffs[name] = cumulative
    apply_medals(rows, cutoffs)
    for t in rows:
        t['penalty'] = round(t['penalty'] / 60, 2)
    state = 'pending' if now < start else ('finished' if now >= end else ('frozen' if frozen else 'running'))
    events.sort(key=lambda e: (e['second'], e['id']))
    return dict(title=localized(c.get('contest_name')), start=start, end=end, freeze_at=start + freeze,
                frozen=frozen, revealed=reveal, state=state, problems=problems, teams=rows,
                events=events if full_events else events[-800:], groups=c.get('group', {}),
                total_runs=len(events), medal_cutoffs=cutoffs, source=source_key(board_source(station['board_url'])[0]))


def iccpc_raw(payload, path):
    """Keep the public provider snapshot intact on disk, never infer hidden IDs."""
    if not isinstance(payload, dict) or not isinstance(payload.get('ccpc_meta'), dict):
        raise ValueError('CCPC 榜单元数据缺失，保留最近快照')
    if not all(isinstance(payload.get(k), list) for k in ['team', 'problem', 'solution']):
        raise ValueError('CCPC 榜单数据格式不正确')
    return dict(provider='iccpc', path=path, config=payload['contest'], teams=payload['team'],
                runs=payload['solution'], organizations=[], problems=payload['problem'],
                ccpc_meta=payload['ccpc_meta'], time_context=payload.get('time_context', {}),
                contest_group=payload.get('contest_group', []), fetched_at=time.time())


def build_iccpc(raw, station, now=None, *, full_events=False):
    now = time.time() if now is None else now
    def instant(value):
        parsed = datetime.fromisoformat(str(value))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo(raw.get('time_context', {}).get('wall_clock_timezone', 'Asia/Shanghai')))
        return parsed.timestamp()
    def cell(team_id, pid):
        return dict(state='none', wrong=0, pending=0, minute=None, first=False,
                    last_submit_second=None, history_key=submission_key(team_id, pid))
    c, meta = raw['config'], raw['ccpc_meta']
    start, end = instant(c['start_time']), instant(c['end_time'])
    duration = end - start
    if duration <= 0:
        raise ValueError('比赛起止时间不正确')
    freeze = max(0, min(duration, duration - float(c.get('frozen_minute') or 0) * 60,
                        float(station.get('freeze_after', 4)) * 3600))
    reveal = bool(station.get('reveal', False))
    frozen = not reveal and freeze < duration and now >= start + freeze
    show_all = meta.get('view') == 'referee' or bool(meta.get('frozen_show_all'))
    teams, stats = {}, {}
    for t in raw['teams']:
        team_id = iccpc_team_id(t['team_id'])
        kind = int(t.get('tkind') or 0)
        groups = ['unofficial'] if kind == 2 else ['official']
        if kind == 1:
            groups.append('girl')
        members = iccpc_members(t)
        location = str(t.get('room') or '')
        if re.fullmatch(r'[A-Za-z]+', location) and re.fullmatch(re.escape(location) + r'\d{1,4}', team_id):
            location = team_id
        teams[team_id] = dict(id=team_id, name=str(t.get('name') or team_id), organization=str(t.get('school') or ''),
            location=location, groups=groups, members=[m for m in members if m],
            solved=0, penalty=0, last_solve=0)
        stats[team_id] = {}
    verdicts = {4:'AC', 5:'PE', 6:'WA', 7:'TLE', 8:'MLE', 9:'OLE', 10:'RE', 11:'CE'}
    events, seen, accepted = [], set(), {}
    ordered = sorted(raw['runs'], key=lambda r: (instant(r['in_date']), int(r['solution_id'])))
    for r in ordered:
        rid, team_id, pid = str(r['solution_id']), iccpc_team_id(r['team_id']), str(r['problem_id'])
        sec = instant(r['in_date']) - start
        if rid in seen or team_id not in teams or not 0 <= sec < duration or sec > now - start:
            continue
        seen.add(rid)
        result = int(r['result'])
        status = 'FROZEN' if result < 0 or (frozen and sec >= freeze) else verdicts.get(result, 'PENDING')
        p = stats[team_id].setdefault(pid, cell(team_id, pid))
        p['last_submit_second'] = sec
        events.append(dict(id=rid, team_id=team_id, _pid=pid, status=status, second=sec,
                           history_key=p['history_key'], language=localized(r.get('language'))))
        if p['state'] == 'ac':
            continue
        if status == 'AC':
            p.update(state='ac', minute=math.floor(sec / 60), pending=0, _last=sec)
            accepted.setdefault(pid, {})[team_id] = sec
            teams[team_id]['solved'] += 1
            teams[team_id]['penalty'] += math.floor(sec) + p['wrong'] * 1200
        elif status in ['FROZEN', 'PENDING']:
            p['pending'] += 1
            p.update(state='frozen' if status == 'FROZEN' else 'pending', _last=sec)
        elif 5 <= result <= 10:
            p['wrong'] += 1
            p['_last'] = sec
            if not p['pending']:
                p['state'] = 'wa'
    threshold = int(meta.get('threshold') or min(50, max(1, math.floor(.2 * len(teams)))))
    problem_map = {}
    for p in raw['problems']:
        num = p.get('num')
        pid = str(p['problem_id'])
        if num is not None and str(num).isdigit() and (show_all or len(accepted.get(pid, {})) >= threshold):
            problem_map[pid] = dict(id=str(int(num)), label=chr(65 + int(num)), color=p.get('color') or '#e6e9ef',
                                    accepted=len(accepted.get(pid, {})))
    public_ids = sorted(problem_map, key=lambda pid: int(problem_map[pid]['id']))
    for team_id, t in teams.items():
        own = stats[team_id]
        for pid in public_ids:
            p = own.setdefault(pid, cell(team_id, pid))
            if p['state'] == 'ac':
                p['first'] = p['_last'] == min(accepted[pid].values())
        hidden = [p for pid, p in own.items() if pid not in problem_map and p['state'] != 'none'] if not show_all else []
        hidden.sort(key=lambda p: (p['state'] != 'ac', p.get('_last', 0)))
        # Neither provider IDs nor implied column numbers leave this adapter for hidden cells.
        t['hidden_problems'] = [{k:v for k,v in p.items() if not k.startswith('_')} for p in hidden]
        t['problems'] = [{k:v for k,v in own[pid].items() if not k.startswith('_')} for pid in public_ids]
    for e in events:
        pid = e.pop('_pid')
        e['problem'] = problem_map[pid]['label'] if pid in problem_map else '?'
    rows = sorted(teams.values(), key=lambda t: (-t['solved'], t['penalty'], t['id']))
    for group in ['all', 'official', 'unofficial', 'girl']:
        previous, rank = None, 0
        for i, t in enumerate([t for t in rows if group == 'all' or group in t['groups']], 1):
            score = (t['solved'], math.floor(t['penalty'] / 60))
            if score != previous:
                rank = i
            t.setdefault('ranks', {})[group] = rank
            previous = score
    # ICCPC encodes individual award shares in base 1000. Its denominator can
    # count AC teams, submitting teams (including CE), or all official teams.
    mode = int(c.get('flg_award_base') or 0)
    submitted = {e['team_id'] for e in events}
    base = sum(mode == 2 or (t['id'] in submitted if mode == 1 else t['solved'] > 0)
               for t in rows if 'official' in t['groups'] and 'unofficial' not in t['groups'])
    ratio = int(c.get('award_ratio') or 30020010)
    cutoffs, cumulative = {}, 0
    for i, name in enumerate(['gold', 'silver', 'bronze']):
        share = max(0, ratio // (1000 ** i) % 1000)
        if int(c.get('flg_award_qty_mode') or 0) == 1:
            cumulative = min(base, cumulative + share)
            cutoffs[name] = cumulative
        else:
            cumulative += min(100, share)
            cutoffs[name] = (base * cumulative + 99) // 100
    apply_medals(rows, cutoffs)
    for t in rows:
        t['penalty'] = math.floor(t['penalty'] / 60)
    state = 'pending' if now < start else ('finished' if now >= end else ('frozen' if frozen else 'running'))
    return dict(title=c.get('title', ''), start=start, end=end, freeze_at=start + freeze, frozen=frozen,
                revealed=reveal, state=state, problems=[problem_map[pid] for pid in public_ids], teams=rows,
                events=events if full_events else events[-800:], total_runs=len(events), medal_cutoffs=cutoffs, source=source_key(raw['path']),
                groups=dict(official='正式队伍', unofficial='打星队伍', girl='女队'),
                problem_total=int(meta.get('n_problems') or len(raw['problems'])),
                problem_reveal=dict(threshold=threshold, show_all=show_all, hidden=not show_all))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('数据源返回了重定向')


class Fetcher:
    def __init__(self):
        self.cache = {}
        self.opener = build_opener(NoRedirect)
        self.lock = threading.Lock()
        self.request_locks = {}
        self.xcpcio_origin = 'https://board.xcpcio.com/data/'
        self.iccpc_listings = {}
        self.started_at = time.time()
        self.traffic = {}

    def record(self, url, **counts):
        with self.lock:
            row = self.traffic.setdefault(urlsplit(url).netloc, {})
            for name, count in counts.items():
                row[name] = row.get(name, 0) + count

    def traffic_snapshot(self):
        with self.lock:
            return dict(since=self.started_at, origins=copy.deepcopy(self.traffic))

    def read_response(self, response, url, limit):
        content = response.read(limit + 1)
        self.record(url, wire_bytes=len(content))
        if len(content) > limit:
            raise ValueError('上游数据超过大小限制')
        encoding = getattr(response, 'headers', {}).get('Content-Encoding', '').lower()
        if encoding == 'gzip':
            with gzip.GzipFile(fileobj=BytesIO(content)) as stream:
                content = stream.read(limit + 1)
        elif encoding not in ('', 'identity'):
            raise ValueError('上游返回了不支持的压缩格式')
        if len(content) > limit:
            raise ValueError('上游解压数据超过大小限制')
        self.record(url, decoded_bytes=len(content))
        return content

    def iccpc_listing(self, path):
        """Read public page metadata to distinguish an unpublished board from a broken URL."""
        if not re.fullmatch(r'iccpc:[0-9a-f-]{36}', path):
            raise ValueError('不支持的数据源')
        with self.lock:
            cached = self.iccpc_listings.get(path)
        if cached and time.time() - cached['time'] < 60:
            return cached['data']
        uid = path.split(':')[1]
        request = Request('https://rank.iccpc.cn/r/' + uid,
                          headers={'User-Agent': 'Wannafly-XCPCBoard/2.0', 'Accept': 'text/html', 'Accept-Encoding': 'gzip'})
        self.record(request.full_url, requests=1)
        with self.opener.open(request, timeout=12) as response:
            content = self.read_response(response, request.full_url, 2 * 1024 * 1024)
        page = content.decode('utf-8')
        marker = re.search(r'\bwindow\.OR_BOOT\s*=\s*', page)
        if not marker:
            raise ValueError('CCPC 页面元数据缺失')
        boot, _ = json.JSONDecoder().raw_decode(page[marker.end():])
        contest = boot.get('Outrank', {})
        if (boot.get('UUID') != uid or contest.get('uuid') != uid
                or type(boot.get('HasRank')) is not bool or type(contest.get('is_warmup')) is not bool):
            raise ValueError('CCPC 页面赛事信息不匹配')
        dates = [datetime.fromisoformat(contest[k].replace('Z', '+00:00')) for k in ['start_time', 'end_time']]
        if any(d.tzinfo is None for d in dates) or dates[1] <= dates[0]:
            raise ValueError('CCPC 页面赛程格式不正确')
        data = dict(title=str(contest.get('title', ''))[:200], start=dates[0].timestamp(),
                    end=dates[1].timestamp(), is_warmup=contest['is_warmup'], has_rank=boot['HasRank'])
        with self.lock:
            self.iccpc_listings[path] = dict(data=data, time=time.time())
        return data

    def get(self, url, ttl=0):
        if not url.startswith(('https://board.xcpcio.com/data/', 'https://xcpcio.com/board/data/')) and not re.fullmatch(r'https://rank\.iccpc\.cn/upload/outrank_attach/[0-9a-f-]{36}/rank\.json', url) and url != 'https://cpc.csgrandeur.cn/upload/outrank_attach/88998553-ce66-46ec-a062-1beb357d774c/rank.json':
            raise ValueError('不支持的数据源')
        primary = 'https://board.xcpcio.com/data/'
        international = 'https://xcpcio.com/board/data/'
        if not url.startswith(primary):
            return self._get(url, ttl)
        suffix = url[len(primary):]
        with self.lock:
            preferred = self.xcpcio_origin
        origins = [preferred, international if preferred == primary else primary]
        for index, origin in enumerate(origins):
            try:
                data = self._get(origin + suffix, ttl)
            except HTTPError as exc:
                if index == 0 and exc.code == 403:
                    continue
                raise
            with self.lock:
                changed = self.xcpcio_origin != origin
                self.xcpcio_origin = origin
            if changed:
                LOG.info('XCPCIO data origin switched to %s after HTTP 403', origin)
            return data

    def _get(self, url, ttl):
        with self.lock:
            guard = self.request_locks.setdefault(url, threading.Lock())
        with guard:
            return self._fetch(url, ttl)

    def _fetch(self, url, ttl):
        # Each official origin has its own validators and cached response.
        with self.lock:
            old = self.cache.get(url)
        if old and time.time() - old['time'] < ttl:
            return old['data']
        headers = {'User-Agent': 'Wannafly-XCPCBoard/2.0 (cached spectator board)',
                   'Accept': 'application/json', 'Accept-Encoding': 'gzip'}
        if old:
            headers.update(old['validators'])
        self.record(url, requests=1)
        try:
            with self.opener.open(Request(url, headers=headers), timeout=12) as r:
                content = self.read_response(r, url, 32 * 1024 * 1024)
                data = json.loads(content)
                self.record(url, downloaded=1)
                validators = {}
                for key, target in [('ETag', 'If-None-Match'), ('Last-Modified', 'If-Modified-Since')]:
                    if r.headers.get(key):
                        validators[target] = r.headers[key]
        except HTTPError as exc:
            self.record(url, **{'not_modified' if exc.code == 304 else 'errors': 1})
            exc.close()
            if exc.code != 304 or not old:
                raise
            data, validators = old['data'], old['validators']
        with self.lock:
            self.cache[url] = dict(data=data, validators=validators, time=time.time())
        return data


def atomic_json(path, data, compressed=False):
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    if compressed:
        payload = gzip.compress(payload)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open(tmp, 'wb') as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.refresh_locks = {}
        self.raw = {}
        self.payload_cache = {}
        self.preference_cache = {}
        self.health = {}
        self.refresh_requested = set()
        self.fetcher = Fetcher()
        self.ratings = Ratings(self.directory)
        self.players = Players(self.directory)
        self.observation_cache = None
        self.wakeup = threading.Event()
        self.player_summary_wakeup = threading.Event()
        self.config_path = self.directory / 'config.json'
        if self.config_path.exists():
            self.config = json.loads(self.config_path.read_text())
            if any(s['id'] in ('xian', 'changchun', 'chengdu') for s in self.config['contests']):
                changed = False
                for default in [CHENGDU_STATION, WUHAN_STATION, GIRLS_STATION, NANJING_STATION, LESHAN_STATION,
                                SHENYANG_STATION, JINGZHOU_STATION, XIAMEN_STATION, VOCATIONAL_STATION,
                                SHANGHAI_STATION]:
                    if not any(s['id'] == default['id'] for s in self.config['contests']):
                        self.config['contests'].append(copy.deepcopy(default))
                        changed = True
                for station in self.config['contests']:
                    if (station['id'] == 'xiamen' and station['board_url'] in (
                            XIAMEN_STATION['board_url'], XIAMEN_STATION['warmup_board_url'])
                            and 'warmup_board_url' not in station):
                        station['warmup_board_url'] = XIAMEN_STATION['warmup_board_url']
                        changed = True
                    if (station['id'] == 'leshan' and station['board_url'] == LESHAN_STATION['warmup_board_url']
                            and 'archive_mode' not in station):
                        station['archive_mode'] = 'current'
                        changed = True
                if changed:
                    atomic_json(self.config_path, self.config)
        else:
            self.config = {'contests': [
                dict(id='xian', title='ICPC 西安', board_url='https://board.xcpcio.com/icpc/51st/xian-warmup?group=official', room='', freeze_after=4, reveal=False, profiles={}),
                dict(id='changchun', title='CCPC 长春', board_url='https://rank.iccpc.cn/r/8a3a28e3-f6b3-4a58-b4ac-fa8039fb2c72', room='', freeze_after=4, reveal=False, profiles={}),
                copy.deepcopy(CHENGDU_STATION), copy.deepcopy(WUHAN_STATION), copy.deepcopy(GIRLS_STATION),
                copy.deepcopy(NANJING_STATION), copy.deepcopy(LESHAN_STATION),
                copy.deepcopy(SHENYANG_STATION), copy.deepcopy(JINGZHOU_STATION), copy.deepcopy(XIAMEN_STATION),
                copy.deepcopy(VOCATIONAL_STATION), copy.deepcopy(SHANGHAI_STATION)]}
            atomic_json(self.config_path, self.config)
        for station in self.config['contests']:
            path = board_source(station['board_url'])[0]
            if path:
                self.load(path)
                previous = self.previous_path(path)
                if previous:
                    self.load(previous)
                self.inherit_preferences(path)

    def load(self, path):
        key = source_key(path)
        if key in self.raw:
            return
        for suffix in ['.json.gz', '.previous.json.gz']:
            try:
                data = json.loads(gzip.decompress((self.directory / (key + suffix)).read_bytes()))
                if data['path'] != path:
                    continue
                self.raw[key] = data
                self.health[key] = dict(last_success=data['fetched_at'], error='', checking=False)
                return
            except (OSError, ValueError, KeyError, EOFError):
                continue

    def previous_path(self, path):
        previous = warmup_path(path)
        if previous or not path.startswith('iccpc:'):
            return previous
        for station in self.config['contests']:
            if board_source(station['board_url'])[0] == path:
                parent = board_source(station.get('warmup_board_url', ''))[0]
                if parent.startswith('iccpc:') and parent != path:
                    return parent
        return ''

    def preference_sources(self, path):
        previous = self.previous_path(path)
        if not previous:
            return []
        key, old_key = source_key(path), source_key(previous)
        with self.lock:
            old, new = self.raw.get(old_key), self.raw.get(key)
            if not old or not new:
                return []
            if path.startswith('iccpc:') and not same_iccpc_contest(old, new):
                return []
            cached = self.preference_cache.get(key)
            if not cached or cached[0] is not old or cached[1] is not new:
                cached = (old, new, matching_teams(old, new))
                self.preference_cache[key] = cached
            return [dict(source=old_key, team_map=cached[2])] if cached[2] else []

    def inherit_preferences(self, path):
        with self.lock:
            links = self.preference_sources(path)
            if not links:
                return
            config = copy.deepcopy(self.config)
            changed = False
            cf_sync = []
            for station in config['contests']:
                if board_source(station['board_url'])[0] != path:
                    continue
                profiles = station.setdefault('profiles', {})
                target = profiles.setdefault(source_key(path), {})
                previous_bindings = cf_entries(target)
                for link in links:
                    previous = profiles.get(link['source'], {})
                    if link['source'] in target.get('inherited_sources', []) or not (previous.get('notes') or previous.get('public_groups') or previous.get('cf_bindings')):
                        continue
                    merge_public_profile(target, previous, link['team_map'], raw_member_map(self.raw[source_key(path)]))
                    target.setdefault('inherited_sources', []).append(link['source'])
                    changed = True
                cf_sync.extend(handle for identity, handle in cf_entries(target).items() if identity not in previous_bindings)
            if changed:
                atomic_json(self.config_path, config)
                self.config = config
                self.ratings.request_sync(cf_sync)

    def preference_key(self, station):
        path = board_source(station['board_url'])[0]
        key = source_key(path)
        raw = self.raw.get(key)
        if path.startswith('iccpc:') and (not raw or not raw.get('teams')):
            parent = board_source(station.get('warmup_board_url', ''))[0]
            old_key = source_key(parent)
            old = self.raw.get(old_key, {})
            if (parent and parent != path and old.get('provider') == 'iccpc'
                    and (not raw or same_iccpc_contest(old, raw))):
                return old_key
        return key

    def public_station(self, station):
        path, _, group = board_source(station['board_url'])
        profile_key = self.preference_key(station)
        profile = station.get('profiles', {}).get(profile_key, {})
        raw = self.raw.get(source_key(path))
        preview = None
        if profile_key != source_key(path):
            old = self.raw[profile_key]
            members = raw_member_map(old)
            preview = dict(source=profile_key, teams=[
                dict(id=iccpc_team_id(t['id']), name=localized(t.get('name', t.get('team_name'))),
                     organization=localized(t.get('school', t.get('organization'))),
                     members=members.get(iccpc_team_id(t['id']), []),
                     location=iccpc_team_id(t['id'])) for t in entries(old['teams'])])
        start, end = None, None
        if raw:
            def contest_time(field):
                value = raw.get('config', {}).get(field)
                if value is None:
                    return None
                if raw.get('provider') == 'iccpc':
                    parsed = datetime.fromisoformat(str(value))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=ZoneInfo(raw.get('time_context', {}).get('wall_clock_timezone', 'Asia/Shanghai')))
                    return parsed.timestamp()
                return epoch(value)
            start, end = contest_time('start_time'), contest_time('end_time')
        else:
            listing = self.health.get(source_key(path), {}).get('listing', {})
            start, end = listing.get('start'), listing.get('end')
        archive_mode = station.get('archive_mode', 'auto')
        archived = archive_mode == 'past' or (archive_mode == 'auto' and end is not None and end <= time.time())
        links = copy.deepcopy(self.preference_sources(path))
        for link in links:
            previous = station.get('profiles', {}).get(link['source'], {})
            link['public_group_map'] = {}
            for old in previous.get('public_groups', []):
                matches = [g for g in profile.get('public_groups', []) if g['id'] == old['id'] or g['name'] == old['name']]
                if len(matches) == 1:
                    link['public_group_map'][old['id']] = matches[0]['id']
        return {**{k: v for k, v in station.items() if k != 'profiles'}, 'source': source_key(path), 'media': station_media(station),
                'pinned': station.get('pinned', station['id'] == 'wuhan'), 'start_time': start, 'end_time': end,
                'archive_mode': archive_mode, 'archived': archived,
                'contest_type': contest_type(station), 'contest_type_mode': station.get('contest_type', 'auto'),
                'show_member_names': station.get('show_member_names') is True,
                'preference_sources': links, 'preference_preview': preview,
                'upstream_group': group, 'notes': profile.get('notes', {}),
                'cf_bindings': profile.get('cf_bindings', {}),
                'cf_users': self.ratings.snapshot(b['handle'] for members in profile.get('cf_bindings', {}).values() for b in members),
                'public_groups': profile.get('public_groups', []), 'default_group': profile.get('default_group', 'all')}

    def stations(self):
        with self.lock:
            stations = [self.public_station(s) for s in self.config['contests']]
            stations.sort(key=lambda s: -(s['start_time'] or 0))
            return stations

    def station(self, sid):
        with self.lock:
            return copy.deepcopy(next(s for s in self.config['contests'] if s['id'] == sid))

    def update(self, sid, data):
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}', sid):
            raise ValueError('赛站 ID 仅支持小写字母、数字和短横线')
        with self.lock:
            config = copy.deepcopy(self.config)
            station = next((s for s in config['contests'] if s['id'] == sid), None)
            if station is None:
                if len(config['contests']) >= 20:
                    raise ValueError('最多支持 20 个赛站')
                station = dict(id=sid, title=sid, board_url='', room='', freeze_after=4, reveal=False, profiles={})
                config['contests'].append(station)
            previous_path = board_source(station['board_url'])[0]
            previous_bindings = cf_entries(station.get('profiles', {}).get(self.preference_key(station), {}))
            if 'title' in data:
                station['title'] = str(data['title']).strip()[:80] or sid
            if 'pinned' in data:
                if not isinstance(data['pinned'], bool):
                    raise ValueError('置顶选项格式错误')
                station['pinned'] = data['pinned']
            if 'show_member_names' in data:
                if type(data['show_member_names']) is not bool:
                    raise ValueError('姓名显示选项格式错误')
                station['show_member_names'] = data['show_member_names']
            if 'archive_mode' in data:
                if data['archive_mode'] not in ('auto', 'current', 'past'):
                    raise ValueError('请选择自动归档、保留在当前赛事或收入往期赛事')
                station['archive_mode'] = data['archive_mode']
            if 'contest_type' in data:
                if data['contest_type'] not in ('auto', 'regional', 'provincial'):
                    raise ValueError('请选择自动分类、区域赛或省赛')
                station['contest_type'] = data['contest_type']
            if 'board_url' in data:
                station['board_url'] = board_source(data['board_url'])[1]
            if 'room' in data:
                station['room'] = room_id(data['room'])
                if 'media' in station and 'media' not in data:
                    items = copy.deepcopy(station['media'])
                    index = next((i for i, item in enumerate(items) if item['type'] == 'live'), None)
                    if station['room']:
                        item = dict(url=station['room'], title=items[index]['title'] if index is not None else '')
                        if index is None:
                            items.insert(0, item)
                        else:
                            items[index] = item
                    elif index is not None:
                        items.pop(index)
                    station['media'] = clean_media(items)
            if 'media' in data:
                station['media'] = clean_media(data['media'])
                station['room'] = next((item['url'].rsplit('/', 1)[-1] for item in station['media'] if item['type'] == 'live'), '')
            if 'freeze_after' in data:
                value = float(data['freeze_after'])
                if not math.isfinite(value) or not 0 <= value <= 24:
                    raise ValueError('封榜时间应为开赛后 0–24 小时')
                station['freeze_after'] = value
            if 'reveal' in data:
                if not isinstance(data['reveal'], bool):
                    raise ValueError('解封选项格式错误')
                station['reveal'] = data['reveal']
            path = board_source(station['board_url'])[0]
            key = source_key(path)
            if 'reveal' in data and data.get('source', key) != key:
                raise ValueError('榜单已切换，请刷新后揭榜')
            if previous_path and path != previous_path:
                station['reveal'] = False
            if any(k in data for k in ['notes', 'public_groups', 'default_group', 'cf_bindings', 'cf_binding', 'team_groups']):
                profile_key = self.preference_key(station)
                if data.get('source') != profile_key:
                    raise ValueError('榜单已切换，请刷新后编辑分组和备注')
                profile = station['profiles'].setdefault(profile_key, {})
                if 'cf_bindings' in data or 'cf_binding' in data:
                    raw = self.raw.get(profile_key)
                    if not raw:
                        raise ValueError('榜单名单加载后才能绑定 CF 账号')
                    teams = build_board(raw, station)['teams']
                    if 'cf_bindings' in data:
                        profile['cf_bindings'] = clean_bindings(data['cf_bindings'], teams)
                    if 'cf_binding' in data:
                        binding = data['cf_binding']
                        if not isinstance(binding, dict) or not isinstance(binding.get('team'), str):
                            raise ValueError('CF 绑定格式错误')
                        tid = binding['team']
                        clean = clean_bindings({tid:binding.get('members')}, teams)
                        profile.setdefault('cf_bindings', {}).pop(tid, None)
                        profile['cf_bindings'].update(clean)
                if 'notes' in data:
                    if not isinstance(data['notes'], dict) or len(data['notes']) > 5000:
                        raise ValueError('备注格式错误')
                    profile['notes'] = {str(k)[:100]: str(v)[:100] for k, v in data['notes'].items() if str(v).strip()}
                if 'public_groups' in data:
                    groups = data['public_groups']
                    if not isinstance(groups, list) or len(groups) > 50:
                        raise ValueError('最多支持 50 个公共分组')
                    clean = []
                    for g in groups:
                        gid = str(g['id'])
                        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,60}', gid) or gid in [x['id'] for x in clean] or not isinstance(g['teams'], list):
                            raise ValueError('分组格式错误')
                        clean.append(dict(id=gid, name=str(g['name'])[:60], teams=list(dict.fromkeys(str(t)[:100] for t in g['teams']))[:5000]))
                    profile['public_groups'] = clean
                if 'team_groups' in data:
                    change = data['team_groups']
                    if not isinstance(change, dict) or not isinstance(change.get('team'), str):
                        raise ValueError('队伍分组格式错误')
                    tid = change['team']
                    raw = self.raw.get(profile_key)
                    if not raw or tid not in raw_member_map(raw):
                        raise ValueError('队伍不存在，请刷新名单')
                    add, remove = change.get('add', []), change.get('remove', [])
                    if not all(isinstance(values, list) and len(values) <= 50
                               and all(isinstance(gid, str) for gid in values) for values in [add, remove]):
                        raise ValueError('请选择有效的分组')
                    add, remove = set(add), set(remove)
                    groups = profile.get('public_groups', [])
                    known = {g['id'] for g in groups}
                    if not (add | remove) <= known:
                        raise ValueError('分组已变更，请刷新后重新选择')
                    if add & remove:
                        raise ValueError('不能同时加入和移出同一分组')
                    for group in groups:
                        if group['id'] in remove:
                            group['teams'] = [t for t in group['teams'] if t != tid]
                        elif group['id'] in add and tid not in group['teams']:
                            group['teams'].append(tid)
                if 'default_group' in data:
                    value = str(data['default_group'])
                    if value != 'all' and value not in [g['id'] for g in profile.get('public_groups', [])]:
                        raise ValueError('公共默认分组不存在')
                    profile['default_group'] = value
                if profile.get('default_group', 'all') not in ['all'] + [g['id'] for g in profile.get('public_groups', [])]:
                    profile['default_group'] = 'all'
            atomic_json(self.config_path, config)
            self.config = config
            self.load(path) if path else None
            if path and path != previous_path:
                self.refresh_requested.add(source_key(path))
            if self.previous_path(path):
                self.load(self.previous_path(path))
            self.inherit_preferences(path)
            saved = self.station(sid)
            current = saved.get('profiles', {}).get(self.preference_key(saved), {})
            self.ratings.request_sync(handle for identity, handle in cf_entries(current).items() if identity not in previous_bindings)
        self.wakeup.set()
        return self.public_station(self.station(sid))

    def cf_handles(self):
        with self.lock:
            return list(dict.fromkeys([b['handle'] for s in self.config['contests'] for p in s.get('profiles', {}).values()
                                      for members in p.get('cf_bindings', {}).values() for b in members] + self.players.handles()))

    def cf_contests(self):
        return [dict(source=s['source'], start_time=s['start_time'], end_time=s['end_time'],
                     handles=[b['handle'] for members in s['cf_bindings'].values() for b in members])
                for s in self.stations()]

    def player_observations(self):
        """Reuse public scoring/freeze rules; no network work in the directory API."""
        with self.lock:
            signature = (id(self.config), tuple((k, id(v)) for k, v in self.raw.items()), int(time.time()) // 10)
            if self.observation_cache and self.observation_cache[0] == signature:
                return self.observation_cache[1]
            result = {}
            for station in self.config['contests']:
                active = source_key(board_source(station['board_url'])[0])
                keys = set(station.get('profiles', {})) | {active}
                previous = self.previous_path(board_source(station['board_url'])[0])
                if previous:
                    keys.add(source_key(previous))
                for key in keys:
                    raw = self.raw.get(key)
                    if not raw:
                        continue
                    # A retained warmup source must never inherit a formal reveal flag.
                    settings = station if key == active else {**station, 'reveal': False}
                    try:
                        board = build_board(raw, settings)
                    except (ValueError, KeyError, TypeError):
                        continue
                    title = station['title'] + (' · 旧榜单' if key != active else '')
                    url = station['board_url'] if key == active else (
                        'https://rank.iccpc.cn/r/' + raw['path'].split(':', 1)[1] if raw['path'].startswith('iccpc:')
                        else 'https://board.xcpcio.com/' + raw['path'])
                    bindings = station.get('profiles', {}).get(key, {}).get('cf_bindings', {})
                    for team in board['teams']:
                        for member in dict.fromkeys(team.get('members', []) + [b['member'] for b in bindings.get(team['id'], [])]):
                            oid = observation_id(key, team['id'], member)
                            result[oid] = dict(id=oid, source=key, station_id=station['id'],
                                team_id=team['id'], member=member, team_name=team['name'],
                                school=team['organization'], title=title, board_url=url,
                                start=board['start'], rank=team['ranks'].get('official'),
                                solved=team['solved'], penalty=team['penalty'],
                                medal=team.get('medal', ''), final=board['state']=='finished' and not board['frozen'],
                                frozen=board['frozen'], state=board['state'],
                                handles=[b['handle'] for b in bindings.get(team['id'], []) if b['member']==member],
                                official='official' in team['groups'] and 'unofficial' not in team['groups'],
                                current_source=key==active)
            self.observation_cache = (signature, result)
            return result

    def player_candidates(self, query):
        q = query.get('q', [''])[0].casefold()[:200]
        players = self.players.all(True)
        observations = self.player_observations()
        owner = {a['id']:p['id'] for p in players for a in p['appearances']}
        if query.get('bound_unlisted', [''])[0] == '1':
            users = self.ratings.snapshot([h for a in observations.values() for h in a['handles']] +
                                          [h for p in players for h in p['handles']])
            candidates = bound_candidates(observations, players, users)
        else:
            candidates = [{**a, 'player_id':owner.get(a['id'], '')} for a in observations.values()]
        def searchable(candidate):
            records = candidate.get('appearances', [candidate])
            return ' '.join([*(value for a in records for value in [a['member'], a['school'], a['team_name'], *a['handles']]),
                             *(a.get('handle', '') for a in candidate.get('accounts', []))]).casefold()
        rows = [a for a in candidates if all(word in searchable(a) for word in q.split())]
        rows.sort(key=lambda a: (-(a['start'] or 0), a['school'], a['member'], a['team_id']))
        return dict(candidates=rows[:500], total=len(rows))

    def player_rows(self, admin=False):
        observations = self.player_observations()
        players = [p for p in self.players.all(admin) if admin or p['handles']]
        users = self.ratings.snapshot(h for p in players for h in p['handles'])
        for p in players:
            p['accounts'] = [dict(configured_handle=h, **users.get(h.casefold(), {})) for h in p['handles']]
            p['appearances'] = [{**a, **observations.get(a['id'], {})} for a in p['appearances']]
            p['appearances'].sort(key=lambda a: -(a.get('start') or 0))
            p.setdefault('summary', dict(cpc_id='', official=[None]*3, star=[None]*3))
            if p['summary'].get('official_source')=='board':
                # These are explicitly partial local totals, kept separate from the backup.
                final = [a for a in p['appearances'] if a.get('final') and a.get('official') and a.get('current_source')]
                p['summary']['official'] = [sum(a.get('medal')==m for a in final) for m in ['gold','silver','bronze']] if final else [None]*3
            p['rating'] = max((a['rating'] for a in p['accounts'] if isinstance(a.get('rating'), int)), default=None)
            p['max_rating'] = max((a['max_rating'] for a in p['accounts'] if isinstance(a.get('max_rating'), int)), default=None)
        return players

    def player_catalog(self, query, admin=False):
        archived = admin and query.get('archived', [''])[0] == '1'
        players = [p for p in self.player_rows(admin) if p['handles'] and p['archived'] == archived]
        schools = sorted({p['school'] for p in players if p['school']})
        q, school = query.get('q', [''])[0].casefold()[:200], query.get('school', [''])[0]
        rows = [p for p in players if (not school or p['school']==school) and all(
            word in ' '.join([p['name'], p['school'], *p['aliases'], *p['handles'],
                              *(a.get('handle', '') for a in p['accounts'])]).casefold() for word in q.split())]
        order = query.get('sort', ['rating'])[0]
        if order == 'name':
            rows.sort(key=lambda p:(p['name'], p['id']))
        else:
            field = 'max_rating' if order=='max_rating' else 'updated_at' if order=='updated' else 'rating'
            rows.sort(key=lambda p:(-(p.get(field) if p.get(field) is not None else -1), p['name'], p['id']))
        return dict(players=[{k:v for k,v in p.items() if k!='appearances'} | {'appearance_count':len(p['appearances'])}
                             for p in rows],
                    total=len(rows), total_players=len(players), schools=schools)

    def player_detail(self, pid, admin=False):
        return next((p for p in self.player_rows(admin) if p['id']==pid), None)

    def cpc_summary(self, data):
        # Medal totals come directly from the summary, without adding local awards.
        value = str(data.get('cpc_id', '')).strip()
        if value.startswith('https://cpcfinder.com/student/'):
            value = urlsplit(value).path.split('/')[-1]
        if value:
            if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', value):
                raise ValueError('请填写有效的 CPC Finder 选手链接或 ID')
            url = 'https://cpcfinder.com/api/student/' + value
        else:
            url = 'https://cpcfinder.com/api/student?' + urlencode(dict(
                name=data.get('name', ''), school=data.get('school', ''), current=1, pageSize=100))
        try:
            request = Request(url, headers={'User-Agent':'Wannafly-XCPCBoard/2.0', 'Accept':'application/json'})
            with build_opener(NoRedirect).open(request, timeout=8) as response:
                content = response.read(1024*1024+1)
            if len(content)>1024*1024:
                raise ValueError('CPC Finder 返回内容过大')
            rows = json.loads(content).get('data')
        except (OSError, ValueError) as error:
            raise ValueError('CPC Finder 摘要暂不可用，请稍后重试') from error
        if isinstance(rows, dict):
            rows = [rows]
        norm = lambda v: ''.join(unicodedata.normalize('NFKC', str(v)).split()).casefold()
        matches = [r for r in rows or [] if isinstance(r, dict) and norm(r.get('name'))==norm(data.get('name'))
                   and norm(r.get('schoolName'))==norm(data.get('school'))]
        if len(matches)!=1:
            raise ValueError('没有唯一的同名同校摘要，请核对姓名、学校及 CPC Finder 选手 ID')
        row = matches[0]
        if value and row.get('studentId')!=value:
            raise ValueError('CPC Finder 返回的选手身份不匹配')
        counts = [row.get(k) for k in ['goldCount', 'silverCount', 'bronzeCount']]
        if any(type(n) is not int or not 0<=n<=1000 for n in counts):
            raise ValueError('CPC Finder 未提供有效的金银铜汇总')
        return dict(cpc_id=row['studentId'], official=counts, cpc_updated_at=time.time())

    def cpc_awards(self, cpc_id):
        if not isinstance(cpc_id,str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',cpc_id):
            raise ValueError('CPC Finder 选手 ID 格式错误')
        request = Request('https://cpcfinder.com/api/student/'+cpc_id+'/awards',
                          headers={'User-Agent':'Wannafly-XCPCBoard/2.0','Accept':'application/json'})
        try:
            with build_opener(NoRedirect).open(request,timeout=8) as response:
                content = response.read(2*1024*1024+1)
            if len(content)>2*1024*1024:
                raise ValueError('返回内容过大')
            awards = json.loads(content).get('data')
            if not isinstance(awards,list) or len(awards)>5000:
                raise ValueError('返回格式错误')
            return awards
        except (OSError,ValueError) as exc:
            raise ValueError('CPC Finder 代表队名暂不可用，请稍后重试') from exc

    def cpc_contest_cutoffs(self, contest_id, total=0, official_total=0):
        if type(contest_id) is not int or contest_id<=0:
            raise ValueError('赛事 ID 无效')
        now=time.time()
        cached=self.players.cached_medal_cutoffs(contest_id,now)
        if cached and (not total or cached['total_teams']==total) and (not official_total or cached['official_teams']==official_total):
            return cached
        request=Request('https://cpcfinder.com/api/contest/'+str(contest_id)+'/awards',
                        headers={'User-Agent':'Wannafly-XCPCBoard/2.0','Accept':'application/json'})
        with build_opener(NoRedirect).open(request,timeout=10) as response:
            content=response.read(8*1024*1024+1)
        if len(content)>8*1024*1024:raise ValueError('赛事榜单过大')
        teams=json.loads(content).get('data')
        if not isinstance(teams,list):raise ValueError('赛事榜单格式错误')
        result=medal_cutoffs(teams,total,official_total)
        self.players.save_medal_cutoffs(contest_id,result,now)
        return result

    def cpc_representative_team(self, cpc_id, extra_sources=()):
        awards={}
        for source in [dict(cpc_id=cpc_id),*extra_sources]:
            for award in self.cpc_awards(source['cpc_id']):
                if not isinstance(award,dict):continue
                key=(award.get('contestId'),award.get('teamId'))
                if None in key:key=('award',award.get('awardId'))
                if key not in awards or award.get('official') is True:
                    awards[key]=award
        awards=list(awards.values());counts=[0,0,0];pending=0
        for award in awards:
            if award.get('official') is not False:continue
            try:
                cutoffs=self.cpc_contest_cutoffs(award.get('contestId'),award.get('totalTeams',0),award.get('totalOfficialTeams',0))
                medal=star_medal(award.get('rank'),cutoffs)
                if medal is None:raise ValueError('打星排名缺失')
                if medal<3:counts[medal]+=1
            except (OSError,ValueError,sqlite3.Error):
                pending+=1
        official=[sum(a.get('official') is True and a.get('medalType')==m for a in awards) for m in ['GOLD','SILVER','BRONZE']]
        return {**representative_team(awards),'regional_best':regional_best(awards),
                'star':counts,'star_pending':pending,'official':official}

    def refresh_player_summary(self, pid, now=None):
        now = time.time() if now is None else now
        candidate = next((p for p in self.players.summary_candidates(include_unlinked=True) if p['id']==pid),None)
        if not candidate:
            return dict(ok=True,skipped=True)
        output,errors = {},[]
        try:
            if not candidate['summary'].get('cpc_id'):
                result = self.cpc_summary(dict(name=candidate['name'], school=candidate['school']))
                if not self.players.link_cpc_summary(candidate, result, now):
                    return dict(ok=True, skipped=True)
                output['linked'] = True
                candidate = next((p for p in self.players.summary_candidates() if p['id']==pid), None)
                if not candidate:
                    return dict(ok=True, skipped=True)
            sources=candidate['cpc_sources']
            results=[result] if output.get('linked') else [self.cpc_summary(dict(name=candidate['name'],school=source['school'],cpc_id=source['cpc_id'])) for source in sources]
            result=results[0]
        except (ValueError,OSError,sqlite3.Error) as exc:
            self.players.record_summary_attempt(pid,str(exc),now)
            LOG.warning('Player summary refresh %s failed: %s',pid,str(exc)[:240])
            return dict(ok=False,error=str(exc)[:240])
        if candidate['summary'].get('official_source')=='cpcfinder' and len(sources)==1:
            try:
                output.update(self.players.update_cpc_summary(candidate,result['official'],now) or dict(skipped=True))
            except (ValueError,sqlite3.Error) as exc:
                errors.append(str(exc))
        try:
            team = self.cpc_representative_team(candidate['summary']['cpc_id'],sources[1:])
            if candidate['summary'].get('official_source')=='cpcfinder' and len(sources)>1:
                output.update(self.players.update_cpc_summary(candidate,team['official'],now) or dict(skipped=True))
            if self.players.update_representative_team(candidate,team,now):
                output['representative_team'] = team['name']
                output['regional_best'] = team.get('regional_best')
            if 'star' in team:
                self.players.update_star_summary(candidate,team['star'],team.get('star_pending',0),now)
                output['star']=team['star']
                if team.get('star_pending'):errors.append(str(team['star_pending'])+' 场打星成绩待核对')
        except (ValueError,OSError,sqlite3.Error) as exc:
            errors.append(str(exc))
        error = '; '.join(errors)[:240]
        self.players.record_summary_attempt(pid,error,now)
        if error:
            LOG.warning('Player summary refresh %s failed: %s',pid,error)
        return dict(ok=not errors,**output,**(dict(error=error) if error else {}))

    def player_summary_worker(self):
        """Discover missing CPC identities and refresh CF players serially."""
        while True:
            due = []
            try:
                now = time.time()
                due = [p for p in self.players.summary_candidates(include_unlinked=True)
                       if (not p['summary'].get('cpc_id') or now-p['team_updated_at']>=86400 or p['summary'].get('star_pending',0)>0 or (
                           p['summary'].get('official_source')=='cpcfinder'
                           and now-p['summary'].get('cpc_updated_at',0)>=86400))
                       and now-p['attempted_at']>=3600]
                due.sort(key=lambda p:p['summary'].get('cpc_updated_at',0))
                if due:
                    self.refresh_player_summary(due[0]['id'],now)
            except Exception:
                LOG.exception('Player summary worker failed; retaining existing data')
            self.player_summary_wakeup.wait(2 if due else 60)
            self.player_summary_wakeup.clear()

    def save_player(self, data):
        if data.get('action') == 'archive':
            with self.lock:
                ids = self.players.set_archived(data.get('players'), data.get('archived'))
                self.payload_cache.clear()
                if not data['archived']:
                    self.ratings.request_sync(h for p in self.players.all(True) if p['id'] in ids for h in p['handles'])
                    self.player_summary_wakeup.set()
            return dict(ok=True, updated=ids)
        if data.get('action')=='cpc_summary':
            candidate=next((p for p in self.players.summary_candidates() if p['id']==data.get('id')),None)
            value=str(data.get('cpc_id','')).removeprefix('https://cpcfinder.com/student/')
            if (candidate and len(candidate['cpc_sources'])>1 and value==candidate['summary']['cpc_id']
                    and data.get('name')==candidate['name'] and data.get('school')==candidate['school']):
                for source in candidate['cpc_sources']:
                    self.cpc_summary(dict(name=candidate['name'],school=source['school'],cpc_id=source['cpc_id']))
                highlights=self.cpc_representative_team(value,candidate['cpc_sources'][1:])
                return dict(cpc_id=value,official=highlights['official'],cpc_updated_at=time.time())
            return self.cpc_summary(data)
        with self.lock:
            handles = data.get('handles', [])
            if isinstance(handles, list) and all(isinstance(h, str) for h in handles):
                users = self.ratings.snapshot(self.players.handles() + handles)
                canonical = lambda h: users.get(h.casefold(), {}).get('handle', h).casefold()
                wanted = {canonical(h) for h in handles}
                for other in self.players.all(True):
                    if other['id'] != data.get('id') and wanted.intersection(canonical(h) for h in other['handles']):
                        raise Conflict('该 CF 账号或历史名称已关联其他选手')
            pid = self.players.save(data, self.player_observations())
            player = self.player_detail(pid, True)
            self.ratings.request_sync(player['handles'])
            self.payload_cache.clear()
            self.player_summary_wakeup.set()
            return self.player_detail(pid, True)

    def import_public(self, sid, data):
        with self.lock:
            target = self.board(sid)
            if data.get('source') != self.preference_key(self.station(sid)):
                raise ValueError('目标榜单已切换，请重新预览导入')
            if not target['board'] and target['station']['preference_preview']:
                target['board'] = dict(teams=target['station']['preference_preview']['teams'])
            if not target['board']:
                raise ValueError('目标榜单名单尚未加载')
            requests, names = data.get('sources'), data.get('groups')
            if not isinstance(requests, list) or not 1 <= len(requests) <= 20 or not all(isinstance(r, dict) for r in requests):
                raise ValueError('请选择要导入的赛事')
            if not isinstance(names, list) or not 1 <= len(names) <= 50 or not all(isinstance(n, str) for n in names):
                raise ValueError('请选择要导入的分组')
            if type(data.get('apply', False)) is not bool:
                raise ValueError('导入选项格式错误')
            requested = {r.get('id'): r.get('source') for r in requests}
            if sid in requested or len(requested) != len(requests):
                raise ValueError('不能从当前赛事或重复赛事导入')
            sources = []
            for station in self.stations():
                if station['id'] not in requested:
                    continue
                if self.preference_key(self.station(station['id'])) != requested[station['id']]:
                    raise ValueError('来源榜单已切换，请重新预览导入')
                source = self.board(station['id'])
                if not source['board'] and source['station']['preference_preview']:
                    source['board'] = dict(teams=source['station']['preference_preview']['teams'])
                if not source['board']:
                    raise ValueError('来源榜单名单尚未加载：' + station['title'])
                sources.append(source)
            if len(sources) != len(requested):
                raise ValueError('来源赛事不存在')
            plan = plan_import(target, sources, names)
            result = dict(plan=plan, applied=data.get('apply', False))
            if result['applied']:
                result['station'] = self.update(sid, dict(source=data['source'], **{k:plan[k] for k in ['notes', 'public_groups', 'cf_bindings']}))
            return result

    def sync_interval(self, station, now=None):
        """Poll live scores promptly; leave stable historical boards alone."""
        now = time.time() if now is None else now
        start, end = station.get('start_time'), station.get('end_time')
        if start is None:
            interval = 60
        elif now < start - 3600:
            interval = 600
        elif now < start - 300:
            interval = 60
        elif end is None or now < end:
            interval = POLL
        elif now < end + 3600:
            interval = 60
        elif now < end + 86400:
            interval = 900
        else:
            interval = 21600
        health = self.health.get(station.get('source'), {})
        errors = health.get('consecutive_errors', 0)
        if errors:
            interval = max(interval, min(900, POLL * 2 ** min(errors, 6)))
        return max(POLL, interval)

    def refresh_due(self, station, now=None):
        now = time.time() if now is None else now
        with self.lock:
            key = station['source']
            health = self.health.get(key, {})
            if key in self.refresh_requested:
                return True
            if now < health.get('retry_at', 0):
                return False
            last = health.get('last_attempt', health.get('last_success', 0))
            return not last or now - last >= self.sync_interval(station, now)

    def refresh(self, station):
        path, board_url, _ = board_source(station['board_url'])
        if not path:
            return
        key = source_key(path)
        with self.lock:
            guard = self.refresh_locks.setdefault(key, threading.Lock())
        if not guard.acquire(blocking=False):
            return
        try:
            with self.lock:
                self.refresh_requested.discard(key)
                self.health.setdefault(key, {})['checking'] = True
            if path.startswith('iccpc:'):
                try:
                    payload = self.fetcher.get('https://rank.iccpc.cn/upload/outrank_attach/' + path.split(':')[1] + '/rank.json')
                except HTTPError as exc:
                    with self.lock:
                        has_snapshot = key in self.raw
                    if exc.code != 404 or has_snapshot:
                        raise
                    try:
                        listing = self.fetcher.iccpc_listing(path)
                    except Exception:
                        raise exc
                    if listing['has_rank']:
                        raise
                    if exc.fp is not None:
                        exc.close()
                    with self.lock:
                        self.health[key] = dict(awaiting_publication=True, listing=listing,
                                                error='', last_attempt=time.time(), checking=False)
                    return
                raw = iccpc_raw(payload, path)
                # Some providers publish the schedule before the formal roster.
                # Retain a verified warmup roster for follows and account editing.
                previous_path = self.previous_path(path)
                if not raw['teams'] and previous_path and source_key(previous_path) not in self.raw:
                    self.refresh(dict(station, board_url=station['warmup_board_url'], reveal=False))
            else:
                origin = 'https://xcpcio.com/board/data/' if board_url.startswith('https://xcpcio.com/board/') else 'https://board.xcpcio.com/data/'
                base = f'{origin}{path}/'
                c = self.fetcher.get(base + 'config.json', ttl=60)
                with ThreadPoolExecutor(max_workers=3) as pool:
                    ft = pool.submit(self.fetcher.get, base + 'team.json', 300)
                    fr = pool.submit(self.fetcher.get, base + 'run.json')
                    org = c.get('organizations', [])
                    if isinstance(org, dict) and 'url' in org:
                        # DataItem URLs must remain local to this contest directory.
                        if not re.fullmatch(r'[A-Za-z0-9_-]+\.json', org['url']):
                            raise ValueError('不支持的学校数据路径')
                        org = self.fetcher.get(base + org['url'], ttl=3600)
                    raw = dict(path=path, config=c, teams=ft.result(), runs=fr.result(), organizations=org, fetched_at=time.time())
            with self.lock:
                previous = self.raw.get(key)
            if previous and ((entries(previous['teams']) and not entries(raw['teams'])) or (entries(previous['runs']) and not entries(raw['runs']))):
                raise ValueError('上游返回了空榜，保留最近一次完整快照')
            build_board(raw, station)  # Validate before replacing a known-good snapshot.
            target = self.directory / (key + '.json.gz')
            changed = not previous or {k:v for k,v in raw.items() if k != 'fetched_at'} != {k:v for k,v in previous.items() if k != 'fetched_at'}
            if changed or time.time() - (target.stat().st_mtime if target.exists() else 0) >= 60:
                if target.exists() and changed:
                    atomic_json(self.directory / (key + '.previous.json.gz'), previous, compressed=True)
                atomic_json(target, raw, compressed=True)
            with self.lock:
                self.raw[key] = raw
                self.health[key] = dict(last_success=raw['fetched_at'], last_attempt=time.time(), error='', checking=False)
                self.inherit_preferences(path)
        except Exception as exc:
            LOG.warning('Refresh %s failed: %s', path, exc)
            with self.lock:
                health = self.health.setdefault(key, {})
                retry_at = 0
                if isinstance(exc, HTTPError) and exc.code in (429, 503):
                    retry = exc.headers.get('Retry-After', '')
                    try:
                        retry_at = time.time() + float(retry) if retry.isdigit() else parsedate_to_datetime(retry).timestamp()
                    except (TypeError, ValueError, OverflowError):
                        pass
                health.update(error=str(exc)[:240], last_attempt=time.time(), retry_at=retry_at,
                              consecutive_errors=health.get('consecutive_errors', 0) + 1,
                              checking=False, awaiting_publication=False)
        finally:
            guard.release()

    def board(self, sid):
        station = self.station(sid)
        path = board_source(station['board_url'])[0]
        key = source_key(path)
        with self.lock:
            raw = self.raw.get(key)
            health = copy.deepcopy(self.health.get(key, {}))
        age = max(0, time.time() - health.get('last_success', 0)) if raw else None
        public = self.public_station(station)
        interval = self.sync_interval(public)
        empty_roster = bool(raw and raw.get('provider') == 'iccpc' and not raw.get('teams'))
        if empty_roster:
            health.update(awaiting_publication=True, listing=dict(is_warmup='热身' in raw['config'].get('title', '')))
        return dict(station=public, board=build_board(raw, station) if raw and not empty_roster else None,
                    health={**health, 'age': age, 'stale': bool(raw and (health.get('error') or age > interval * 3)),
                            'configured': bool(path), 'poll_seconds': interval}, server_time=time.time())

    def submissions(self, sid, source, team_id, history_key):
        with self.lock:
            station = copy.deepcopy(self.station(sid))
            key = source_key(board_source(station['board_url'])[0])
            raw = self.raw.get(key)
        if source != key:
            raise ValueError('榜单已切换，请刷新后重新打开提交历史')
        if raw is None:
            raise ValueError('榜单数据尚未公布')
        # Reuse the scoring adapter's filtering and freeze protection, but retain
        # the complete history instead of the feed's most recent 800 events.
        b = build_board(raw, station, full_events=True)
        team = next((t for t in b['teams'] if t['id'] == team_id), None)
        if team is None:
            raise LookupError('队伍不存在')
        problem = next((b['problems'][i] for i, p in enumerate(team['problems'])
                        if p['history_key'] == history_key), None)
        if problem is None:
            if not any(p['history_key'] == history_key for p in team.get('hidden_problems', [])):
                raise LookupError('题目不存在，请刷新榜单后重试')
            problem = dict(label='?', color='#e6e9ef')
        events = [e for e in reversed(b['events']) if e['team_id'] == team_id and e['history_key'] == history_key]
        return dict(source=key, team={k:team[k] for k in ['id', 'name', 'organization', 'location']},
                    problem={k:problem[k] for k in ['label', 'color']}, submissions=events,
                    total=len(events), start=b['start'], frozen=b['frozen'], server_time=time.time())

    def worker(self):
        last_log = time.time()
        while True:
            self.wakeup.clear()
            stations = self.stations()
            unique = {s['source']: s for s in stations if s['board_url']}
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(self.refresh, [s for s in unique.values() if self.refresh_due(s)]))
            if time.time() - last_log >= 900:
                LOG.info('Upstream traffic: %s', json.dumps(self.fetcher.traffic_snapshot(), separators=(',', ':')))
                last_log = time.time()
            self.wakeup.wait(POLL)

    def payload(self, sid, compressed=False, metadata=False):
        # All visitors share scoring, serialization and gzip work. The one-second
        # window also advances start/freeze boundaries when upstream stops pushing.
        with self.lock:
            s = self.station(sid)
            key = source_key(board_source(s['board_url'])[0])
            signature = (id(self.config), id(self.raw.get(key)), self.ratings.revision, int(time.time()))
            cached = self.payload_cache.get(sid)
            if not cached or cached[0] != signature:
                data = self.board(sid)
                plain = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
                # A weak validator excludes clock/last-check metadata, while retaining
                # every visible score, privacy boundary, setting and error change.
                stable = {**data, 'health': {k:v for k,v in data['health'].items()
                          if k not in ('age', 'checking', 'last_success', 'last_attempt')}}
                stable.pop('server_time', None)
                etag = 'W/"' + hashlib.sha256(json.dumps(stable, ensure_ascii=False, sort_keys=True,
                                                       separators=(',', ':')).encode()).hexdigest() + '"'
                headers = {'X-XCPC-Server-Time': str(data['server_time']),
                           'X-XCPC-Last-Success': str(data['health'].get('last_success', 0))}
                cached = (signature, plain, gzip.compress(plain, compresslevel=5), etag, headers)
                self.payload_cache[sid] = cached
            if metadata:
                return cached[2 if compressed else 1], cached[3], cached[4]
            return cached[2 if compressed else 1]


class Handler(BaseHTTPRequestHandler):
    server_version = 'XCPCBoard/2'

    def log_message(self, fmt, *args):
        if len(args) > 1 and str(args[1]).startswith(('4', '5')):
            LOG.info('%s %s', self.address_string(), fmt % args)

    def send(self, status, data, mime='application/json; charset=utf-8', encoded_gzip=False, headers=None):
        body = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode() if not isinstance(data, bytes) else data
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'private, no-cache' if (headers or {}).get('ETag') else
                         'no-store' if self.path.startswith('/api/') else 'no-cache')
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('X-Frame-Options', 'SAMEORIGIN')
        scripts = "'self' 'unsafe-inline'" if urlsplit(self.path).path in ['/legacy', '/legacy/'] else "'self'"
        self.send_header('Content-Security-Policy', f"default-src 'self'; script-src {scripts}; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-src https://www.bilibili.com https://live.bilibili.com https://player.bilibili.com; connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
        if encoded_gzip or (len(body) > 2048 and 'gzip' in self.headers.get('Accept-Encoding', '')):
            if not encoded_gzip:
                body = gzip.compress(body, compresslevel=5)
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Vary', 'Accept-Encoding')
        if status != 304:
            self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_conditional(self, data, etag, encoded_gzip=False, headers=None):
        validators = self.headers.get('If-None-Match', '').split(',')
        unchanged = any(value.strip() == '*' or value.strip().removeprefix('W/') == etag.removeprefix('W/')
                        for value in validators)
        self.send(304 if unchanged else 200, b'' if unchanged else data,
                  encoded_gzip=encoded_gzip and not unchanged, headers={**(headers or {}), 'ETag': etag})

    def authorized(self):
        token = self.server.token
        supplied = self.headers.get('Authorization', '').removeprefix('Bearer ')
        if not token or not hmac.compare_digest(supplied.encode(), token.encode()):
            self.send(401, {'error': '管理密钥不正确'})
            return False
        return True

    def do_GET(self):
        path = urlsplit(self.path).path
        store = self.server.store
        if path == '/api/contests':
            data = json.dumps({'contests': store.stations(), 'poll_seconds': POLL},
                              ensure_ascii=False, separators=(',', ':')).encode()
            self.send_conditional(data, 'W/"' + hashlib.sha256(data).hexdigest() + '"')
        elif re.fullmatch(r'/api/contests/[a-z0-9-]+', path):
            try:
                compressed = 'gzip' in self.headers.get('Accept-Encoding', '')
                data, etag, headers = store.payload(path.split('/')[-1], compressed, metadata=True)
                self.send_conditional(data, etag, encoded_gzip=compressed, headers=headers)
            except StopIteration:
                self.send(404, {'error': '赛站不存在'})
        elif re.fullmatch(r'/api/contests/[a-z0-9-]+/submissions', path):
            query = parse_qs(urlsplit(self.path).query)
            try:
                self.send(200, store.submissions(path.split('/')[-2], query.get('source', [''])[0],
                          query.get('team', [''])[0], query.get('problem', [''])[0]))
            except StopIteration:
                self.send(404, {'error': '赛站不存在'})
            except LookupError as exc:
                self.send(404, {'error': str(exc)})
            except ValueError as exc:
                self.send(400, {'error': str(exc)})
        elif path in ['/api/players', '/api/admin/players', '/api/admin/player-candidates']:
            admin = path.startswith('/api/admin/')
            if admin and not self.authorized():
                return
            query = parse_qs(urlsplit(self.path).query)
            if path.endswith('player-candidates'):
                self.send(200, store.player_candidates(query))
            else:
                self.send(200, store.player_catalog(query, admin))
        elif re.fullmatch(r'/api/(?:admin/)?players/p[a-f0-9]{24}', path):
            admin = path.startswith('/api/admin/')
            if admin and not self.authorized():
                return
            player = store.player_detail(path.split('/')[-1], admin)
            self.send(200 if player else 404, player or {'error': '选手不存在'})
        elif path == '/api/admin/session':
            if self.authorized():
                self.send(200, {'ok': True})
        elif path == '/api/health':
            self.send(200, {'ok': True, 'contests': len(store.stations()), 'time': time.time(),
                            'upstream': store.fetcher.traffic_snapshot()})
        elif path in ['/players', '/players/']:
            self.send(200, (ROOT / 'players.html').read_bytes(), 'text/html; charset=utf-8')
        elif path == '/' or path == '/index.html':
            self.send(200, (ROOT / 'index.html').read_bytes(), 'text/html; charset=utf-8')
        elif path in ['/static/app.js', '/static/preferences.js', '/static/medal-predictions.js', '/static/style.css', '/static/players.js', '/static/players.css']:
            self.send(200, (ROOT / path.lstrip('/')).read_bytes(), 'application/javascript; charset=utf-8' if path.endswith('.js') else 'text/css; charset=utf-8')
        elif path in ['/legacy', '/legacy/']:
            self.send(200, (ROOT / 'legacy/index.html').read_bytes(), 'text/html; charset=utf-8')
        elif path == '/favicon.svg':
            self.send(200, b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><rect width="40" height="40" rx="12" fill="#27785f"/><path d="M10 27V18h5v9zm8 0V10h5v17zm8 0V14h5v13z" fill="white"/></svg>', 'image/svg+xml')
        elif path == '/api/hbcpc/rank':
            try:
                self.send(200, store.fetcher.get('https://cpc.csgrandeur.cn/upload/outrank_attach/88998553-ce66-46ec-a062-1beb357d774c/rank.json', 300))
            except Exception:
                self.send(502, {'error': '历史榜单上游暂不可用'})
        elif path in ['/api/dongbei/config', '/api/dongbei/team', '/api/dongbei/orgs', '/api/dongbei/run', '/api/nanchang/config', '/api/nanchang/team', '/api/nanchang/orgs', '/api/nanchang/run']:
            parts = path.split('/')
            prefix = 'provincial-contest/2026/northeastern' if parts[2] == 'dongbei' else 'ccpc/12th/nanchang-invitational'
            name = 'organizations' if parts[3] == 'orgs' else parts[3]
            try:
                self.send(200, store.fetcher.get(f'https://board.xcpcio.com/data/{prefix}/{name}.json', 300))
            except Exception:
                self.send(502, {'error': '历史榜单上游暂不可用'})
        else:
            self.send(404, {'error': 'Not found'})

    def do_POST(self):
        if urlsplit(self.path).path != '/api/codeforces/visit':
            self.send(404, {'error': 'Not found'})
            return
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            self.send(403, {'error': '不允许跨站触发同步'})
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 256 or json.loads(self.rfile.read(length)) != {}:
                raise ValueError('同步请求格式错误')
            store = self.server.store
            queued = store.ratings.request_sync(store.cf_handles(), reason='visit')
            self.send(202, dict(ok=True, queued=queued))
        except (ValueError, TypeError):
            self.send(400, {'error': '同步请求格式错误'})
        except OSError:
            LOG.exception('CF sync queue persistence failed')
            self.send(500, {'error': '同步队列保存失败'})

    def do_PUT(self):
        path = urlsplit(self.path).path
        if path != '/api/admin/players' and not re.fullmatch(r'/api/admin/contests/[a-z0-9-]+(?:/import)?', path):
            self.send(404, {'error': 'Not found'})
            return
        if not self.authorized():
            return
        # A bearer token plus same-origin check prevents cross-site config mutations.
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            self.send(403, {'error': '不允许跨站修改配置'})
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 2 * 1024 * 1024:
                raise ValueError('配置内容大小不正确')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('配置内容格式不正确')
            if path == '/api/admin/players':
                self.send(200, self.server.store.save_player(data))
            elif path.endswith('/import'):
                self.send(200, self.server.store.import_public(path.split('/')[-2], data))
            else:
                self.send(200, self.server.store.update(path.split('/')[-1], data))
        except StopIteration:
            self.send(404, {'error': '赛站不存在'})
        except Conflict as exc:
            self.send(409, {'error': str(exc)})
        except (ValueError, KeyError, TypeError) as exc:
            self.send(400, {'error': str(exc)[:240]})
        except (OSError, sqlite3.Error):
            LOG.exception('Config persistence failed')
            self.send(500, {'error': '配置写入失败，请检查服务器磁盘'})


class BoardHTTPServer(ThreadingHTTPServer):
    request_queue_size = 128


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    store = Store(os.getenv('DATA_DIR', str(ROOT / 'data')))
    token = os.getenv('ADMIN_TOKEN', '')
    if len(token) < 20:
        raise SystemExit('Set ADMIN_TOKEN to a secret of at least 20 characters')
    server = BoardHTTPServer((os.getenv('BIND', '127.0.0.1'), int(os.getenv('PORT', '8766'))), Handler)
    server.store, server.token = store, token
    threading.Thread(target=store.worker, daemon=True).start()
    threading.Thread(target=store.ratings.worker, args=(store.cf_handles, store.cf_contests), daemon=True).start()
    threading.Thread(target=store.player_summary_worker, daemon=True).start()
    LOG.info('Listening on %s:%s; cache %s', *server.server_address, store.directory)
    server.serve_forever()


if __name__ == '__main__':
    main()
