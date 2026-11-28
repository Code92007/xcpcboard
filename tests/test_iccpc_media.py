import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import gzip
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import server

URL = 'https://rank.iccpc.cn/r/8a3a28e3-f6b3-4a58-b4ac-fa8039fb2c72'
PATH = server.board_source(URL)[0]
START = datetime.fromisoformat('2026-10-18 09:00:00').replace(tzinfo=server.ZoneInfo('Asia/Shanghai')).timestamp()


def fixture(n=2):
    return dict(contest=dict(title='长春', start_time='2026-10-18 09:00:00', end_time='2026-10-18 14:00:00', frozen_minute=60),
                team=[dict(team_id=str(i), name='队伍'+str(i), school='学校', tkind=0) for i in range(n)],
                problem=[], solution=[], ccpc_meta=dict(view='public', threshold=50, n_teams=n, n_problems=13, frozen_show_all=False),
                time_context=dict(wall_clock_timezone='Asia/Shanghai'))


def run(rid, team, pid, sec, result):
    return dict(solution_id=rid, team_id=str(team), problem_id=pid, result=result,
                in_date=(datetime(2026,10,18,9)+timedelta(seconds=sec)).isoformat(' '))


def board(data, sec=20000, **options):
    return server.build_board(server.iccpc_raw(data, PATH), dict(board_url=URL, **options), START+sec)


