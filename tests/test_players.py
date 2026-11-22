import copy
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, MagicMock

import server
from players import Players, Conflict, observation_id, representative_team, regional_best, medal_cutoffs, star_medal, bound_candidates
from test_board import fixture, URL, START, run


def observation(source='source', team='a', member='甲'):
    return dict(id=observation_id(source,team,member),source=source,team_id=team,member=member,
                station_id='xian',title='ICPC 西安',board_url=URL,team_name='队伍',school='大学',start=START)


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.players=Players(self.directory.name)
        a,b=observation(),observation(team='b')
        self.observations={a['id']:a,b['id']:b}
        self.data=dict(name='甲',school='大学',handles=['First'],appearance_ids=[a['id']],
                       summary=dict(official=[1,2,3],star=[0,None,1],cpc_id=''))

    def test_atomic_ownership_persistence_and_duplicate_names_stay_independent(self):
        pid=self.players.save(self.data,self.observations)
        other=copy.deepcopy(self.data);other['handles']=['Second'];other['appearance_ids']=[observation(team='b')['id']]
        pid2=self.players.save(other,self.observations)
        self.assertNotEqual(pid,pid2)
        restored=Players(self.directory.name)
        first=next(p for p in restored.all() if p['id']==pid)
        self.assertEqual(first['summary']['star'],[0,None,1])
        first['handles']=['SECOND'];first['appearance_ids']=[]
        with self.assertRaisesRegex(Conflict,'CF 账号'):restored.save(first,self.observations)
        self.assertEqual(next(p for p in restored.all() if p['id']==pid)['handles'],['First'])
        self.assertEqual(len(next(p for p in restored.all() if p['id']==pid)['appearances']),1)

    def test_version_unlink_archive_restore_and_account_limit(self):
        pid=self.players.save(self.data,self.observations)
        p=self.players.all()[0];p['appearance_ids']=[];p['archived']=True
        self.players.save(p,self.observations)
        self.assertEqual(self.players.all(),[])
        with self.assertRaisesRegex(Conflict,'已变更'):self.players.save(p,self.observations)
        p=self.players.all(True)[0];p['archived']=False;p['appearance_ids']=[]
        self.players.save(p,self.observations)
        self.assertEqual(self.players.all()[0]['id'],pid)
        p=self.players.all()[0];p['handles']=['a','b']
        with self.assertRaisesRegex(ValueError,'只关联 1'):self.players.save(p,self.observations)

    def test_summaries_validate_unknowns_and_third_party_identity_is_unique(self):
        self.data['summary']['cpc_id']='11111111-1111-4111-8111-111111111111'
        self.players.save(self.data,self.observations)
        other=copy.deepcopy(self.data);other['handles']=[];other['appearance_ids']=[]
        with self.assertRaisesRegex(Conflict,'CPC Finder'):self.players.save(other,self.observations)
        for counts in [[-1,2,3],[True,0,0],[1.5,0,0],[1001,0,0],[1,2]]:
            other['summary']=dict(official=counts)
            with self.assertRaises(ValueError):self.players.save(other,self.observations)
        self.assertEqual(len(self.players.all()),1)

    def test_one_appearance_cannot_belong_to_two_people_or_inject_score(self):
        self.observations[observation()['id']]['solved']=999
        self.players.save(self.data,self.observations)
        self.assertNotIn('solved',self.players.all()[0]['appearances'][0])
        other={**self.data,'name':'乙','handles':[]}
        with self.assertRaisesRegex(Conflict,'参赛记录'):self.players.save(other,self.observations)

    def cpc_player(self):
        self.data['summary'].update(cpc_id='11111111-1111-4111-8111-111111111111',official_source='cpcfinder')
        return self.players.save(self.data,self.observations)

    def test_cpc_refresh_replaces_totals_preserves_manual_fields_and_prevents_regressions(self):
        pid=self.cpc_player();expected=self.players.summary_candidates()[0]
        result=self.players.update_cpc_summary(expected,[2,2,3],100000)
        self.assertTrue(result['updated'])
        self.assertFalse(self.players.update_cpc_summary(expected,[2,2,3],100001)['updated'])
        p=self.players.all()[0]
        self.assertEqual(p['summary']['official'],[2,2,3])
        self.assertEqual(p['summary']['star'],[0,None,1])
        self.assertEqual(p['handles'],['First']);self.assertEqual(len(p['appearances']),1)
        with self.assertRaisesRegex(ValueError,'低于'):
            self.players.update_cpc_summary(expected,[1,2,3],100002)
        p['appearance_ids']=[a['id'] for a in p['appearances']]
        p['summary'].update(official=[9,8,7],official_source='manual')
        self.players.save(p,self.observations)
        self.assertIsNone(self.players.update_cpc_summary(expected,[3,2,3],100003))
        self.assertEqual(self.players.all()[0]['summary']['official'],[9,8,7])

    def test_team_summary_persists_but_identity_change_discards_old_team(self):
        self.cpc_player();expected=self.players.summary_candidates()[0]
        team=dict(name='代表队',medals=[2,0,0],latest='2026-11-08',regional_best=dict(rank=1,contest='ICPC 区域赛',date='2026-11-08'))
        self.assertTrue(self.players.update_representative_team(expected,team,100000))
        restored=Players(self.directory.name);p=restored.all()[0]
        self.assertEqual(p['representative_team']['name'],'代表队')
        self.assertEqual(p['regional_best']['rank'],1)
        self.assertEqual(restored.summary_candidates()[0]['team_updated_at'],100000)
        p['appearance_ids']=[a['id'] for a in p['appearances']];p['school']='另一所大学'
        restored.save(p,self.observations)
        self.assertNotIn('representative_team',restored.all()[0])
        self.assertFalse(restored.update_representative_team(expected,team,100001))

    def test_unbound_and_archived_profiles_do_not_sync(self):
        self.cpc_player();p=self.players.all()[0];p['appearance_ids']=[];p['handles']=[]
        self.players.save(p,self.observations)
        self.assertEqual(self.players.summary_candidates(),[])
        p=self.players.all()[0];p.update(handles=['First'],appearance_ids=[],archived=True)
        self.players.save(p,self.observations)
        self.assertEqual(self.players.summary_candidates(),[])

    def test_batch_removal_is_atomic_versioned_and_restorable_after_restart(self):
        self.players.save(self.data,self.observations)
        self.players.save(dict(name='乙',school='大学',handles=['Second'],appearance_ids=[]),self.observations)
        before=self.players.all(True)
        records=[dict(id=p['id'],version=p['version']) for p in before]
        with self.assertRaises(Conflict):
            self.players.set_archived([records[0],{**records[1],'version':0}],True)
        self.assertEqual(self.players.all(True),before)
        for invalid in [[],[records[0],records[0]],[dict(id=records[0]['id'],version=True)],None]:
            with self.assertRaises(ValueError):self.players.set_archived(invalid,True)
        self.players.set_archived(records,True)
        self.assertEqual(self.players.all(),[])
        restored=Players(self.directory.name)
        archived=restored.all(True)
        self.assertEqual(len(archived),2)
        for previous,current in zip(before,archived):
            for key in ['handles','appearances','summary','name','school']:
                self.assertEqual(current[key],previous[key])
            self.assertEqual(current['version'],previous['version']+1)
        # A deleted profile still owns its account and can be restored individually.
        with self.assertRaises(Conflict):
            restored.save(dict(name='丙',handles=['First'],appearance_ids=[]),self.observations)
        p=archived[0]
        restored.set_archived([dict(id=p['id'],version=p['version'])],False)
        self.assertEqual([a['id'] for a in restored.all()],[p['id']])


