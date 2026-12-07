import copy
import unittest
import numpy as np
import pandas as pd

from sector_breadth import (
    build_breadth_flags,
    build_sector_breadth
)

from sector_breadth_changes import (
    METRICS,
    build_breadth_changes,
    audit_breadth_changes
)


def fixture():
    stocks = [
        dict(
            key=str(i),
            sector='A',
            kind='보통주',
            market='KOSPI',
            active=True,
            rs=[95,85,70,60,50,40][i],
            rs_prev_5=[70,60,50,40,30,20][i],
            rs_prev_21=[70,60,50,40,30,20][i],
            rs_line_high_52w=i<2,
            vcp_state=None
        )
        for i in range(6)
    ]

    dates = pd.bdate_range(
        '2025-01-01',
        periods=280
    ).strftime('%Y%m%d')

    adj = pd.DataFrame(
        100.,
        index=dates,
        columns=[s['key'] for s in stocks]
    )

    adj.iloc[-1, :2] = 110.

    unknown = adj.isna()
    volume = adj*0+100

    benchmark = pd.Series(
        2500.,
        index=dates
    )

    return stocks, adj, unknown, volume, benchmark


def attach(stocks, adj, unknown, volume, benchmark):
    flags = build_breadth_flags(
        stocks, adj, unknown
    )

    for s in stocks:
        s['breadth_flags'] = flags[s['key']]

    current = build_sector_breadth(stocks)

    changes = build_breadth_changes(
        stocks,
        adj,
        unknown,
        volume,
        benchmark
    )

    return {
        'stocks': stocks,

        'history': [
            {'date': str(day)}
            for day in adj.index
        ],

        'sectors': [
            {
                'sector': sec,
                'breadth': g,
                'breadth_changes': changes[sec]
            }

            for sec, g in current.items()
        ]
    }


class SectorBreadthChangesTests(unittest.TestCase):

    def test_dates_and_delta(self):
        args = fixture()
        d = attach(*args)

        x = d['sectors'][0]['breadth_changes']

        for lag in (5, 21):
            q = x[str(lag)]

            self.assertEqual(
                q['date'],
                args[1].index[-lag-1]
            )

            for m in (
                'price_high_52w',
                'rs_line_high_52w',
                'rs80',
                'above_ma50',
                'above_ma200'
            ):
                self.assertEqual(
                    q['delta_pp'][m],
                    33.33
                )

            self.assertEqual(
                q['delta_pp']['rs90'],
                16.67
            )

    def test_no_future_data(self):
        s,a,u,v,b = fixture()

        first = attach(s,a,u,v,b)

        prior = copy.deepcopy(
            first['sectors'][0][
                'breadth_changes'
            ]['5']['prior']
        )

        a.iloc[-5:,:] = 200.
        v.iloc[-5:,:] = 0.
        b.iloc[-5:] = 5000.

        second = attach(s,a,u,v,b)

        self.assertEqual(
            prior,
            second['sectors'][0][
                'breadth_changes'
            ]['5']['prior']
        )

    def test_historical_activity(self):
        s,a,u,v,b = fixture()

        v.iloc[-6,:2] = 0.

        d = attach(s,a,u,v,b)

        q = d['sectors'][0][
            'breadth_changes'
        ]['5']

        self.assertEqual(
            q['prior']['active_count'],4
        )

        for metric in METRICS:
            self.assertIsNone(
                q['delta_pp'][metric]
            )

    def test_missing_benchmark(self):
        s,a,u,v,b = fixture()

        b.iloc[-20] = np.nan

        d = attach(s,a,u,v,b)

        q = d['sectors'][0][
            'breadth_changes'
        ]['5']

        self.assertIsNone(
            q['prior']['metrics'][
                'rs_line_high_52w'
            ]['pct']
        )

        self.assertIsNone(
            q['delta_pp']['rs_line_high_52w']
        )

    def test_short_history(self):
        s,a,u,v,b = fixture()

        for row in s:
            row['rs_prev_5'] = None
            row['rs_prev_21'] = None

        d = attach(
            s,
            a.iloc[-10:],
            u.iloc[-10:],
            v.iloc[-10:],
            b.iloc[-10:]
        )

        x = d['sectors'][0][
            'breadth_changes'
        ]

        self.assertIsNone(x['21']['date'])
        self.assertIsNone(x['21']['prior'])

        self.assertEqual(
            x['5']['prior']['metrics'][
                'above_ma50'
            ]['valid'],
            0
        )

        self.assertIsNone(
            x['5']['delta_pp']['above_ma50']
        )

    def test_audit(self):
        d = attach(*fixture())

        self.assertEqual(
            audit_breadth_changes(d),
            []
        )

        bad = copy.deepcopy(d)

        bad['sectors'][0][
            'breadth_changes'
        ]['5']['delta_pp']['rs80'] = 99.

        self.assertTrue(
            audit_breadth_changes(bad)
        )

    def test_audit_historical_flags(self):
        d = attach(*fixture())

        d['stocks'][0][
            'breadth_history'
        ]['5']['flags']['rs80'] = True

        self.assertTrue(
            audit_breadth_changes(d)
        )


if __name__ == '__main__':
    unittest.main()
