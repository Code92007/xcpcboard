import copy
from http.client import HTTPConnection
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import server
from test_board import fixture, START, run


class PollingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = server.Store(self.temp.name)
        self.station = self.store.station('xian')
        self.key = server.source_key(server.board_source(self.station['board_url'])[0])

    def test_lifecycle_boundaries_resume_live_polling_and_do_not_fetch_archives(self):
        public = dict(source=self.key,start_time=START,end_time=START+18000)
        for now, expected in [(START-3601,600),(START-3600,60),(START-300,server.POLL),
                              (START,server.POLL),(START+18000,60),(START+21600,900),
                              (START+18000+86400,21600)]:
            self.assertEqual(self.store.sync_interval(public,now),expected)
        self.store.health[self.key] = dict(last_success=START-310)
        self.assertFalse(self.store.refresh_due(public,START-301))
        self.assertTrue(self.store.refresh_due(public,START-295),'entering live window must not wait for a prestart timer')
        self.store.health[self.key] = dict(last_success=START+100000)
        self.assertFalse(self.store.refresh_due(public,START+100015))
        self.assertTrue(self.store.refresh_due(public,START+121600))
        self.assertFalse(self.store.board('xian')['health']['stale'])

    def test_failures_back_off_and_respect_retry_after(self):
        public=dict(source=self.key,start_time=START,end_time=START+18000)
        error=HTTPError('https://board.xcpcio.com',429,'Too Many Requests',{'Retry-After':'120'},None)
        with patch.object(server.time,'time',return_value=START+100),patch.object(self.store.fetcher,'get',side_effect=error):
            self.store.refresh(self.station)
        self.assertEqual(self.store.health[self.key]['consecutive_errors'],1)
        self.assertFalse(self.store.refresh_due(public,START+219))
        self.assertTrue(self.store.refresh_due(public,START+220))
        self.store.health[self.key]['consecutive_errors']=10
        self.assertEqual(self.store.sync_interval(public,START+221),900)

    def test_board_source_change_forces_initial_sync(self):
        self.store.update('xian',dict(board_url='https://board.xcpcio.com/icpc/51st/xian'))
        station=self.store.public_station(self.store.station('xian'))
        self.store.health[station['source']]=dict(last_success=START+100000,retry_at=START+200000)
        self.assertTrue(self.store.refresh_due(station,START+100001))

    def test_weak_validator_ignores_check_time_but_tracks_scores_freeze_and_settings(self):
        raw=dict(fixture(),path=server.board_source(self.station['board_url'])[0],fetched_at=START+90)
        raw['runs']=[run('1','t1','0',60,'ACCEPTED')]
        self.store.raw[self.key]=raw
        self.store.health[self.key]=dict(last_success=START+90,error='',checking=False)
        with patch.object(server.time,'time',return_value=START+100):
            _,etag,_=self.store.payload('xian',metadata=True)
        self.store.health[self.key]['last_success']=START+101
        with patch.object(server.time,'time',return_value=START+101):
            _,same,headers=self.store.payload('xian',metadata=True)
        self.assertEqual(same,etag)
        self.assertEqual(float(headers['X-XCPC-Last-Success']),START+101)
        changed=copy.deepcopy(raw);changed['runs'].append(run('2','t2','0',110,'ACCEPTED'))
        self.store.raw[self.key]=changed
        with patch.object(server.time,'time',return_value=START+120):
            _,scored,_=self.store.payload('xian',metadata=True)
        self.assertNotEqual(scored,etag)
        with patch.object(server.time,'time',return_value=START+15000):
            _,frozen,_=self.store.payload('xian',metadata=True)
        self.assertNotEqual(frozen,scored)
        self.store.update('xian',dict(title='修改标题'))
        with patch.object(server.time,'time',return_value=START+15001):
            _,edited,_=self.store.payload('xian',metadata=True)
        self.assertNotEqual(edited,frozen)

    def test_http_conditional_requests_return_empty_304_with_fresh_clock(self):
        self.store.raw[self.key]=dict(fixture(),path=server.board_source(self.station['board_url'])[0],fetched_at=START)
        self.store.health[self.key]=dict(last_success=START,error='')
        httpd=server.BoardHTTPServer(('127.0.0.1',0),server.Handler)
        httpd.store=self.store
        threading.Thread(target=httpd.serve_forever,daemon=True).start()
        self.addCleanup(httpd.server_close);self.addCleanup(httpd.shutdown)
        def request(path,etag=None):
            connection=HTTPConnection(*httpd.server_address,timeout=5)
            connection.request('GET',path,headers={'If-None-Match':etag} if etag else {})
            response=connection.getresponse()
            result=(response.status,response.read(),dict(response.getheaders()))
            connection.close();return result
        for path in ['/api/contests','/api/contests/xian']:
            status,body,headers=request(path)
            self.assertEqual(status,200);self.assertTrue(json.loads(body))
            status,body,revalidated=request(path,headers['ETag'])
            self.assertEqual((status,body),(304,b''))
            self.assertNotIn('Content-Length',revalidated)
            if path.endswith('/xian'):
                self.assertGreater(float(revalidated['X-XCPC-Server-Time']),0)


if __name__ == '__main__': unittest.main()
