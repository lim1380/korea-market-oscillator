import copy
import unittest
import numpy as np
import pandas as pd

from rs_metrics import (
    build_period_rs,
    rank_rs,
    audit_rs
)


def fixture():
    keys = [
        'KOSPI:A', 'KOSPI:B',
        'KOSDAQ:C', 'KOSDAQ:D', 'KOSDAQ:E'
    ]

    adj = pd.DataFrame({
        k: 100 * (1+r)**np.arange(253)
        for k, r in zip(
            keys, [.001, .002, .003, .004, .005]
        )
    })

    adj.loc[:220, keys[2]] = np.nan

    bad = pd.DataFrame(
        False,
        index=adj.index,
        columns=keys
    )

    eligible = pd.Series(
        [True, True, True, False, True],
        index=keys
    )

    markets = pd.Series(
        [k.split(':')[0] for k in keys],
        index=keys
    )

    return adj, bad, eligible, markets


class RSTests(unittest.TestCase):

    def test_rank(self):
        s = pd.Series(
            [1., 2., 2., 4., np.nan]
        )

        self.assertEqual(
            rank_rs(s).iloc[:4].tolist(),
            [1., 50., 50., 99.]
        )

        self.assertTrue(
            pd.isna(rank_rs(s).iloc[-1])
        )

        self.assertEqual(
            rank_rs(pd.Series([7.])).iloc[0],
            50
        )

    def test_periods(self):
        a, b, e, m = fixture()
        d = build_period_rs(a, b, e, m)

        self.assertAlmostEqual(
            d['KOSPI:A']['rs_return_1m'],
            1.001**21 - 1
        )

        self.assertEqual(
            d['KOSDAQ:E']['rs_12m'], 99
        )

        self.assertEqual(
            d['KOSPI:B']['rs_market_3m'], 99
        )

    def test_short_history(self):
        a, b, e, m = fixture()
        d = build_period_rs(a, b, e, m)

        self.assertIsNotNone(
            d['KOSDAQ:C']['rs_1m']
        )

        self.assertIsNone(
            d['KOSDAQ:C']['rs_3m']
        )

        self.assertIsNone(
            d['KOSDAQ:D']['rs_1m']
        )

    def test_unknown(self):
        a, b, e, m = fixture()

        b.loc[200, 'KOSPI:A'] = True

        d = build_period_rs(a, b, e, m)

        self.assertIsNotNone(
            d['KOSPI:A']['rs_1m']
        )

        self.assertIsNone(
            d['KOSPI:A']['rs_3m']
        )

    def test_minimum_sessions(self):
        a, b, e, m = fixture()

        d = build_period_rs(
            a.iloc[-21:],
            b.iloc[-21:],
            e, m
        )

        self.assertIsNone(
            d['KOSPI:A']['rs_1m']
        )

    def test_audit(self):
        a, b, e, m = fixture()
        d = build_period_rs(a, b, e, m)

        raw = pd.Series({
            k: d[k]['rs_return_12m']
            for k in e.index
        }, dtype=float)

        ranks = rank_rs(raw)

        local = {
            market: rank_rs(
                raw.where(m == market)
            )
            for market in m.unique()
        }

        def num(x):
            return None if pd.isna(x) else float(x)

        stocks = [
            dict(
                key=k,
                market=m[k],
                active=bool(e[k]),
                kind='보통주',
                rs_weighted_score=num(raw[k]),
                rs=num(ranks[k]),
                rs_market=num(local[m[k]][k]),
                **d[k]
            )
            for k in e.index
        ]

        self.assertEqual(
            audit_rs(stocks), []
        )

        broken = copy.deepcopy(stocks)
        broken[0]['rs_1m'] = 99

        self.assertTrue(
            audit_rs(broken)
        )

        broken = copy.deepcopy(stocks)
        broken[0]['rs_market_1m'] = None

        self.assertTrue(
            audit_rs(broken)
        )


if __name__ == '__main__':
    unittest.main()
