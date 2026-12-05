from io import BytesIO
import gzip
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import server


PRIMARY = 'https://board.xcpcio.com/data/icpc/51st/nanjing/'
INTERNATIONAL = 'https://xcpcio.com/board/data/icpc/51st/nanjing/'


def response(data, etag):
    result = BytesIO(json.dumps(data).encode())
    result.headers = {'ETag': etag}
    return result


class FetcherTests(unittest.TestCase):
    def test_explicit_international_source_reads_and_caches_that_origin_directly(self):
        fetcher = server.Fetcher()
        replies = [response([], 'international-prestart'),
                   HTTPError(INTERNATIONAL+'run.json', 304, 'Not Modified', {}, None)]
        with patch.object(fetcher.opener, 'open', side_effect=replies) as request:
            self.assertEqual(fetcher.get(INTERNATIONAL+'run.json'), [])
            self.assertEqual(fetcher.get(INTERNATIONAL+'run.json'), [])
        self.assertEqual([call.args[0].full_url for call in request.call_args_list],
                         [INTERNATIONAL+'run.json'] * 2)
        self.assertEqual(request.call_args_list[1].args[0].get_header('If-none-match'), 'international-prestart')
        self.assertNotIn(PRIMARY+'run.json', fetcher.cache)

    def test_gzip_and_304_reuse_transfer_only_compressed_bytes(self):
        fetcher = server.Fetcher()
        body = json.dumps([{'id':str(i), 'status':'ACCEPTED'} for i in range(100)]).encode()
        compressed = gzip.compress(body)
        reply = BytesIO(compressed)
        reply.headers = {'ETag':'compressed-version', 'Content-Encoding':'gzip'}
        replies = [reply, HTTPError(PRIMARY+'run.json',304,'Not Modified',{},None)]
        with patch.object(fetcher.opener,'open',side_effect=replies) as request:
            self.assertEqual(fetcher.get(PRIMARY+'run.json'),json.loads(body))
            self.assertEqual(fetcher.get(PRIMARY+'run.json'),json.loads(body))
        self.assertEqual(request.call_args_list[0].args[0].get_header('Accept-encoding'),'gzip')
        self.assertEqual(request.call_args_list[1].args[0].get_header('If-none-match'),'compressed-version')
        stats = fetcher.traffic_snapshot()['origins']['board.xcpcio.com']
        self.assertEqual((stats['requests'],stats['downloaded'],stats['not_modified']),(2,1,1))
        self.assertEqual(stats['wire_bytes'],len(compressed))
        self.assertEqual(stats['decoded_bytes'],len(body))

    def test_compressed_response_still_enforces_decoded_size_limit(self):
        fetcher = server.Fetcher()
        response = BytesIO(gzip.compress(b'x'*101))
        response.headers = {'Content-Encoding':'gzip'}
        with self.assertRaisesRegex(ValueError,'解压数据超过'):
            fetcher.read_response(response,PRIMARY+'run.json',100)

    def test_iccpc_listing_validates_identity_and_reuses_metadata_cache(self):
        uid = 'a2a73311-951a-498c-b5f1-2e6bcc81de36'
        boot = dict(UUID=uid, HasRank=False, Outrank=dict(uuid=uid, title='荆州', is_warmup=False,
                    start_time='2026-11-15T01:00:00Z', end_time='2026-11-15T06:00:00Z'))
        def page(value):
            return BytesIO(('<script>window.OR_BOOT = ' + json.dumps(value) + ';window.OR_ME=null;</script>').encode())
        fetcher = server.Fetcher()
        with patch.object(fetcher.opener, 'open', return_value=page(boot)) as request:
            listing = fetcher.iccpc_listing('iccpc:' + uid)
            self.assertEqual(listing['end']-listing['start'], 18000)
            self.assertFalse(listing['has_rank'])
            self.assertEqual(fetcher.iccpc_listing('iccpc:' + uid), listing)
            self.assertEqual(request.call_count, 1)
        fetcher.iccpc_listings.clear()
        for invalid in [dict(boot, UUID='wrong'), dict(boot, HasRank='false'),
                        dict(boot, Outrank=dict(boot['Outrank'], start_time='2026-11-15 09:00:00'))]:
            with patch.object(fetcher.opener, 'open', return_value=page(invalid)), self.assertRaises(ValueError):
                fetcher.iccpc_listing('iccpc:' + uid)

    def test_region_denial_recovers_submissions_without_reusing_other_origin_validators(self):
        fetcher = server.Fetcher()
        run = {'id': '3779', 'team_id': 'A2002', 'problem_id': '2',
               'timestamp': 346220, 'status': 'ACCEPTED'}
        replies = [response([], 'cn-before-start'),
                   HTTPError(PRIMARY + 'run.json', 403, 'ip forbidden', {}, None),
                   response([run], 'international-live'),
                   HTTPError(INTERNATIONAL + 'run.json', 304, 'Not Modified', {}, None),
                   response({'problems': []}, 'international-config')]
        with patch.object(fetcher.opener, 'open', side_effect=replies) as request:
            self.assertEqual(fetcher.get(PRIMARY + 'run.json'), [])
            self.assertEqual(fetcher.get(PRIMARY + 'run.json'), [run])
            self.assertEqual(fetcher.get(PRIMARY + 'run.json'), [run])
            fetcher.get(PRIMARY + 'config.json', ttl=60)
        requests = [call.args[0] for call in request.call_args_list]
        self.assertEqual([r.full_url for r in requests],
                         [PRIMARY + 'run.json', PRIMARY + 'run.json', INTERNATIONAL + 'run.json',
                          INTERNATIONAL + 'run.json', INTERNATIONAL + 'config.json'])
        self.assertEqual(requests[1].get_header('If-none-match'), 'cn-before-start')
        self.assertIsNone(requests[2].get_header('If-none-match'))
        self.assertEqual(requests[3].get_header('If-none-match'), 'international-live')
        self.assertEqual(fetcher.cache[PRIMARY + 'run.json']['data'], [])

    def test_unavailable_official_alternative_preserves_last_good_response(self):
        fetcher = server.Fetcher()
        with patch.object(fetcher.opener, 'open', return_value=response([{'id': 'old'}], 'old')):
            fetcher.get(PRIMARY + 'run.json')
        previous = fetcher.cache[PRIMARY + 'run.json'].copy()
        failures = [HTTPError(PRIMARY + 'run.json', 403, 'Forbidden', {}, None),
                    HTTPError(INTERNATIONAL + 'run.json', 503, 'Unavailable', {}, None)]
        with patch.object(fetcher.opener, 'open', side_effect=failures), self.assertRaises(HTTPError):
            fetcher.get(PRIMARY + 'run.json')
        self.assertEqual(fetcher.cache[PRIMARY + 'run.json'], previous)
        self.assertNotIn(INTERNATIONAL + 'run.json', fetcher.cache)
        self.assertEqual(fetcher.xcpcio_origin, 'https://board.xcpcio.com/data/')

    def test_only_region_denial_uses_alternative_and_input_hosts_remain_restricted(self):
        fetcher = server.Fetcher()
        error = HTTPError(PRIMARY + 'run.json', 404, 'Not Found', {}, None)
        with patch.object(fetcher.opener, 'open', side_effect=error) as request:
            with self.assertRaises(HTTPError):
                fetcher.get(PRIMARY + 'run.json')
            self.assertEqual(request.call_count, 1)
            with self.assertRaises(ValueError):
                fetcher.get('https://example.com/run.json')
            self.assertEqual(request.call_count, 1)


if __name__ == '__main__':
    unittest.main()
