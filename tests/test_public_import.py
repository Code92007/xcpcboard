import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import server
from public_import import match_teams, plan_import


def team(tid, name='队伍', org='甲校', members=None):
    return dict(id=tid, name=name, organization=org, members=members or [])


class PublicImportTests(unittest.TestCase):
    def test_vocational_schedule_only_imports_warmup_then_migrates_verified_accounts(self):
        with tempfile.TemporaryDirectory() as directory:
            store = server.Store(directory)
            station = store.station('vocational')
            path = server.board_source(station['board_url'])[0]
            warmup = server.board_source(station['warmup_board_url'])[0]
            key, old_key = server.source_key(path), server.source_key(warmup)
            title = '第十二届中国大学生程序设计竞赛（高职专场）'
            formal = dict(contest=dict(title=title, start_time='2026-11-28 12:00:00',
                                      end_time='2026-11-28 17:00:00', frozen_minute=60),
                          team=[], problem=[], solution=[], ccpc_meta=dict(n_problems=12))
            practice = copy.deepcopy(formal)
            practice['contest'].update(title=title+'-热身赛', start_time='2026-11-28 09:30:00',
                                       end_time='2026-11-28 11:00:00')
            practice['team'] = [dict(team_id='A01', name='同队', school='甲校', tmember='甲, 乙，丙')]
            with patch.object(store.fetcher, 'get', side_effect=[formal, practice]) as fetch:
                store.refresh(station)
            self.assertEqual(fetch.call_count, 2)
            pending = store.board('vocational')
            self.assertIsNone(pending['board'])
            self.assertTrue(pending['health']['awaiting_publication'])
            self.assertEqual(pending['station']['start_time'], server.epoch('2026-11-28T12:00:00+08:00'))
            self.assertEqual(pending['station']['preference_preview']['teams'][0]['members'], ['甲','乙','丙'])
            source_station = store.station('xian')
            source_path = server.board_source(source_station['board_url'])[0]
            source_raw = server.iccpc_raw(copy.deepcopy(practice), source_path)
            source_raw['teams'][0]['team_id'] = 'old'
            store.raw[server.source_key(source_path)] = source_raw
            source = store.public_station(source_station)['source']
            store.update('xian', dict(source=source, notes={'old':'群友备注'},
                public_groups=[dict(id='friends', name='群友', teams=['old'])],
                cf_bindings={'old':[dict(member='甲', handle='first'), dict(member='丙', handle='third')]}))
            imported = store.import_public('vocational', dict(source=old_key,
                sources=[dict(id='xian', source=source)], groups=['群友'], apply=True))
            self.assertEqual(imported['station']['public_groups'][0]['teams'], ['A01'])
            self.assertEqual(len(imported['station']['cf_bindings']['A01']), 2)
            self.assertNotIn(key, store.station('vocational')['profiles'])
            warmup_profile = copy.deepcopy(store.station('vocational')['profiles'][old_key])
            restored = server.Store(directory)
            self.assertIsNone(restored.board('vocational')['board'])
            formal['team'] = [dict(team_id='#cpc1012_B02', name='同队', school='甲校', tmember='甲,乙,丁')]
            with patch.object(restored.fetcher, 'get', return_value=formal):
                restored.refresh(restored.station('vocational'))
            public = restored.board('vocational')
            self.assertEqual(public['board']['teams'][0]['members'], ['甲','乙','丁'])
            self.assertFalse(public['health'].get('awaiting_publication', False))
            self.assertEqual(public['station']['notes'], {'B02':'群友备注'})
            self.assertEqual(public['station']['public_groups'][0]['teams'], ['B02'])
            self.assertEqual(public['station']['cf_bindings'], {'B02':[dict(member='甲', handle='first')]})
            self.assertEqual(public['station']['preference_sources'][0]['team_map'], {'A01':'B02'})
            self.assertEqual(restored.station('vocational')['profiles'][old_key], warmup_profile)
            self.assertEqual(server.Store(directory).station('vocational'), restored.station('vocational'))

    def test_pending_rosters_support_public_import_without_creating_formal_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            store = server.Store(directory)
            for sid in ['girls', 'leshan']:
                path = server.board_source(store.station(sid)['warmup_board_url'])[0]
                key = server.source_key(path)
                raw = dict(provider='iccpc', path=path, fetched_at=1,
                    config=dict(start_time='2026-11-07 15:00:00', end_time='2026-11-07 17:00:00'),
                    teams=[dict(team_id=sid, name='同队', school='甲校', tmember='甲、乙')],
                    runs=[], problems=[], ccpc_meta=dict(n_problems=0))
                server.atomic_json(Path(directory)/(key+'.json.gz'), raw, True)
                store.load(path)
            source = store.preference_key(store.station('girls'))
            target = store.preference_key(store.station('leshan'))
            store.update('girls', dict(source=source, notes={'girls':'群友备注'},
                public_groups=[dict(id='friends', name='群友', teams=['girls'])],
                cf_bindings={'girls':[dict(member='甲', handle='first')]}))
            request = dict(source=target, sources=[dict(id='girls', source=source)], groups=['群友'])
            before = store.config_path.read_bytes()
            self.assertEqual(store.import_public('leshan', request)['plan']['notes'], {'leshan':'群友备注'})
            self.assertEqual(store.config_path.read_bytes(), before)
            public = store.import_public('leshan', {**request, 'apply':True})['station']
            self.assertEqual(public['public_groups'][0]['teams'], ['leshan'])
            self.assertEqual(public['cf_bindings'], {'leshan':[dict(member='甲', handle='first')]})
            self.assertNotIn(public['source'], store.station('leshan')['profiles'])
            self.assertIsNone(store.board('leshan')['board'])

    def test_changed_roster_same_name_and_ambiguous_teams_do_not_match(self):
        before = [team('old', members=['甲','乙','丙']), team('single', '单人', members=['同名']),
                  team('dup1', '重名'), team('dup2', '重名')]
        after = [team('new', members=['甲','乙','丁']), team('other', '另一队', members=['同名','另一人']), team('dup-new', '重名')]
        matches, ambiguous = match_teams(before, after)
        self.assertEqual(matches, {})
        self.assertEqual(ambiguous, {'dup1','dup2'})

    def test_full_roster_can_match_renamed_team_with_different_organization(self):
        before = [team('old', members=['甲','乙','丙'])]
        after = [team('new', '新队名', '打星参赛', ['丙','乙','甲'])]
        self.assertEqual(match_teams(before, after)[0]['old']['id'], 'new')
        self.assertEqual(match_teams(before, after + [team('duplicate', '又一队', members=['甲','乙','丙'])])[0], {})

    def test_merge_keeps_notes_groups_and_existing_member_bindings(self):
        target = dict(station=dict(notes={'new':'现有备注'}, public_groups=[dict(id='keep', name='群友', teams=['existing'])],
                                  cf_bindings={'new':[dict(member='甲', handle='current')]}),
                      board=dict(teams=[team('new', members=['甲','乙'])]))
        source = dict(station=dict(title='往期', notes={'old':'旧备注'}, public_groups=[dict(id='old-group', name='群友', teams=['old']),
                                 dict(id='cyber', name='赛博大战', teams=['old'])],
                                 cf_bindings={'old':[dict(member='甲', handle='previous'), dict(member='乙', handle='second'), dict(member='甲', handle='previous_alt')]}),
                      board=dict(teams=[team('old', members=['甲','乙'])]))
        before = copy.deepcopy(target)
        plan = plan_import(target, [source], ['群友','赛博大战'])
        self.assertEqual(target, before)
        self.assertEqual(plan['notes'], {'new':'现有备注'})
        self.assertEqual(plan['public_groups'][0], dict(id='keep', name='群友', teams=['existing','new']))
        self.assertEqual(plan['public_groups'][1]['teams'], ['new'])
        self.assertEqual(plan['cf_bindings']['new'], [dict(member='甲', handle='current'), dict(member='甲', handle='previous'), dict(member='乙', handle='second')])
        self.assertEqual(plan['report']['bindings_added'], 2)
        self.assertEqual(len(plan['report']['conflicts']), 1)

    def test_preview_is_readonly_apply_merges_and_rejects_stale_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            store = server.Store(directory)
            for sid, default, tid in [('wuhan', server.WUHAN_STATION, 'old'), ('nanjing', server.NANJING_STATION, 'new')]:
                path = server.board_source(default['board_url'])[0]
                key = server.source_key(path)
                raw = dict(path=path, fetched_at=1, config=dict(contest_name='测试', start_time=1800000000000,
                           end_time=1800018000000, problems=[]), teams=[dict(id=tid, name='同队', organization='甲校', members=['甲','乙'])], organizations=[], runs=[])
                server.atomic_json(Path(directory)/(key+'.json.gz'), raw, True)
                store.load(path)
                if sid == 'wuhan':
                    store.update(sid, dict(source=key, notes={tid:'旧群友'}, public_groups=[dict(id='friends', name='群友', teams=[tid])]))
            source = store.public_station(store.station('wuhan'))
            target = store.public_station(store.station('nanjing'))
            request = dict(source=target['source'], sources=[dict(id='wuhan', source=source['source'])], groups=['群友'])
            before = store.config_path.read_bytes()
            plan = store.import_public('nanjing', request)
            self.assertEqual(store.config_path.read_bytes(), before)
            self.assertEqual(plan['plan']['notes'], {'new':'旧群友'})
            result = store.import_public('nanjing', {**request, 'apply':True})
            self.assertEqual(result['station']['notes'], {'new':'旧群友'})
            self.assertEqual(server.Store(directory).public_station(store.station('nanjing'))['public_groups'][0]['teams'], ['new'])
            for bad in [{**request, 'source':'stale'}, {**request, 'sources':[dict(id='wuhan', source='stale')]}]:
                with self.assertRaises(ValueError):
                    store.import_public('nanjing', bad)