class IccpcTests(unittest.TestCase):
    def test_member_delimiters_are_consistent_for_board_and_binding_verification(self):
        for text in ['甲、乙、丙', '甲, 乙,丙', ' 甲，乙，丙， ']:
            with self.subTest(text=text):
                data = fixture(1)
                data['team'][0]['tmember'] = text
                raw = server.iccpc_raw(data, PATH)
                self.assertEqual(server.raw_member_map(raw), {'0':['甲','乙','丙']})
                self.assertEqual(board(data)['teams'][0]['members'], ['甲','乙','丙'])

    def test_unpublished_page_provides_schedule_then_poll_loads_real_board(self):
        uid = PATH.split(':')[1]
        data_url = 'https://rank.iccpc.cn/upload/outrank_attach/' + uid + '/rank.json'
        boot = dict(UUID=uid, HasRank=False, Outrank=dict(uuid=uid, title='长春', is_warmup=False,
                    start_time='2026-10-18T01:00:00Z', end_time='2026-10-18T06:00:00Z'))
        page = BytesIO(('<script>window.OR_BOOT=' + json.dumps(boot) + ';window.OR_ME=null;</script>').encode())
        payload = BytesIO(json.dumps(fixture()).encode())
        payload.headers = {}
        with tempfile.TemporaryDirectory() as temp:
            store = server.Store(temp)
            saved = store.config_path.read_bytes()
            replies = [HTTPError(data_url, 404, 'Not Found', {}, None), page, payload]
            with patch.object(store.fetcher.opener, 'open', side_effect=replies) as request:
                store.refresh(store.station('changchun'))
                pending = store.board('changchun')
                self.assertIsNone(pending['board'])
                self.assertTrue(pending['health']['awaiting_publication'])
                self.assertEqual(pending['health']['error'], '')
                self.assertEqual((pending['station']['start_time'], pending['station']['end_time']), (START, START+18000))
                self.assertNotIn(server.source_key(PATH), store.raw)
                self.assertFalse(list(Path(temp).glob('*.json.gz')))
                store.refresh(store.station('changchun'))
            published = store.board('changchun')
            self.assertEqual(len(published['board']['teams']), 2)
            self.assertFalse(published['health'].get('awaiting_publication', False))
            self.assertEqual(published['health']['error'], '')
            self.assertEqual(store.config_path.read_bytes(), saved)
            self.assertEqual([c.args[0].full_url for c in request.call_args_list],
                             [data_url, URL, data_url])

    def test_404_without_confirmed_unpublished_page_remains_an_error(self):
        for page_state in [ValueError('invalid page'), dict(has_rank=True)]:
            with self.subTest(page_state=page_state), tempfile.TemporaryDirectory() as temp:
                store = server.Store(temp)
                key = server.source_key(PATH)
                store.health[key] = dict(awaiting_publication=True, error='')
                with patch.object(store.fetcher, 'get', side_effect=HTTPError(URL, 404, 'Not Found', {}, None)), \
                     patch.object(store.fetcher, 'iccpc_listing', side_effect=page_state if isinstance(page_state, Exception) else None,
                                  return_value=page_state):
                    store.refresh(store.station('changchun'))
                result = store.board('changchun')
                self.assertFalse(result['health']['awaiting_publication'])
                self.assertIn('404', result['health']['error'])

    def test_seat_uses_full_team_number_when_room_is_only_a_zone(self):
        d = fixture(3)
        d['team'][0].update(team_id='#cpc1002_A01', room='A')
        d['team'][1].update(team_id='B02', room='B02')
        d['team'][2].update(room='一号场馆')
        rows = {t['id']:t for t in board(d)['teams']}
        self.assertEqual(rows['A01']['location'], 'A01')
        self.assertEqual(rows['B02']['location'], 'B02')
        self.assertEqual(rows['2']['location'], '一号场馆')

    def test_medals_use_configured_denominator_ratios_and_official_ranks(self):
        d = fixture(21)
        d['team'][1]['tkind'] = 1
        d['team'][20]['tkind'] = 2
        d['contest'].update(award_ratio=30020010, flg_award_base=1)
        d['solution'] = [run(i, i, 'hidden', 60*(i+1), 4) for i in range(10)]
        d['solution'] += [run(30, 10, 'hidden', 1, 11), run(31, 11, 'hidden', 2, 6), run(32, 20, 'hidden', 3, 4)]
        b = board(d, 1000)
        self.assertEqual(b['medal_cutoffs'], dict(gold=2, silver=4, bronze=8))
        teams = {t['id']:t for t in b['teams']}
        self.assertEqual([teams[str(i)]['medal'] for i in [0,1,2,4,8,20]], ['gold','gold','silver','bronze','',''])
        self.assertEqual(teams['0']['ranks']['all'], 2)
        for mode, limits in [(0, (1,3,6)), (2, (2,6,12))]:
            d['contest']['flg_award_base'] = mode
            self.assertEqual(tuple(board(d,1000)['medal_cutoffs'].values()), limits)
        d['contest'].update(flg_award_base=1, flg_award_qty_mode=1, award_ratio=6004003)
        self.assertEqual(board(d,1000)['medal_cutoffs'], dict(gold=3, silver=7, bronze=12))

    def test_public_prestart_empty_problem_list_is_valid_and_timezone_explicit(self):
        b=board(fixture(), -1)
        self.assertEqual((b['start'], b['state'], b['problem_total'], b['problems']), (START, 'pending', 13, []))
        self.assertEqual(len(b['teams']), 2)
        self.assertEqual(server.board_source(URL)[1], URL)
        self.assertEqual(server.board_source('https://rank.iccpc.cn/upload/outrank_attach/'+URL.rsplit('/',1)[1]+'/rank.json')[0], PATH)
        for bad in [URL.replace('rank.iccpc.cn', 'rank.iccpc.cn.evil.org'), URL+'/../abc', URL.replace('https','http'), URL+'#oops']:
            with self.assertRaises(ValueError):server.board_source(bad)

    def test_hidden_team_local_ids_never_become_public_columns_or_queue_letters(self):
        d=fixture()
        d['solution']=[run(1,0,'hmac-one-team',60,6),run(2,0,'hmac-one-team',122,4),run(3,1,'hmac-other-team',90,4)]
        b=board(d,500)
        self.assertEqual(b['problems'], [])
        self.assertEqual([t['solved'] for t in b['teams']], [1,1])
        self.assertEqual(b['teams'][1]['penalty'],22)
        self.assertEqual(b['teams'][1]['hidden_problems'][0]['wrong'],1)
        self.assertEqual({e['problem'] for e in b['events']},{'?'})
        self.assertNotIn('hmac-',json.dumps(b))
        # The wall clock passing freeze/end cannot expose a team-local identity.
        self.assertEqual(board(d,20000)['problems'],[])
        self.assertTrue(board(d,20000)['problem_reveal']['hidden'])

    def test_threshold_49_to_50_counts_teams_not_submissions_or_current_view(self):
        d=fixture(50)
        d['problem']=[dict(problem_id='internal-secret-id',num=2,color='#eee')]
        d['solution']=[run(i,i,'internal-secret-id',60+i,4) for i in range(49)]
        d['solution'].append(run(100,0,'internal-secret-id',120,4))
        self.assertEqual(board(d,500)['problems'],[])
        d['solution'].append(run(101,49,'internal-secret-id',130,4))
        b=board(d,500)
        self.assertEqual([(p['label'],p['accepted']) for p in b['problems']],[('C',50)])
        self.assertEqual({e['problem'] for e in b['events']},{'C'})
        self.assertNotIn('internal-secret-id',json.dumps(b))
        self.assertTrue(all(not t['hidden_problems'] for t in b['teams']))

    def test_provider_show_all_and_freeze_results_are_independent(self):
        d=fixture()
        d['problem']=[dict(problem_id=1001,num=0),dict(problem_id=1002,num=1)]
        d['ccpc_meta']['frozen_show_all']=True
        d['solution']=[run(1,0,1001,14399,4),run(2,0,1002,14400,4),run(3,1,1002,14401,-4)]
        for now in [15000,20000]:
            b=board(d,now)
            self.assertEqual([p['label'] for p in b['problems']],['A','B'])
            self.assertEqual([e['status'] for e in b['events']],['AC','FROZEN','FROZEN'])
            self.assertEqual(b['teams'][0]['solved'],1)
        b=board(d,reveal=True)
        self.assertEqual([e['status'] for e in b['events']],['AC','AC','FROZEN'])

    def test_seconds_accumulate_then_floor_ce_ignored_pe_penalized(self):
        d=fixture()
        d['team'][1]['tkind']=2
        d['ccpc_meta']['view']='referee'
        d['problem']=[dict(problem_id=1,num=0),dict(problem_id=2,num=1)]
        d['solution']=[run(1,0,1,1,11),run(2,0,1,2,5),run(3,0,1,119,4),run(4,0,2,179,4),run(5,1,1,59,4)]
        b=board(d,500)
        t=next(t for t in b['teams'] if t['id']=='0')
        self.assertEqual((t['penalty'],t['solved'],t['problems'][0]['wrong']),(24,2,1))
        self.assertEqual(t['ranks']['official'],1)
        self.assertNotIn('official',next(t for t in b['teams'] if t['id']=='1')['ranks'])

    def test_snapshot_fallback_and_shared_payload_compression(self):
        with tempfile.TemporaryDirectory() as temp:
            store=server.Store(temp)
            store.update('changchun',dict(board_url=URL))
            d=fixture()
            with patch.object(store.fetcher,'get',return_value=d):store.refresh(store.station('changchun'))
            with patch.object(server.time,'time',return_value=START-5),patch.object(server,'build_board',wraps=server.build_board) as build:
                with ThreadPoolExecutor(max_workers=20) as pool:
                    results=list(pool.map(lambda _:store.payload('changchun',True),range(40)))
                self.assertEqual(build.call_count,1)
                self.assertTrue(all(r is results[0] for r in results))
                self.assertEqual(json.loads(gzip.decompress(results[0]))['board']['problem_total'],13)
                store.update('changchun',dict(title='新标题'))
                self.assertEqual(json.loads(store.payload('changchun'))['station']['title'],'新标题')
            key=server.source_key(PATH)
            old=copy.deepcopy(store.raw[key])
            d['solution']=[run(1,0,'hidden',60,4)]
            with patch.object(store.fetcher,'get',return_value=d):store.refresh(store.station('changchun'))
            # Invalid response never replaces the last good snapshot; restart recovers disk data.
            with patch.object(store.fetcher,'get',return_value={}):store.refresh(store.station('changchun'))
            recovered=server.Store(temp)
            self.assertEqual(len(recovered.raw[key]['runs']),1)
            self.assertEqual(old['problems'],[])


