import copy
import unittest
import numpy as np
import pandas as pd

from sector_breadth import (
    build_breadth_flags,
    build_sector_breadth,
    audit_sector_breadth
)


def fixture():
    stocks = [
        dict(
            key=str(i),
            sector='A',
            kind='보통주',
            active=True,
            rs=[95,85,70,60,50,40][i],
            rs_line_high_52w=i==0,
            vcp_state=(
                {'status':'READY'}
                if i==0 else None
            )
        )
        for i in range(6)
    ]

    adj = pd.DataFrame(
        100.,
        index=range(253),
        columns=[s['key'] for s in stocks]
    )

    adj.iloc[-1, 0] = 110
    adj.iloc[-1, 1] = 90

    unknown = adj.isna()

    return stocks, adj, unknown


def attach(stocks, adj, unknown):
    flags = build_breadth_flags(
        stocks, adj, unknown
    )

    for s in stocks:
        s['breadth_flags'] = flags[s['key']]

    return build_sector_breadth(stocks)['A']


class SectorBreadthTests(unittest.TestCase):

    def test_hits(self):
        s,a,u = fixture()
        b = attach(s,a,u)

        self.assertEqual(
            b['metrics']['price_high_52w']['hits'],1
        )

        self.assertEqual(
            b['metrics']['above_ma50']['hits'],1
        )

        self.assertEqual(
            b['metrics']['above_ma200']['hits'],1
        )

        self.assertEqual(
            b['metrics']['rs80']['pct'],33.33
        )

        self.assertEqual(
            b['metrics']['rs90']['pct'],16.67
        )

        self.assertEqual(
            b['metrics']['rs_line_high_52w']['hits'],1
        )

        self.assertEqual(
            b['vcp_ready_count'],1
        )

    def test_missing_history(self):
        s,a,u = fixture()

        a.iloc[0,0] = np.nan
        u.iloc[0,1] = True

        b = attach(s,a,u)['metrics']

        self.assertEqual(
            b['price_high_52w']['valid'],4
        )

        self.assertIsNone(
            b['price_high_52w']['pct']
        )

        self.assertEqual(
            b['above_ma50']['valid'],6
        )

    def test_eligibility(self):
        s,a,u = fixture()

        s[0]['active'] = False
        s[1]['kind'] = '우선주'
        s[2]['sector'] = '미분류'

        b = attach(s,a,u)

        self.assertEqual(
            b['active_count'],3
        )

        self.assertIsNone(
            b['metrics']['rs90']['pct']
        )

        self.assertEqual(
            b['vcp_ready_count'],0
        )

        self.assertTrue(
            all(
                x is None
                for x in s[0]['breadth_flags'].values()
            )
        )

    def test_short_history(self):
        s,a,u = fixture()

        b = attach(
            s,
            a.iloc[-50:],
            u.iloc[-50:]
        )['metrics']

        self.assertEqual(
            b['above_ma50']['valid'],6
        )

        self.assertEqual(
            b['above_ma200']['valid'],0
        )

        self.assertEqual(
            b['price_high_52w']['valid'],0
        )

    def test_missing_rs(self):
        s,a,u = fixture()

        s[0]['rs'] = None

        b = attach(s,a,u)['metrics']['rs80']

        self.assertEqual(b['valid'],5)
        self.assertEqual(b['pct'],20.0)

    def test_audit(self):
        s,a,u = fixture()

        b = attach(s,a,u)

        d = {
            'stocks':s,
            'sectors':[
                {
                    'sector':'A',
                    'active_count':6,
                    'breadth':b
                }
            ]
        }

        self.assertEqual(
            audit_sector_breadth(d),[]
        )

        bad = copy.deepcopy(d)

        bad['sectors'][0]['breadth'][
            'metrics'
        ]['rs90']['hits'] = 99

        self.assertTrue(
            audit_sector_breadth(bad)
        )


if __name__ == '__main__':
    unittest.main()
