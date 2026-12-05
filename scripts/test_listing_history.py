import copy
import unittest
import pandas as pd

from listing_history import (
    build_listing_history,
    audit_listing_history
)


def fixture():
    dates = pd.bdate_range(
        '2025-01-01', periods=300
    ).strftime('%Y%m%d').tolist()

    first = {
        'A': 0, 'B': 48, 'C': 49,
        'D': 299, 'E': 280
    }

    df = pd.DataFrame(
        [
            {'code': k, 'date': dates[i]}
            for k, i in first.items()
        ] + [{'code': 'A', 'date': dates[290]}]
    )

    latest = pd.DataFrame(
        {'code': list(first)}, index=list(first)
    )

    eligible = pd.Series(
        [True, True, True, False, True],
        index=latest.index
    )

    out = build_listing_history(
        df, dates, latest, eligible
    )

    d = {
        'history': [{'date': x} for x in dates],
        'stocks': [
            dict(
                key=k,
                active=bool(eligible[k]),
                kind='보통주',
                **out[k]
            )
            for k in latest.index
        ]
    }

    return dates, out, d


class ListingTests(unittest.TestCase):

    def test_left_censored(self):
        _, o, _ = fixture()

        self.assertTrue(
            o['A']['first_seen_censored']
        )

        self.assertFalse(
            o['A']['new_listing_candidate']
        )

    def test_boundary(self):
        _, o, _ = fixture()

        self.assertEqual(
            o['B']['observed_age'], 252
        )

        self.assertTrue(
            o['B']['new_listing_candidate']
        )

        self.assertTrue(
            o['C']['new_listing_candidate']
        )

    def test_inactive(self):
        _, o, _ = fixture()

        self.assertFalse(
            o['D']['new_listing_candidate']
        )

    def test_first_seen_not_last_reappearance(self):
        dates, o, _ = fixture()

        self.assertEqual(
            o['A']['first_seen'], dates[0]
        )

    def test_audit(self):
        _, _, d = fixture()

        self.assertEqual(
            audit_listing_history(d), []
        )

        for field, value in [
            ('first_seen', 'bad'),
            ('observed_age', 5),
            ('first_seen_censored', True),
            ('new_listing_candidate', False)
        ]:
            broken = copy.deepcopy(d)
            broken['stocks'][1][field] = value

            self.assertTrue(
                audit_listing_history(broken)
            )


if __name__ == '__main__':
    unittest.main()