class MediaTests(unittest.TestCase):
    def test_live_video_ids_pages_and_only_official_embeds(self):
        for value,kind in [('12345','live'),('https://live.bilibili.com/12345?from=search','live'),('BV1B7411m7LV','video'),('av170001','video'),('https://www.bilibili.com/video/BV1B7411m7LV?p=2','video')]:
            item=server.media_item(dict(url=value,title='节目'))
            self.assertEqual(item['type'],kind)
            self.assertEqual(item['title'],'节目')
            self.assertIn('autoplay=0',item['embed_url'])
        self.assertIn('p=2',item['embed_url'])
        for bad in ['javascript:alert(1)','https://player.bilibili.com.evil.org/player.html?bvid=BV1B7411m7LV','https://www.bilibili.com/blackboard/foo','https://b23.tv/test','https://www.bilibili.com/video/BV1B7411m7LV?p=0']:
            with self.assertRaises(ValueError):server.media_item(dict(url=bad))

    def test_legacy_migration_playlist_order_restart_clear_and_invalid_atomicity(self):
        with tempfile.TemporaryDirectory() as temp:
            store=server.Store(temp)
            s=store.update('xian',dict(room='12345'))
            self.assertEqual(s['media'][0]['type'],'live')
            s=store.update('xian',dict(media=[dict(url='BV1B7411m7LV',title='回放'),dict(url='12345',title='直播')]))
            self.assertEqual([x['title'] for x in s['media']],['回放','直播'])
            restored=server.Store(temp)
            self.assertEqual(restored.public_station(restored.station('xian'))['media'],s['media'])
            before=copy.deepcopy(store.config)
            for media in [[dict(url='12345'),dict(url='https://live.bilibili.com/12345')],[dict(url='https://evil.org/a')],[dict(url='12345')]*21]:
                with self.assertRaises(ValueError):store.update('xian',dict(title='不应写入',media=media))
            self.assertEqual(store.config,before)
            # A legacy client changing the live room must retain ordinary videos.
            s=store.update('xian',dict(room='98765'))
            self.assertEqual([x['type'] for x in s['media']],['video','live'])
            s=store.update('xian',dict(media=[]))
            self.assertEqual((s['room'],s['media']),('',[]))
