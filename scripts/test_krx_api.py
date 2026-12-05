import io
import json
import unittest
import urllib.error
from unittest.mock import patch
from krx_api import KRXError, request_rows


class KRXTests(unittest.TestCase):
    def call(self, endpoint='sto/stk_bydd_trd', day='20261204', key='test-key'):
        return request_rows('https://example.invalid/', endpoint, day, key)

    def response(self, obj):
        return io.BytesIO(json.dumps(obj).encode('utf-8'))

    def http(self, code):
        return urllib.error.HTTPError('https://example.invalid/', code, 'test', {}, None)

    def test_valid_and_empty(self):
        for rows in ([{'BAS_DD': '20261204'}], []):
            with patch('krx_api.urllib.request.urlopen', return_value=self.response({'OutBlock_1': rows})):
                self.assertEqual(self.call(), rows)

    def test_immediate_http_errors(self):
        for status, code in ((401, 'authorization'), (403, 'authorization'), (429, 'rate_limited'), (400, 'bad_request'), (404, 'bad_request')):
            with patch('krx_api.urllib.request.urlopen', side_effect=self.http(status)) as mock:
                with self.assertRaises(KRXError) as ctx:
                    self.call()
                self.assertEqual(ctx.exception.code, code)
                self.assertEqual(ctx.exception.http_status, status)
                self.assertEqual(mock.call_count, 1)
                self.assertNotIn('test-key', str(ctx.exception))

    def test_retry_success(self):
        with patch('krx_api.time.sleep'), patch('krx_api.urllib.request.urlopen', side_effect=[self.http(503), self.response({'OutBlock_1': []})]) as mock:
            self.assertEqual(self.call(), [])
            self.assertEqual(mock.call_count, 2)

    def test_retry_exhausted(self):
        for error, code in ((self.http(503), 'server_error'), (urllib.error.URLError('private detail'), 'network_error'), (TimeoutError(), 'network_error')):
            with patch('krx_api.time.sleep'), patch('krx_api.urllib.request.urlopen', side_effect=error) as mock:
                with self.assertRaises(KRXError) as ctx:
                    self.call()
                self.assertEqual(ctx.exception.code, code)
                self.assertEqual(mock.call_count, 3)
                self.assertNotIn('private detail', str(ctx.exception))

    def test_schema(self):
        for obj in ([], {}, {'OutBlock_1': [None]}):
            with patch('krx_api.urllib.request.urlopen', return_value=self.response(obj)):
                with self.assertRaisesRegex(KRXError, 'schema_error'):
                    self.call()

    def test_invalid_json(self):
        with patch('krx_api.urllib.request.urlopen', return_value=io.BytesIO(b'not-json')):
            with self.assertRaisesRegex(KRXError, 'invalid_json'):
                self.call()

    def test_response_date(self):
        for row, code in (({'BAS_DD': '20261203'}, 'date_mismatch'), ({}, 'response_date_missing')):
            with patch('krx_api.urllib.request.urlopen', return_value=self.response({'OutBlock_1': [row]})):
                with self.assertRaisesRegex(KRXError, code):
                    self.call()

    def test_optional_date_missing(self):
        with patch('krx_api.urllib.request.urlopen', return_value=self.response({'OutBlock_1': [{}]})):
            self.assertEqual(self.call('idx/kospi_dd_trd'), [{}])

    def test_invalid_request(self):
        with patch('krx_api.urllib.request.urlopen') as mock:
            with self.assertRaisesRegex(KRXError, 'invalid_request_date'):
                self.call(day='20260230')
            with self.assertRaisesRegex(KRXError, 'missing_credentials'):
                self.call(key='')
            mock.assert_not_called()


if __name__ == '__main__':
    unittest.main()
