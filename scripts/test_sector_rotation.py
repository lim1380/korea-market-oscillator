import copy
import unittest
import numpy as np
import pandas as pd

from rs_metrics import build_period_rs
from sector_periods import build_sector_periods

from sector_rotation import (
    build_sector_rotation,
    audit_sector_rotation
)


def fixture(n=300):

    dates = pd.bdate_range(
        '2025-01-01',
        periods=n
    ).strftime('%Y%m%d')

    keys = (
        [f'A{i}' for i in range(5)]
        + [f'B{i}' for i in range(5)]
        + ['U']
    )

    c = pd.DataFrame(
        100.,
        index=dates,
        columns=keys
    )

    c.iloc[-5:,:5] = 120
    c.iloc[:-5,5:10] = 110
    c.iloc[-5:,5:10] = 100

    u = c.isna()
    v = c*0+100
    t = c*0+1e8

    t.iloc[-5:,:5] = 2e8

    stocks = [
        dict(
            key=k,
            sector=k[0] if k!='U' else '미분류',
            kind='보통주',
            market='KOSPI',
            active=True,
            value=float(t[k].iloc[-1]/1e8)
        )
        for k in keys
    ]

    rs = build_period_rs(
        c,u,
        v.iloc[-1]>0,
        pd.Series('KOSPI',index=keys)
    )

    for s in stocks:
        s.update(rs[s['key']])

    return stocks,c,u,v,t


def payload(args):

    s,c,*_ = args

    g = build_sector_periods(s)
    x = build_sector_rotation(*args)

    return {
        'stocks':s,

        'history':[
            {'date':d}
            for d in c.index
        ],

        'sectors':[
            dict(sector=k,**v,**x[k])
            for k,v in g.items()
        ]
    }


class SectorRotationTests(unittest.TestCase):

    def test_dates_and_delta(self):

        a = fixture()

        x = build_sector_rotation(
            *a
        )['A']['rotation']['5']

        self.assertEqual(
            x['date'],
            a[1].index[-6]
        )

        self.assertEqual(
            x['prior']['periods']['1m']['rs'],
            50
        )

        self.assertEqual(
            x['delta']['1m'],49
        )

    def test_turnover(self):

        q = build_sector_rotation(
            *fixture()
        )['A']['turnover']

        self.assertEqual(
            q['today']['value_eok'],10
        )

        self.assertEqual(
            q['recent5']['market_eok'],16
        )

        self.assertEqual(
            q['ratio_5_20'],2
        )

        self.assertAlmostEqual(
            q['share_delta_pp'],
            100*10/16-100*5/11
        )

    def test_unmapped_denominator(self):

        q = build_sector_rotation(
            *fixture()
        )['A']['turnover']['today']

        self.assertAlmostEqual(
            q['share_pct'],62.5
        )

    def test_missing_and_short(self):

        s,c,u,v,t = fixture(4)

        x = build_sector_rotation(
            s,c,u,v,t
        )['A']

        self.assertIsNone(
            x['rotation']['5']['prior']
        )

        self.assertIsNone(
            x['turnover']['prior20']['share_pct']
        )

        self.assertIsNone(
            x['turnover']['ratio_5_20']
        )

    def test_coverage(self):

        s,c,u,v,t = fixture()

        t.iloc[-5:,:2] = np.nan

        q = build_sector_rotation(
            s,c,u,v,t
        )['A']['turnover']

        self.assertEqual(
            q['recent5']['coverage_pct'],60
        )

        self.assertIsNone(
            q['ratio_5_20']
        )

    def test_prior_eligibility(self):

        s,c,u,v,t = fixture()

        v.iloc[-6,0] = 0

        x = build_sector_rotation(
            s,c,u,v,t
        )['A']['rotation']['5']['prior']

        self.assertEqual(
            x['active_count'],4
        )

        self.assertIsNone(
            x['periods']['1m']['rs']
        )

    def test_audit(self):

        d = payload(fixture())

        self.assertEqual(
            audit_sector_rotation(d),[]
        )

        for field in ('rotation','turnover'):

            bad = copy.deepcopy(d)

            del bad['sectors'][0][field]

            self.assertTrue(
                audit_sector_rotation(bad)
            )

        bad = copy.deepcopy(d)

        bad['sectors'][0]['turnover']['today']['share_pct'] = 99

        self.assertTrue(
            audit_sector_rotation(bad)
        )


if __name__=='__main__':
    unittest.main()
