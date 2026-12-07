import csv
import tempfile
import unittest

from pathlib import Path

from theme_mapping import (
    FIELDS,
    load_theme_mapping,
    audit_theme_universe,
    read_sector_universe
)


def sample(**kwargs):
    r = {
        'theme_id': 'HBM',
        'theme_name': 'HBM',
        'code': '005930',
        'market': 'KOSPI',
        'name': '삼성전자',
        'role': 'product',
        'source_type': 'official',
        'source_url': 'https://example.com/product',
        'evidence': 'Test evidence',
        'reviewed_on': '2026-12-07'
    }

    r.update(kwargs)

    return r


class ThemeMappingTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

        self.path = (
            Path(self.tmp.name)
            / 'themes.csv'
        )

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rows):
        with self.path.open(
            'w',
            encoding='utf-8-sig',
            newline=''
        ) as f:

            writer = csv.DictWriter(
                f,
                fieldnames=FIELDS
            )

            writer.writeheader()
            writer.writerows(rows)

        return load_theme_mapping(
            self.path
        )

    def test_multiple_themes(self):
        m = self.write([
            sample(),

            sample(
                theme_id='AI_CHIP',
                theme_name='AI 반도체'
            )
        ])

        self.assertEqual(
            m['by_stock']['KOSPI:005930'],
            ['AI_CHIP','HBM']
        )

        report = audit_theme_universe(
            m,
            {'KOSPI:005930'}
        )

        self.assertEqual(
            report['membership_count'],2
        )

        self.assertEqual(
            report['unique_stocks'],1
        )

        self.assertEqual(
            report['multiple_themes'],1
        )

    def test_duplicate_member(self):
        with self.assertRaises(ValueError):
            self.write([
                sample(),
                sample()
            ])

    def test_invalid_fields(self):
        invalid = [
            {'code':'5930'},
            {'market':'OTHER'},
            {'source_url':'http://example.com'},
            {'source_type':'unknown'},
            {'role':'unknown'},
            {'evidence':''},
            {'reviewed_on':'2026-02-31'},
            {'theme_id':'bad id'}
        ]

        for changes in invalid:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.write([
                        sample(**changes)
                    ])

    def test_theme_name_conflict(self):
        with self.assertRaises(ValueError):
            self.write([
                sample(),

                sample(
                    code='000660',
                    theme_name='다른 이름'
                )
            ])

    def test_unmatched_stock(self):
        m = self.write([
            sample(),

            sample(
                code='000660',
                name='SK하이닉스'
            )
        ])

        report = audit_theme_universe(
            m,
            {'KOSPI:005930'}
        )

        self.assertEqual(
            report['matched'],1
        )

        self.assertEqual(
            report['unmatched'],
            ['KOSPI:000660']
        )

    def test_repository_seed(self):
        data = (
            Path(__file__).resolve()
            .parents[1]
            / 'data/v2'
        )

        m = load_theme_mapping(
            data / 'themes.csv'
        )

        known = read_sector_universe(
            data / 'sectors.csv'
        )

        report = audit_theme_universe(
            m, known
        )

        self.assertGreater(
            report['matched'],0
        )

        print(
            'Theme seed audit:',
            report,
            flush=True
        )

        for group in m['themes'].values():
            print(
                'Theme seed group:',
                group['theme_id'],
                len(group['members']),
                flush=True
            )


if __name__ == '__main__':
    unittest.main()