class BoundCandidateTests(unittest.TestCase):
    def record(self,team,handles,member='甲',school='大学',start=START,current=True):
        return {**observation(team=team,member=member),'school':school,'handles':handles,
                'start':start,'current_source':current}

    def candidates(self,records,players=None,users=None):
        return bound_candidates({a['id']:a for a in records},players or [],users or {})

    def test_same_identity_and_shared_account_merge_but_namesakes_stay_separate(self):
        a=self.record('a',['First']);b=self.record('b',['FIRST','Second'],start=START+1)
        c=self.record('c',['Other']);d=self.record('d',['First'],school='另一所大学')
        rows=self.candidates([a,b,c,d,self.record('old',['Old'],current=False),self.record('empty',[])])
        self.assertEqual(len(rows),3)
        merged=next(r for r in rows if len(r['appearances'])==2)
        self.assertEqual(merged['id'],b['id']);self.assertEqual(merged['handles'],['FIRST','Second'])
        self.assertEqual({a['id'] for a in merged['appearances']},{a['id'],b['id']})

    def test_existing_alias_hidden_and_archived_accounts_are_not_offered(self):
        players=[dict(id='existing',handles=['Current'],appearances=[],archived=True,published=False)]
        users={'old':dict(handle='Current',rating=1700,max_rating=2100)}
        rows=self.candidates([self.record('old',['Old']),self.record('new',['New'])],players,users)
        self.assertEqual([r['handles'] for r in rows],[['New']])

    def test_drafts_are_reused_but_explicit_identities_cannot_be_bridged(self):
        a=self.record('a',['First'],start=START+3);b=self.record('b',['Second'],start=START+2)
        bridge=self.record('bridge',['First','Second'],start=START)
        drafts=[dict(id='draft1',handles=[],appearances=[a]),dict(id='draft2',handles=[],appearances=[b])]
        rows=self.candidates([a,b,bridge],drafts)
        self.assertEqual(len(rows),2)
        self.assertEqual({r['player_id'] for r in rows},{'draft1','draft2'})
        rows=self.candidates([a,b],[dict(id='draft',handles=[],appearances=[a,b])])
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['player_id'],'draft')

    def test_canonical_aliases_deduplicate_and_keep_ratings(self):
        rows=self.candidates([self.record('a',['Old','New'])],users={
            'old':dict(handle='New',rating=1900,max_rating=2400),'new':dict(handle='New',rating=1900,max_rating=2400)})
        self.assertEqual(rows[0]['handles'],['Old'])
        self.assertEqual(rows[0]['accounts'][0]['rating'],1900)
        self.assertEqual(rows[0]['accounts'][0]['max_rating'],2400)


