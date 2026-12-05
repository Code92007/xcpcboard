import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import server


START = 1800000000
URL = 'https://board.xcpcio.com/icpc/51st/xian?group=official'


def fixture():
    return dict(config=dict(contest_name='测试', start_time=START * 1000, end_time=(START + 18000) * 1000,
                            frozen_time=3600, penalty=1200, problems=[dict(id='0', label='A'), dict(id='1', label='B')],
                            options=dict(submission_timestamp_unit='millisecond')),
                teams=[dict(id='t1', name='一队', group=['official']), dict(id='t2', name='二队', group=['official']),
                       dict(id='star', name='打星', group=['unofficial'])], runs=[], organizations=[])


def run(rid, tid, pid, second, status):
    return dict(id=rid, team_id=tid, problem_id=pid, timestamp=second * 1000, status=status)


class ScoringTests(unittest.TestCase):
    def test_legacy_submission_ids_do_not_collapse_each_teams_history(self):
        raw = fixture()
        raw['runs'] = [run('1', 't1', '0', 60, 'WA'), run('2', 't1', '0', 120, 'AC'),
                       run('3', 't1', '1', 180, 'AC')]
        for submission in raw['runs']:
            submission['submission_id'] = submission.pop('id')
        b = server.build_board(raw, dict(board_url=URL), START + 200)
        team = next(t for t in b['teams'] if t['id'] == 't1')
        self.assertEqual((team['solved'], team['penalty'], b['total_runs']), (2, 25, 3))
        for submission in raw['runs']:
            del submission['submission_id']
        b = server.build_board(raw, dict(board_url=URL), START + 200)
        team = next(t for t in b['teams'] if t['id'] == 't1')
        self.assertEqual((team['solved'], team['penalty'], b['total_runs']), (2, 25, 3))

    def test_prestart_teams_are_visible_before_problems_and_transition_to_live_scores(self):
        raw = fixture()
        del raw['config']['problems']
        pending = server.build_board(raw, dict(board_url=URL), START - 60)
        self.assertEqual((pending['state'], pending['problems'], pending['events'], pending['total_runs']),
                         ('pending', [], [], 0))
        self.assertEqual(len(pending['teams']), 3)
        self.assertTrue(all(not team['problems'] and not team['medal'] for team in pending['teams']))
        raw['config']['problems'] = [dict(id='0', label='A')]
        raw['runs'] = [run('1', 't1', '0', 60, 'AC')]
        live = server.build_board(raw, dict(board_url=URL), START + 120)
        self.assertEqual((live['state'], live['problems'][0]['label'], live['total_runs']), ('running', 'A', 1))
        self.assertEqual(next(t for t in live['teams'] if t['id'] == 't1')['solved'], 1)
        del raw['config']['problems']
        with self.assertRaisesRegex(ValueError, '未找到题目信息'):
            server.build_board(raw, dict(board_url=URL), START + 120)

    def test_official_medals_follow_upstream_counts_and_keep_ties(self):
        raw = fixture()
        raw['teams'] += [dict(id='t3', name='三队', group=['official']), dict(id='t4', name='四队', group=['official'])]
        raw['config']['medal'] = dict(official=dict(gold=1, silver=1, bronze=1))
        raw['runs'] = [run('1', 'star', '0', 1, 'AC')] + [run(str(i+1), 't'+str(i), '0', 60*i, 'AC') for i in range(1, 5)]
        b = server.build_board(raw, dict(board_url=URL), START+500)
        self.assertEqual(b['medal_cutoffs'], dict(gold=1, silver=2, bronze=3))
        teams = {t['id']: t for t in b['teams']}
        self.assertEqual([teams[t]['medal'] for t in ['t1', 't2', 't3', 't4', 'star']], ['gold', 'silver', 'bronze', '', ''])
        self.assertEqual(teams['t1']['ranks']['all'], 2)
        raw['runs'][3]['timestamp'] = raw['runs'][2]['timestamp']
        teams = {t['id']: t for t in server.build_board(raw, dict(board_url=URL), START+500)['teams']}
        self.assertEqual((teams['t2']['medal'], teams['t3']['medal']), ('silver', 'silver'))
        raw['config']['medal'] = {}
        self.assertTrue(all(not t['medal'] for t in server.build_board(raw, dict(board_url=URL), START+500)['teams']))

    def test_ccpc_medal_preset_counts_only_effective_official_teams(self):
        raw = fixture()
        raw['config']['medal'] = 'ccpc'
        raw['runs'] = [run('1', 'star', '0', 1, 'AC'), run('2', 't1', '0', 60, 'AC')]
        b = server.build_board(raw, dict(board_url=URL), START+500)
        self.assertEqual(b['medal_cutoffs'], dict(gold=1, silver=1, bronze=1))
        self.assertFalse(next(t for t in b['teams'] if t['id']=='star')['medal'])

    def test_modern_and_legacy_schema_units_and_ignored_verdicts(self):
        raw = fixture()
        raw['runs'] = [run('1', 't1', '0', 1, 'COMPILATION_ERROR'), run('2', 't1', '0', 2, 'PRESENTATION_ERROR'),
                       run('3', 't1', '0', 3, 'WRONG_ANSWER'), run('4', 't1', '0', 119.999, 'ACCEPTED'),
                       run('5', 't1', '0', 130, 'ACCEPTED'), run('6', 't1', '1', 140, 'JUDGING')]
        station = dict(board_url=URL)
        b = server.build_board(raw, station, START + 200)
        t = next(t for t in b['teams'] if t['id'] == 't1')
        self.assertEqual((t['solved'], t['penalty'], t['problems'][0]['wrong']), (1, 21, 1))
        self.assertEqual(t['problems'][1]['state'], 'pending')
        legacy = copy.deepcopy(raw)
        legacy['config']['problem_id'] = ['A', 'B']
        del legacy['config']['problems']
        legacy['config']['options']['submission_timestamp_unit'] = 'second'
        for r in legacy['runs']:
            r['timestamp'] /= 1000
        self.assertEqual(server.build_board(legacy, station, START + 200)['teams'], b['teams'])

    def test_freeze_boundary_does_not_leak_in_any_payload_and_survives_end(self):
        raw = fixture()
        raw['runs'] = [run('1', 't1', '0', 14399.999, 'ACCEPTED'), run('2', 't1', '1', 14400, 'ACCEPTED'),
                       run('3', 't2', '0', 14500, 'WRONG_ANSWER')]
        for now in [START + 15000, START + 19000]:
            b = server.build_board(raw, dict(board_url=URL), now)
            self.assertTrue(b['frozen'])
            t = next(t for t in b['teams'] if t['id'] == 't1')
            self.assertEqual(t['solved'], 1)
            self.assertEqual(t['problems'][1]['state'], 'frozen')
            self.assertEqual([e['status'] for e in b['events']], ['AC', 'FROZEN', 'FROZEN'])
        self.assertEqual(next(t for t in server.build_board(raw, dict(board_url=URL, reveal=True), START+19000)['teams'] if t['id']=='t1')['solved'], 2)

    def test_ties_original_group_ranks_and_last_solve(self):
        raw = fixture()
        raw['runs'] = [run('1', 'star', '0', 5, 'AC'), run('2', 't1', '0', 65, 'AC'), run('3', 't2', '0', 100, 'AC')]
        b = server.build_board(raw, dict(board_url=URL), START+200)
        teams = {t['id']: t for t in b['teams']}
        self.assertEqual(teams['star']['ranks']['all'], 1)
        self.assertNotIn('official', teams['star']['ranks'])
        self.assertEqual(teams['t1']['ranks']['official'], 1)
        self.assertEqual(teams['t2']['ranks']['official'], 1)

    def test_seconds_penalty_and_out_of_contest_runs(self):
        raw=fixture()
        raw['config']['options']['calculation_of_penalty']='in_seconds'
        raw['runs']=[run('1','t1','0',90,'AC'),run('2','t1','1',18000,'AC'),run('3','t1','1',-1,'AC')]
        b=server.build_board(raw,dict(board_url=URL,reveal=True),START+19000)
        self.assertEqual(b['teams'][0]['penalty'],1.5)
        self.assertEqual(len(b['events']),1)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=server.Store(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_chengdu_is_added_to_existing_stations_once(self):
        self.assertEqual(server.board_source(self.store.station('chengdu')['board_url'])[0],
                         'icpc/51st/chengdu')
        self.assertEqual(self.store.station('girls')['board_url'],
                         'https://rank.iccpc.cn/r/e5697b3a-8326-4818-84ca-e2ce1688af23')
        previous = copy.deepcopy(self.store.config)
        previous['contests'] = [s for s in previous['contests'] if s['id'] in ('xian', 'changchun')]
        previous['contests'][0]['title'] = '自定义西安'
        previous['contests'][0]['profiles'] = {'saved': {'notes': {'t1': '群友'}}}
        server.atomic_json(self.store.config_path, previous)
        upgraded = server.Store(self.temp.name)
        self.assertEqual([s['id'] for s in upgraded.config['contests']],
                         ['xian', 'changchun', 'chengdu', 'wuhan', 'girls', 'nanjing', 'leshan', 'shenyang', 'jingzhou', 'xiamen', 'vocational', 'shanghai'])
        self.assertEqual(upgraded.config['contests'][:2], previous['contests'])
        self.assertEqual(server.Store(self.temp.name).config, upgraded.config)

    def test_wuhan_upgrade_preserves_existing_settings_and_formal_link(self):
        self.assertEqual(server.board_source(self.store.station('wuhan')['board_url'])[0],
                         'icpc/51st/wuhan')
        previous = copy.deepcopy(self.store.config)
        previous['contests'] = [s for s in previous['contests'] if s['id'] != 'wuhan']
        previous['contests'][0]['profiles'] = {'saved': {'notes': {'t1': '群友'}}}
        server.atomic_json(self.store.config_path, previous)
        upgraded = server.Store(self.temp.name)
        self.assertEqual(upgraded.config['contests'][:-1], previous['contests'])
        self.assertTrue(upgraded.station('wuhan')['pinned'])
        upgraded.update('wuhan', dict(board_url='https://board.xcpcio.com/icpc/51st/wuhan'))
        restarted = server.Store(self.temp.name)
        self.assertEqual(restarted.config, upgraded.config)
        self.assertEqual(server.board_source(restarted.station('wuhan')['board_url'])[0], 'icpc/51st/wuhan')

    def test_reveal_is_reset_on_source_switch_and_rejects_stale_board_action(self):
        for sid, url in [('wuhan', 'https://board.xcpcio.com/icpc/51st/wuhan'),
                         ('girls', 'https://rank.iccpc.cn/r/11111111-1111-4111-8111-111111111111')]:
            with self.subTest(station=sid):
                if sid == 'wuhan':
                    self.store.update(sid, dict(board_url=url + '-warmup'))
                old = self.store.public_station(self.store.station(sid))
                self.store.update(sid, dict(source=old['source'], reveal=True))
                self.store.update(sid, dict(title=old['title']))
                self.assertTrue(self.store.station(sid)['reveal'])
                # The settings form may still contain the warmup's checked box.
                self.store.update(sid, dict(board_url=url, reveal=True))
                self.assertFalse(self.store.station(sid)['reveal'])
                previous = copy.deepcopy(self.store.config)
                with self.assertRaisesRegex(ValueError, '榜单已切换'):
                    self.store.update(sid, dict(source=old['source'], reveal=True))
                self.assertEqual(self.store.config, previous)
                new = self.store.public_station(self.store.station(sid))
                self.store.update(sid, dict(source=new['source'], reveal=True))
                self.assertTrue(self.store.station(sid)['reveal'])

    def test_stations_sort_by_time_without_legacy_pin_or_girls_position(self):
        times = {'xian': 1792224000000, 'chengdu': 1792890600000, 'wuhan': 1793498400000,
                 'nanjing': 1794101400000}
        for sid, start in times.items():
            path = server.board_source(self.store.station(sid)['board_url'])[0]
            self.store.raw[server.source_key(path)] = dict(config=dict(start_time=start))
        path = server.board_source(self.store.station('changchun')['board_url'])[0]
        self.store.raw[server.source_key(path)] = dict(provider='iccpc', config=dict(start_time='2026-10-18 09:00:00'),
                                                     time_context=dict(wall_clock_timezone='Asia/Shanghai'))
        path = server.board_source(self.store.station('girls')['board_url'])[0]
        self.store.raw[server.source_key(path)] = dict(provider='iccpc', config=dict(start_time='2026-10-31 15:00:00'),
                                                     time_context=dict(wall_clock_timezone='Asia/Shanghai'))
        path = server.board_source(self.store.station('leshan')['board_url'])[0]
        self.store.raw[server.source_key(path)] = dict(provider='iccpc', config=dict(start_time='2026-11-07 15:00:00'),
                                                     time_context=dict(wall_clock_timezone='Asia/Shanghai'))
        expected = ['nanjing', 'leshan', 'wuhan', 'girls', 'chengdu', 'changchun', 'xian', 'shenyang', 'jingzhou', 'xiamen', 'vocational', 'shanghai']
        self.assertEqual([s['id'] for s in self.store.stations()], expected)
        self.store.update('xian', dict(pinned=True))
        self.assertEqual([s['id'] for s in self.store.stations()], expected)
        self.store.update('wuhan', dict(pinned=False))
        self.assertEqual([s['id'] for s in self.store.stations()], expected)
        before = copy.deepcopy(self.store.config)
        with self.assertRaises(ValueError):
            self.store.update('wuhan', dict(pinned='false'))
        self.assertEqual(self.store.config, before)

    def test_unpublished_stations_keep_stable_order_after_restart(self):
        expected = ['xian', 'changchun', 'chengdu', 'wuhan', 'girls', 'nanjing', 'leshan', 'shenyang', 'jingzhou', 'xiamen', 'vocational', 'shanghai']
        self.assertEqual([s['id'] for s in self.store.stations()], expected)
        self.assertIsNone(self.store.board('girls')['board'])
        self.assertEqual([s['id'] for s in server.Store(self.temp.name).stations()], expected)

    def test_finished_stations_archive_at_end_with_manual_override(self):
        station = self.store.station('nanjing')
        path = server.board_source(station['board_url'])[0]
        self.store.raw[server.source_key(path)] = fixture()
        for now, expected in [(START + 17999, False), (START + 18000, True)]:
            with patch('server.time.time', return_value=now):
                public = self.store.public_station(station)
                self.assertEqual(public['archived'], expected)
                self.assertEqual(public['end_time'], START + 18000)
        with patch('server.time.time', return_value=START + 20000):
            self.assertFalse(self.store.update('nanjing', dict(archive_mode='current'))['archived'])
            self.assertTrue(self.store.update('nanjing', dict(archive_mode='auto'))['archived'])
        with patch('server.time.time', return_value=START - 60):
            self.assertTrue(self.store.update('nanjing', dict(archive_mode='past'))['archived'])
        before = copy.deepcopy(self.store.config)
        with self.assertRaises(ValueError):
            self.store.update('nanjing', dict(archive_mode='invalid'))
        self.assertEqual(self.store.config, before)

    def test_provincial_category_roster_and_preferences_survive_restart(self):
        existing = copy.deepcopy(self.store.config['contests'])
        url = 'https://board.xcpcio.com/provincial-contest/2026/liaoning-warmup?group=all'
        created = self.store.update('liaoning', dict(title='辽宁省赛', board_url=url))
        self.assertEqual((created['contest_type'], created['upstream_group']), ('provincial', 'all'))
        path = server.board_source(url)[0]
        raw = dict(fixture(), path=path, fetched_at=START)
        raw['teams'][1]['group'] = ['guest']
        raw['config']['group'] = dict(official='省内队伍', guest='省外队伍', unofficial='打星队伍')
        del raw['config']['problems']
        key = server.source_key(path)
        server.atomic_json(Path(self.temp.name)/(key+'.json.gz'), raw, True)
        self.store.load(path)
        self.store.update('liaoning', dict(source=key, notes={'t1':'省赛群友'},
            public_groups=[dict(id='friends', name='群友', teams=['t1','t2'])],
            cf_bindings={'t1':[dict(member='甲', handle='tourist')]}))
        profiles = self.store.station('liaoning')['profiles']
        self.store.update('liaoning', dict(contest_type='regional'))
        restored = server.Store(self.temp.name)
        payload = restored.board('liaoning')
        self.assertEqual(payload['station']['contest_type'], 'regional')
        self.assertEqual(len(payload['board']['teams']), 3)
        self.assertEqual({g for t in payload['board']['teams'] for g in t['groups']}, {'official','guest','unofficial'})
        self.assertEqual(restored.station('liaoning')['profiles'], profiles)
        restored.update('liaoning', dict(contest_type='auto'))
        self.assertEqual(restored.public_station(restored.station('liaoning'))['contest_type'], 'provincial')
        self.assertEqual(restored.config['contests'][:-1], existing)
        before = copy.deepcopy(restored.config)
        with self.assertRaisesRegex(ValueError, '自动分类'):
            restored.update('liaoning', dict(contest_type='other', title='不得保存'))
        self.assertEqual(restored.config, before)

    def test_existing_regional_links_classify_without_modifying_saved_config(self):
        before = copy.deepcopy(self.store.config)
        self.assertTrue(all(s['contest_type']=='regional' and s['contest_type_mode']=='auto'
                            for s in self.store.stations()))
        self.assertEqual(self.store.config, before)

    def test_iccpc_archive_uses_shanghai_time_and_retains_pending_leshan(self):
        self.assertEqual(self.store.station('leshan')['board_url'],
                         'https://rank.iccpc.cn/r/6503f86d-8281-4d33-9da0-b41e6fff4726')
        self.assertEqual(self.store.station('leshan')['archive_mode'], 'auto')
        self.store.update('leshan', dict(board_url=server.LESHAN_STATION['warmup_board_url'],
                                         archive_mode='current'))
        for sid in ['girls', 'leshan']:
            station = self.store.station(sid)
            path = server.board_source(station['board_url'])[0]
            self.store.raw[server.source_key(path)] = dict(provider='iccpc', config=dict(
                start_time='2026-11-07 15:00:00', end_time='2026-11-07 17:00:00'),
                time_context=dict(wall_clock_timezone='Asia/Shanghai'))
        end = server.datetime(2026, 11, 7, 17, tzinfo=server.ZoneInfo('Asia/Shanghai')).timestamp()
        with patch('server.time.time', return_value=end):
            self.assertTrue(self.store.public_station(self.store.station('girls'))['archived'])
            self.assertFalse(self.store.public_station(self.store.station('leshan'))['archived'])
        config = copy.deepcopy(self.store.config)
        leshan = next(s for s in config['contests'] if s['id'] == 'leshan')
        del leshan['archive_mode']
        server.atomic_json(self.store.config_path, config)
        restored = server.Store(self.temp.name)
        self.assertEqual(restored.station('leshan')['archive_mode'], 'current')
        restored.update('leshan', dict(archive_mode='auto'))
        self.assertEqual(server.Store(self.temp.name).station('leshan')['archive_mode'], 'auto')

    def test_team_membership_patch_preserves_other_teams_groups_notes_and_bindings(self):
        path = server.board_source(self.store.station('xian')['board_url'])[0]
        key = server.source_key(path)
        raw = dict(fixture(), path=path, fetched_at=1)
        server.atomic_json(Path(self.temp.name)/(key+'.json.gz'), raw, True)
        self.store.load(path)
        groups = [dict(id='friends', name='群友', teams=['t1','t2']),
                  dict(id='cyber', name='赛博大战', teams=['t2']),
                  dict(id='another', name='另一组', teams=['star','t1'])]
        self.store.update('xian', dict(source=key, notes={'t1':'保留备注'}, public_groups=groups,
            default_group='friends', cf_bindings={'t1':[dict(member='甲', handle='first')]}))
        # An unrelated group created after the dialog opened must stay intact.
        groups.append(dict(id='new', name='新分组', teams=['t1','star']))
        self.store.update('xian', dict(source=key, public_groups=groups))
        change = dict(team='t1', add=['cyber','another'], remove=['friends'])
        self.store.update('xian', dict(source=key, team_groups=change))
        public = self.store.update('xian', dict(source=key, team_groups=change))
        expected = copy.deepcopy(groups)
        expected[0]['teams'] = ['t2']
        expected[1]['teams'] = ['t2','t1']
        self.assertEqual(public['public_groups'], expected)
        self.assertEqual(public['notes'], {'t1':'保留备注'})
        self.assertEqual(public['cf_bindings'], {'t1':[dict(member='甲', handle='first')]})
        self.assertEqual(public['default_group'], 'friends')
        restored = server.Store(self.temp.name)
        self.assertEqual(restored.public_station(restored.station('xian'))['public_groups'], expected)
        before = restored.config_path.read_bytes()
        invalid = [dict(team='missing', add=['cyber']), dict(team='t1', add=['deleted']),
                   dict(team='t1', add=['cyber'], remove=['cyber']), dict(team='t1', add='cyber'),
                   dict(team='t1', add=[{}]), [], dict(team=1)]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                restored.update('xian', dict(source=key, team_groups=value))
            self.assertEqual(restored.config_path.read_bytes(), before)

    def test_public_notes_groups_and_source_isolation_across_restart(self):
        s=self.store.public_station(self.store.station('xian'))
        self.store.update('xian',dict(source=s['source'],notes={'Team001':'群友'},public_groups=[dict(id='friends',name='群友',teams=['Team001'])],default_group='friends'))
        self.store.update('xian',dict(board_url=URL))
        self.assertEqual(self.store.public_station(self.store.station('xian'))['notes'],{})
        self.store.update('xian',dict(board_url=s['board_url']))
        restored = server.Store(self.temp.name)
        self.assertEqual(restored.public_station(restored.station('xian'))['notes'],{'Team001':'群友'})
        with self.assertRaises(ValueError):
            self.store.update('xian',dict(source='stale',notes={}))

    def test_known_good_snapshot_survives_outage_empty_upstream_and_restart(self):
        s=self.store.station('xian')
        raw=fixture()
        raw['config']['start_time']=1000
        raw['config']['end_time']=20000000
        raw['runs']=[run('1','t1','0',1,'AC')]
        def fetch(url, ttl=0):
            return raw[{'config.json':'config','team.json':'teams','run.json':'runs'}[url.rsplit('/',1)[-1]]]
        with patch.object(self.store.fetcher,'get',side_effect=fetch):
            self.store.refresh(s)
        key=server.source_key(server.board_source(s['board_url'])[0])
        original=copy.deepcopy(self.store.raw[key])
        with patch.object(self.store.fetcher,'get',side_effect=OSError('outage')):
            self.store.refresh(s)
        self.assertEqual(self.store.raw[key],original)
        self.assertTrue(self.store.board('xian')['health']['stale'])
        raw['runs']=[]
        with patch.object(self.store.fetcher,'get',side_effect=fetch):
            self.store.refresh(s)
        self.assertEqual(self.store.raw[key],original)
        restarted=server.Store(self.temp.name)
        self.assertEqual(restarted.raw[key],original)
        self.assertTrue(restarted.board('xian')['board']['frozen'])

    def test_cache_corruption_falls_back_to_previous(self):
        s=self.store.station('xian')
        path=server.board_source(s['board_url'])[0];key=server.source_key(path)
        raw={**fixture(), 'path':path,'fetched_at':1}
        server.atomic_json(Path(self.temp.name)/(key+'.previous.json.gz'),raw,True)
        (Path(self.temp.name)/(key+'.json.gz')).write_bytes(b'broken')
        self.assertEqual(server.Store(self.temp.name).raw[key],raw)

    def test_url_and_config_validation_does_not_mutate_config(self):
        before=copy.deepcopy(self.store.config)
        for url in ['http://127.0.0.1/x/y','https://board.xcpcio.com.evil.test/a/b','https://board.xcpcio.com/a/../b','https://board.xcpcio.com/a/%2e%2e/b','https://board.xcpcio.com:443/a/b',
                    'https://xcpcio.com.evil.test/board/a/b','https://xcpcio.com/a/b',
                    'https://xcpcio.com/board/a/%2e%2e/b','https://xcpcio.com:443/board/a/b']:
            with self.assertRaises(ValueError):
                self.store.update('xian',dict(board_url=url))
        with self.assertRaises(ValueError):
            self.store.update('xian',dict(freeze_after=float('nan')))
        self.assertEqual(self.store.config,before)
        self.assertEqual(server.board_source(URL)[0],'icpc/51st/xian')

    def test_international_liaoning_formal_link_preserves_station_media(self):
        warmup = 'https://board.xcpcio.com/provincial-contest/2026/liaoning-warmup?group=all'
        formal = 'https://xcpcio.com/board/provincial-contest/2026/liaoning'
        self.store.update('liaoning', dict(title='辽宁省赛 · 热身赛', board_url=warmup,
            media=[dict(url='https://live.bilibili.com/1987273184', title='东北大学 ACM 直播')],
            reveal=True, contest_type='provincial'))
        before = self.store.station('liaoning')
        updated = self.store.update('liaoning', dict(title='辽宁省赛', board_url=formal+'?group=all'))
        self.assertEqual(updated['board_url'], formal+'?group=all')
        self.assertEqual(updated['upstream_group'], 'all')
        self.assertEqual(updated['contest_type'], 'provincial')
        self.assertFalse(updated['reveal'])
        self.assertEqual(self.store.station('liaoning')['media'], before['media'])
        self.assertEqual(updated['room'], before['room'])
        domestic = 'https://board.xcpcio.com/provincial-contest/2026/liaoning?group=all'
        self.assertEqual(server.board_source(formal+'?group=all')[0], server.board_source(domestic)[0])
        self.assertEqual(server.board_source(formal)[2], 'official')
        raw = fixture()
        raw['config']['organizations'] = dict(url='organizations.json')
        base = 'https://xcpcio.com/board/data/provincial-contest/2026/liaoning/'
        payloads = {base + name + '.json': raw[field] for name, field in
                    [('config', 'config'), ('team', 'teams'), ('run', 'runs'), ('organizations', 'organizations')]}
        with patch.object(self.store.fetcher, 'get', side_effect=lambda url, ttl=0: payloads[url]):
            self.store.refresh(self.store.station('liaoning'))
        self.assertEqual(len(self.store.board('liaoning')['board']['teams']), 3)
        restored = server.Store(self.temp.name).station('liaoning')
        self.assertEqual(restored['board_url'], formal+'?group=all')
        self.assertEqual(restored['media'], before['media'])


if __name__=='__main__':
    unittest.main()
