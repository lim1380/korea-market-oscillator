import io
import unittest
import zipfile

from unittest.mock import patch

from theme_source import (
    date_windows,
    parse_corp_codes,
    report_rank,
    collect_reports,
    build_manifest,
    probe_document
)


def archive(name, content):
    stream = io.BytesIO()

    with zipfile.ZipFile(
        stream, 'w'
    ) as z:
        z.writestr(name, content)

    return stream.getvalue()


def report(
    period='2026.09',
    filed='20261113',
    receipt='20261113000001',
    title='분기보고서'
):
    return {
        'corp_code': '00123456',
        'report_nm': f'{title} ({period})',
        'rcept_dt': filed,
        'rcept_no': receipt,
        'rm': ''
    }


class ThemeSourceTests(unittest.TestCase):

    def test_date_windows(self):

        windows = list(
            date_windows(
                '20261204',
                days=120
            )
        )

        self.assertEqual(
            len(windows), 2
        )

        self.assertEqual(
            windows[-1][1],
            '20261204'
        )

    def test_corp_codes(self):

        xml = '''
        <result>
          <list>
            <corp_code>00123456</corp_code>
            <stock_code>005930</stock_code>
          </list>
          <list>
            <corp_code>00987654</corp_code>
            <stock_code>005930</stock_code>
          </list>
          <list>
            <corp_code>00000001</corp_code>
            <stock_code></stock_code>
          </list>
        </result>
        '''

        m = parse_corp_codes(
            archive('CORPCODE.xml', xml)
        )

        self.assertEqual(
            m['005930'],
            {'00123456','00987654'}
        )

        self.assertEqual(
            len(m),1
        )

    def test_report_rank(self):

        recent = report()

        old = report(
            period='2025.12',
            filed='20261201',
            receipt='20261201000001',
            title='사업보고서'
        )

        self.assertGreater(
            report_rank(recent,'20261204'),
            report_rank(old,'20261204')
        )

        future = report(
            filed='20261207',
            receipt='20261207000001'
        )

        self.assertIsNone(
            report_rank(future,'20261204')
        )

        corrected = report(
            filed='20261130',
            receipt='20261130000001',
            title='[기재정정]분기보고서'
        )

        self.assertGreater(
            report_rank(corrected,'20261204'),
            report_rank(recent,'20261204')
        )

    def test_pagination(self):

        class FakeClient:

            def __init__(self):
                self.calls = 0

            def json(self, endpoint, **params):

                self.calls += 1

                r = (
                    report(period='2026.06')

                    if params['page_no'] == 1

                    else report()
                )

                r = dict(r)

                if params['page_no'] == 1:
                    r['rcept_no'] = '20261112000001'

                return {
                    'status':'000',
                    'total_page':2,
                    'list':[r]
                }

        client = FakeClient()

        with patch(
            'theme_source.date_windows',
            return_value=[
                ('20261001','20261204')
            ]
        ):
            result = collect_reports(
                client,
                {'00123456'},
                '20261204'
            )

        self.assertEqual(
            client.calls,2
        )

        self.assertEqual(
            result['00123456']['report_nm'],
            '분기보고서 (2026.09)'
        )

    def test_manifest_statuses(self):

        def row(code, scope):
            return {
                'key':'KOSPI:'+code,
                'code':code,
                'name':'TEST',
                'market':'KOSPI',
                'scope':scope
            }

        rows = [
            row('005930','ordinary'),
            row('000660','ordinary'),
            row('005935','excluded'),
            row('123456','ordinary'),
            row('234567','ordinary'),
            row('345678','metadata_missing')
        ]

        corp = {
            '005930':{'00123456'},

            '123456':{
                '00123456','00987654'
            },

            '234567':{'00987654'}
        }

        result = build_manifest(
            rows,
            corp,
            {'00123456':report()}
        )

        self.assertEqual(
            [x['status'] for x in result],
            [
                'ready',
                'no_corp_code',
                'excluded',
                'ambiguous_corp',
                'no_periodic_report',
                'metadata_missing'
            ]
        )

        self.assertTrue(
            result[0]['source_url'].endswith(
                '20261113000001'
            )
        )

    def test_document_probe(self):

        xml = '''
        <DOCUMENT>
          <SECTION-1>
            <TITLE>II. 사업의 내용</TITLE>
            <P>테스트 사업내용</P>
          </SECTION-1>
        </DOCUMENT>
        '''

        result = probe_document(
            archive('report.xml',xml)
        )

        self.assertEqual(
            result['parsed_xml_files'],1
        )

        self.assertTrue(
            result['business_heading']
        )

class DartDocumentEncodingTests(unittest.TestCase):

    def test_cp949_document(self):

        xml = (
            '<?xml version="1.0" '
            'encoding="EUC-KR"?>'
            '<DOCUMENT>'
            '<TITLE>II. 사업의 내용</TITLE>'
            '</DOCUMENT>'
        )

        result = probe_document(
            archive(
                'report.xml',
                xml.encode('cp949')
            )
        )

        self.assertTrue(
            result['business_heading']
        )

        self.assertEqual(
            result['strict_xml_files'], 1
        )

    def test_conflicting_encoding(self):

        xml = (
            '<?xml version="1.0" '
            'encoding="EUC-KR"?>'
            '<DOCUMENT>'
            '<TITLE>II. 사업의 내용</TITLE>'
            '</DOCUMENT>'
        )

        result = probe_document(
            archive(
                'report.xml',
                xml.encode('utf-8')
            )
        )

        self.assertTrue(
            result['business_heading']
        )

        self.assertEqual(
            result['strict_xml_files'], 1
        )

    def test_nonstandard_xml(self):

        xml = '''
        <DOCUMENT>
          <P>A & B</P>
          <TITLE>
            II. <SPAN>사업의 내용</SPAN>
          </TITLE>
        </DOCUMENT>
        '''

        result = probe_document(
            archive('report.xml', xml)
        )

        self.assertTrue(
            result['business_heading']
        )

        self.assertEqual(
            result['fallback_files'], 1
        )

    def test_no_business_heading(self):

        xml = '''
        <DOCUMENT>
          <TITLE>감사보고서</TITLE>
          <P>사업의 내용</P>
        </DOCUMENT>
        '''

        result = probe_document(
            archive('report.xml', xml)
        )

        self.assertFalse(
            result['business_heading']
        )
if __name__ == '__main__':
    unittest.main()