class RepresentativeTeamTests(unittest.TestCase):
    def award(self,id,team,medal,date='2026-11-08',official=True):
        return dict(awardId=id,teamName=team,medalType=medal,date=date,official=official)

    def test_counts_each_team_separately_then_compares_gold_silver_bronze_and_recent_date(self):
        awards=[self.award(1,'旧队','GOLD','2024-01-01'),
                self.award(2,'新队','GOLD','2026-01-01'),self.award(3,'新队','SILVER'),
                self.award(4,'银牌队','SILVER'),self.award(5,'打星队','GOLD',official=False)]
        self.assertEqual(representative_team(awards)['name'],'新队')
        awards.append(self.award(6,'旧队','SILVER','2024-11-01'))
        self.assertEqual(representative_team(awards)['name'],'新队')
        awards.append(self.award(7,'旧队','BRONZE','2024-11-02'))
        self.assertEqual(representative_team(awards)['name'],'旧队')
        awards.append(self.award(8,'银牌队','GOLD'))
        awards.append(self.award(9,'银牌队','GOLD'))
        self.assertEqual(representative_team(awards)['medals'],[2,1,0])

    def test_duplicate_awards_do_not_inflate_and_all_zero_uses_latest(self):
        a=self.award(1,'一队','GOLD');b=self.award(2,'二队','GOLD','2026-11-09')
        self.assertEqual(representative_team([a,a,b])['name'],'二队')
        self.assertEqual(representative_team([self.award(3,'旧队','NONE','2020-01-01'),self.award(4,'近队','NONE')])['name'],'近队')
        self.assertEqual(representative_team([self.award(5,'打星','GOLD',official=False)])['name'],'')

    def test_regional_best_excludes_other_contest_levels_and_uses_official_rank(self):
        def award(title,rank,date='2026-11-08',official=True):
            return dict(contestName=title,officialRank=rank,rank=1,date=date,official=official)
        records=[award('第 51 届 ICPC 亚洲区域赛西安站',4,'2026-10-18'),
                 award('第 12 届 CCPC 中国大学生程序设计竞赛乐山站',4),
                 award('ICPC 亚洲区域赛邀请赛',1),award('ICPC 亚洲东部大陆总决赛',1),
                 award('ICPC 世界总决赛',1),award('CCPC 女生专场',1),award('ICPC 四川省赛',1),
                 award('ICPC Asia Nanjing Regional Contest',2,official=False),
                 award('CCPC 中国大学生程序设计竞赛乐山站',0)]
        self.assertEqual(regional_best(records),dict(rank=4,contest=records[1]['contestName'],date='2026-11-08'))
        records.append(award('ICPC Asia Nanjing Regional Contest',3,'2025-01-01'))
        self.assertEqual(regional_best(records)['rank'],3)
        self.assertIsNone(regional_best(records[2:-1]))

    def test_star_uses_last_formal_medalist_including_gaps_and_ties(self):
        teams=[dict(rank=1,official=True,medalType='GOLD'),dict(rank=5,official=True,medalType='GOLD'),
               dict(rank=8,official=True,medalType='SILVER'),dict(rank=12,official=True,medalType='BRONZE'),
               dict(rank=3,official=False),dict(rank=6,official=False),dict(rank=9,official=False)]
        cutoffs=medal_cutoffs(teams,7,4)
        self.assertEqual(cutoffs['ranks'],[5,8,12])
        self.assertEqual([star_medal(rank,cutoffs) for rank in [3,5,6,8,9,12,13]],[0,0,1,1,2,2,3])
        self.assertIsNone(star_medal(None,cutoffs))
        with self.assertRaisesRegex(ValueError,'不完整'):medal_cutoffs(teams,8,4)

    def test_star_percent_fallback_counts_only_formal_teams(self):
        teams=[dict(rank=r,official=True,medalType='NONE') for r in [2,5,8,10,11,13,15,16,17,18]]
        teams += [dict(rank=r,official=False) for r in [1,3,4,6,7,9,12,14]]
        self.assertEqual(medal_cutoffs(teams)['ranks'],[2,8,13])


class StorePlayerTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.store=server.Store(self.directory.name)
        clock=patch.object(server.time,'time',return_value=START+16000);clock.start();self.addCleanup(clock.stop)
        raw=fixture();raw['path']=server.board_source(URL)[0];raw['fetched_at']=START
        raw['teams'][0].update(members=['甲'],organization='大学')
        raw['runs']=[run('1','t1','0',14500,'AC')]
        self.store.config={'contests':[dict(id='xian',title='ICPC 西安',board_url=URL,profiles={},reveal=False)]}
        self.store.raw={server.source_key(raw['path']):raw}

    def test_only_explicit_links_and_freeze_protection_apply_to_directory(self):
        observations=self.store.player_observations();a=next(iter(observations.values()))
        p=self.store.save_player(dict(name='甲',school='大学',handles=['Current'],appearance_ids=[a['id']]))
        self.assertEqual(p['appearances'][0]['solved'],0)
        self.assertTrue(p['appearances'][0]['frozen'])
        self.assertFalse(p['appearances'][0]['final'])
        self.assertIn('Current',self.store.cf_handles())
        self.assertIn('current',self.store.ratings.pending)
        p['appearance_ids']=[a['id']];p['published']=False
        self.store.save_player(p)
        self.assertIsNone(self.store.player_detail(p['id']))
        self.assertEqual(len(self.store.player_catalog({},True)['players']),1)
        self.assertEqual(len(self.store.player_catalog({})['players']),0)
        serialized=json.dumps(self.store.player_catalog({}),ensure_ascii=False)
        self.assertNotIn('Current',serialized)

    def test_cpc_summary_uses_only_summary_endpoint_and_checks_identity(self):
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps(dict(data=dict(
            studentId='11111111-1111-4111-8111-111111111111',name='甲',schoolName='大学',goldCount=1,silverCount=2,bronzeCount=3))).encode()
        opener=MagicMock();opener.open.return_value=response
        with patch.object(server,'build_opener',return_value=opener):
            summary=self.store.cpc_summary(dict(name='甲',school='大学',cpc_id='11111111-1111-4111-8111-111111111111'))
            request=opener.open.call_args.args[0]
            self.assertEqual(request.full_url,'https://cpcfinder.com/api/student/11111111-1111-4111-8111-111111111111')
            self.assertEqual(summary['official'],[1,2,3]);self.assertNotIn('star',summary)
            with self.assertRaisesRegex(ValueError,'唯一'):self.store.cpc_summary(dict(name='同名',school='其他大学',cpc_id=summary['cpc_id']))
            with self.assertRaises(ValueError):self.store.cpc_summary(dict(cpc_id='https://evil.test/'))

    def test_unbound_players_are_hidden_until_cf_is_added_and_reappearances_do_not_duplicate(self):
        p=self.store.save_player(dict(name='待补充',school='大学',handles=[],appearance_ids=[]))
        self.assertEqual(self.store.player_catalog({})['total'],0)
        self.assertEqual(self.store.player_catalog({},True)['total'],0)
        self.assertIsNone(self.store.player_detail(p['id']))
        self.assertEqual(self.store.player_detail(p['id'],True)['name'],'待补充')
        p['handles']=['Added'];p['appearance_ids']=[]
        p=self.store.save_player(p)
        self.assertEqual(self.store.player_catalog({})['total'],1)
        self.assertEqual(self.store.player_catalog({})['players'][0]['id'],p['id'])
        p['handles']=[];p['appearance_ids']=[];self.store.save_player(p)
        self.assertEqual(self.store.player_catalog({})['total'],0)
        self.assertEqual(len(self.store.players.all(True)),1)

    def test_historical_cf_alias_cannot_be_assigned_to_another_player(self):
        first=self.store.save_player(dict(name='甲',school='大学',handles=['old_name'],appearance_ids=[]))
        self.store.ratings.users={'old_name':dict(handle='new_name',rating=1800,max_rating=2200)}
        with self.assertRaisesRegex(Conflict,'历史名称'):
            self.store.save_player(dict(name='乙',school='大学',handles=['NEW_NAME'],appearance_ids=[]))
        self.assertEqual(len(self.store.players.all(True)),1)

    def test_finished_revealed_board_counts_gold_without_adding_to_cpc_total(self):
        raw=next(iter(self.store.raw.values()));raw['config']['medal']=dict(official=dict(gold=1,silver=0,bronze=0))
        self.store.config=copy.deepcopy(self.store.config);self.store.config['contests'][0]['reveal']=True
        with patch.object(server.time,'time',return_value=START+20000):
            a=next(iter(self.store.player_observations().values()))
            self.assertTrue(a['final']);self.assertEqual(a['medal'],'gold')
            p=self.store.save_player(dict(name='甲',school='大学',handles=['First'],appearance_ids=[a['id']],
                summary=dict(official=[0,0,0],official_source='board')))
            self.assertEqual(p['summary']['official'],[1,0,0])
            p['appearance_ids']=[a['id']];p['summary'].update(official=[5,2,1],official_source='cpcfinder')
            self.assertEqual(self.store.save_player(p)['summary']['official'],[5,2,1])

    def test_refresh_updates_syr_like_summary_and_retains_counts_on_team_failure(self):
        p=self.store.save_player(dict(name='甲',school='大学',handles=['First'],appearance_ids=[],summary=dict(
            cpc_id='11111111-1111-4111-8111-111111111111',official=[0,1,0],official_source='cpcfinder',star=[None]*3)))
        with patch.object(self.store,'cpc_summary',return_value=dict(official=[1,1,0])),patch.object(
                self.store,'cpc_representative_team',return_value=dict(name='永恒流转',medals=[1,0,0],latest='2026-11-08')):
            self.assertTrue(self.store.refresh_player_summary(p['id'],100000)['ok'])
            self.assertFalse(self.store.refresh_player_summary(p['id'],100001)['updated'])
        row=self.store.player_detail(p['id'])
        self.assertEqual(row['summary']['official'],[1,1,0]);self.assertEqual(row['representative_team']['name'],'永恒流转')
        with patch.object(self.store,'cpc_summary',return_value=dict(official=[2,1,0])),patch.object(
                self.store,'cpc_representative_team',side_effect=ValueError('暂不可用')):
            self.assertFalse(self.store.refresh_player_summary(p['id'],100002)['ok'])
        restored=Players(self.directory.name)
        self.assertEqual(restored.all()[0]['summary']['official'],[2,1,0])
        self.assertEqual(restored.all()[0]['representative_team']['name'],'永恒流转')
        self.assertEqual(restored.summary_candidates()[0]['attempted_at'],100002)

    def test_daily_worker_respects_persisted_retry_backoff(self):
        p=self.store.save_player(dict(name='甲',school='大学',handles=['First'],appearance_ids=[],summary=dict(
            cpc_id='11111111-1111-4111-8111-111111111111',official=[0,1,0],official_source='cpcfinder',cpc_updated_at=1)))
        self.store.players.record_summary_attempt(p['id'],'暂不可用',START+16000)
        self.store.players=Players(self.directory.name)
        with patch.object(self.store,'refresh_player_summary') as refresh,patch.object(self.store.player_summary_wakeup,'wait',side_effect=StopIteration):
            with self.assertRaises(StopIteration):self.store.player_summary_worker()
            refresh.assert_not_called()
            with patch.object(server.time,'time',return_value=START+20000):
                with self.assertRaises(StopIteration):self.store.player_summary_worker()
            refresh.assert_called_once_with(p['id'],START+20000)

    def test_saving_name_school_and_cf_queues_automatic_identity_and_highlights(self):
        with patch.object(self.store, 'cpc_summary') as fetch:
            p = self.store.save_player(dict(name='甲', school='大学', handles=['First'], appearance_ids=[]))
            fetch.assert_not_called()
        self.assertTrue(self.store.player_summary_wakeup.is_set())
        self.assertEqual(self.store.players.summary_candidates(), [])
        self.assertEqual(len(self.store.players.summary_candidates(include_unlinked=True)), 1)
        result = dict(cpc_id='11111111-1111-4111-8111-111111111111', official=[2,1,0])
        with patch.object(self.store, 'cpc_summary', return_value=result) as fetch, patch.object(
                self.store, 'cpc_representative_team', return_value=dict(name='队名', medals=[1,1,0], latest='2026-11-15', star=[0,1,0], star_pending=0)):
            self.assertTrue(self.store.refresh_player_summary(p['id'])['linked'])
            fetch.assert_called_once_with(dict(name='甲', school='大学'))
        updated = self.store.player_detail(p['id'])
        self.assertEqual(updated['summary']['cpc_id'], result['cpc_id'])
        self.assertEqual(updated['summary']['official'], [2,1,0])
        self.assertEqual(updated['summary']['official_source'], 'cpcfinder')
        self.assertEqual(updated['summary']['star'], [0,1,0])
        self.assertEqual(updated['representative_team']['name'], '队名')
        self.assertEqual(updated['handles'], ['First'])

    def test_automatic_identity_failure_preserves_saved_profile_and_manual_counts(self):
        p = self.store.save_player(dict(name='甲', school='大学', handles=['First'], appearance_ids=[],
                                       summary=dict(official=[9,0,0], official_source='manual')))
        with patch.object(self.store, 'cpc_summary', side_effect=ValueError('没有唯一的同名同校摘要')):
            self.assertFalse(self.store.refresh_player_summary(p['id'])['ok'])
        self.assertEqual(self.store.player_detail(p['id'])['summary']['cpc_id'], '')
        with patch.object(self.store, 'cpc_summary', return_value=dict(cpc_id='11111111-1111-4111-8111-111111111111',official=[2,0,0])), patch.object(
                self.store, 'cpc_representative_team', return_value=dict(name='', medals=[0,0,0], latest='')):
            self.assertTrue(self.store.refresh_player_summary(p['id'])['ok'])
        self.assertEqual(self.store.player_detail(p['id'])['summary']['official'], [9,0,0])

    def test_automatic_identity_cannot_claim_owned_id_or_overwrite_concurrent_edit(self):
        p = self.store.save_player(dict(name='甲', school='大学', handles=['First'], appearance_ids=[]))
        expected = self.store.players.summary_candidates(include_unlinked=True)[0]
        p['school'] = '新大学'
        self.store.save_player(p)
        result = dict(cpc_id='11111111-1111-4111-8111-111111111111', official=[1,0,0])
        self.assertFalse(self.store.players.link_cpc_summary(expected, result, START))
        other = self.store.save_player(dict(name='乙',school='大学',handles=['Second'],appearance_ids=[],summary=dict(cpc_id=result['cpc_id'])))
        expected = next(p for p in self.store.players.summary_candidates(include_unlinked=True) if p['id'] != other['id'])
        with self.assertRaisesRegex(Conflict, '其他档案'):
            self.store.players.link_cpc_summary(expected, result, START)
        self.assertFalse(self.store.player_detail(expected['id'])['summary']['cpc_id'])

    def test_representative_team_reads_fixed_award_endpoint_and_returns_only_aggregate(self):
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps(dict(data=[dict(
            awardId=1,teamName='永恒流转',official=True,medalType='GOLD',date='2026-11-08',contestName='不应保留')])).encode()
        opener=MagicMock();opener.open.return_value=response
        with patch.object(server,'build_opener',return_value=opener):
            result=self.store.cpc_representative_team('11111111-1111-4111-8111-111111111111')
        self.assertEqual(opener.open.call_args.args[0].full_url,'https://cpcfinder.com/api/student/11111111-1111-4111-8111-111111111111/awards')
        self.assertEqual(result,dict(name='永恒流转',medals=[1,0,0],latest='2026-11-08',regional_best=None,
                                    official=[1,0,0],star=[0,0,0],star_pending=0))

    def test_verified_sources_merge_without_duplicate_awards_and_preserve_manual_overrides(self):
        first='11111111-1111-4111-8111-111111111111';second='22222222-2222-4222-8222-222222222222'
        p=self.store.save_player(dict(name='甲',school='大学 / 机构',handles=['First'],appearance_ids=[],summary=dict(
            cpc_id=first,official=[0,0,0],official_source='cpcfinder',star=[None]*3)))
        self.store.players.link_cpc_sources(p,[dict(cpc_id=first,school='大学'),dict(cpc_id=second,school='机构')],'大学 / 机构')
        award=dict(awardId=1,contestId=1,teamId=1,teamName='代表队',official=True,medalType='GOLD',rank=1,officialRank=1,
                   contestName='ICPC 亚洲区域赛西安站',date='2026-11-08')
        starred={**award,'awardId':2,'contestId':2,'official':False,'rank':6}
        with patch.object(self.store,'cpc_summary',return_value=dict(official=[1,0,0])) as summary,patch.object(
                self.store,'cpc_awards',side_effect=[[award,starred],[award,starred]]),patch.object(
                self.store,'cpc_contest_cutoffs',return_value=dict(ranks=[5,8,12])):
            self.assertTrue(self.store.refresh_player_summary(p['id'])['ok'])
            self.assertEqual([call.args[0]['school'] for call in summary.call_args_list],['大学','机构'])
        p=self.store.player_detail(p['id'])
        self.assertEqual(p['summary']['official'],[1,0,0]);self.assertEqual(p['summary']['star'],[0,1,0])
        self.assertEqual(p['representative_team']['medals'],[1,0,0])
        self.assertEqual(p['regional_best']['rank'],1)
        candidate=self.store.players.summary_candidates()[0]
        self.store.players.update_star_summary(candidate,[0,0,0],1,START+17000)
        self.assertEqual(self.store.player_detail(p['id'])['summary']['star'],[0,1,0])
        p=self.store.player_detail(p['id']);p['appearance_ids']=[];p['summary'].update(star=[9,0,0],star_source='manual')
        self.store.save_player(p)
        self.assertFalse(self.store.players.update_star_summary(candidate,[0,1,0],0,START+18000))
        self.assertEqual(self.store.player_detail(p['id'])['summary']['star'],[9,0,0])
        other=dict(name='乙',school='机构',handles=['Second'],appearance_ids=[],summary=dict(cpc_id=second))
        with self.assertRaisesRegex(Conflict,'合并至'):self.store.save_player(other)

    def test_http_public_private_and_write_routes(self):
        httpd=server.BoardHTTPServer(('127.0.0.1',0),server.Handler);httpd.store=self.store;httpd.token='test-secret-token-at-least-20'
        threading.Thread(target=httpd.serve_forever,daemon=True).start()
        self.addCleanup(httpd.server_close);self.addCleanup(httpd.shutdown)
        def request(method,path,data=None,auth=False,origin=None):
            c=HTTPConnection(*httpd.server_address,timeout=5);headers={}
            if auth:headers['Authorization']='Bearer '+httpd.token
            if origin:headers['Origin']=origin
            c.request(method,path,body=json.dumps(data) if data else None,headers=headers)
            r=c.getresponse();body=r.read();status=r.status;c.close();return status,body
        self.assertEqual(request('GET','/players')[0],200)
        self.assertEqual(request('GET','/api/admin/players')[0],401)
        self.assertEqual(request('GET','/api/admin/player-candidates')[0],401)
        self.assertEqual(request('GET','/api/players')[0],200)
        data=dict(name='甲',school='大学',handles=['First'],appearance_ids=[])
        self.assertEqual(request('PUT','/api/admin/players',data)[0],401)
        self.assertEqual(request('PUT','/api/admin/players',data,True,'https://evil.test')[0],403)
        status,body=request('PUT','/api/admin/players',data,True);self.assertEqual(status,200)
        p=json.loads(body)
        self.assertEqual(request('GET','/api/players/'+p['id'])[0],200)
        self.assertEqual(request('PUT','/api/admin/players',{**data,'id':p['id'],'version':0},True)[0],409)
        self.assertEqual(request('GET','/static/players.js')[0],200)
        self.assertEqual(request('GET','/static/players.css')[0],200)
        self.assertEqual(request('GET','/api/admin/player-candidates?bound_unlisted=1')[0],401)
        removal=dict(action='archive',archived=True,players=[dict(id=p['id'],version=p['version'])])
        self.assertEqual(request('PUT','/api/admin/players',removal)[0],401)
        self.assertEqual(request('PUT','/api/admin/players',removal,True,'https://evil.test')[0],403)
        self.assertEqual(request('PUT','/api/admin/players',removal,True)[0],200)
        self.assertEqual(json.loads(request('GET','/api/players')[1])['total'],0)
        self.assertEqual(json.loads(request('GET','/api/admin/players',auth=True)[1])['total'],0)
        archived=json.loads(request('GET','/api/admin/players?archived=1',auth=True)[1])['players']
        self.assertEqual(len(archived),1)
        self.assertEqual(request('PUT','/api/admin/players',removal,True)[0],409)
        removal.update(archived=False,players=[dict(id=p['id'],version=archived[0]['version'])])
        self.assertEqual(request('PUT','/api/admin/players',removal,True)[0],200)
        self.assertEqual(json.loads(request('GET','/api/players')[1])['total'],1)

    def test_bound_picker_reuses_draft_and_import_preserves_station_data(self):
        station=self.store.config['contests'][0]
        source=server.source_key(server.board_source(URL)[0])
        station['profiles'][source]=dict(cf_bindings={'t1':[dict(member='甲',handle='Old')]},
                                        notes={'t1':'备注'},public_groups=[dict(id='friends',name='关注',teams=['t1'])])
        before=copy.deepcopy(self.store.config)
        self.store.ratings.users={'old':dict(handle='Current',rating=1800,max_rating=2200)}
        rows=self.store.player_candidates({'bound_unlisted':['1'],'q':['Current']})
        self.assertEqual(rows['total'],1)
        candidate=rows['candidates'][0]
        self.assertEqual(candidate['accounts'][0]['max_rating'],2200)
        draft=self.store.save_player(dict(name='甲',school='大学',handles=[],appearance_ids=[candidate['id']]))
        self.assertEqual(self.store.player_candidates({'bound_unlisted':['1']})['candidates'][0]['player_id'],draft['id'])
        p=self.store.save_player({**draft,'handles':candidate['handles'],'appearance_ids':[a['id'] for a in candidate['appearances']]})
        self.assertEqual(self.store.player_candidates({'bound_unlisted':['1']})['total'],0)
        self.store.save_player(dict(action='archive',archived=True,players=[dict(id=p['id'],version=p['version'])]))
        self.assertEqual(self.store.player_candidates({'bound_unlisted':['1']})['total'],0)
        self.assertEqual(self.store.config,before)
        self.assertEqual(self.store.ratings.users['old']['rating'],1800)


class BootstrapTests(unittest.TestCase):
    def test_only_current_rosters_import_and_ambiguous_names_are_not_combined(self):
        from bootstrap_players import build_seed
        with tempfile.TemporaryDirectory() as directory:
            store=server.Store(directory)
            a,b,old=observation(),observation(team='b'),observation(source='old',member='不在当前榜单')
            for item in [a,b,old]:
                item.update(current_source=item is not old,official=True,final=True,medal='gold',handles=[])
            records={r['id']:r for r in [a,b,old]}
            summary=Path(directory)/'summary.json';summary.write_text(json.dumps(dict(students=[])))
            with patch.object(store,'player_observations',return_value=records):
                result=build_seed(store,summary)
                self.assertEqual(result['created'],2)
                self.assertEqual(result['ambiguous'],1)
                self.assertTrue(all(p['name']=='甲' and len(p['appearances'])==1 for p in store.players.all()))
                self.assertEqual(build_seed(store,summary)['created'],0)
