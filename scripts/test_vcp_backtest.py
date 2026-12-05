import unittest
import numpy as np
import pandas as pd

from vcp_backtest import (
    prepare,
    ranks_at,
    groups,
    outcome,
    signals_at,
    replay,
    summarize
)


def fixture():
    dates=pd.bdate_range(
        '2024-01-01',periods=320
    ).strftime('%Y%m%d').tolist()

    xp=[0,10,22,35,43,55,63,75,80,89]
    yp=[80,120,90,118,100,117,110,116,113,116]

    first=np.r_[
        np.linspace(20,79,163),
        np.interp(np.arange(90),xp,yp),
        np.linspace(116,130,67)
    ]

    c=pd.DataFrame(
        {
            'A':first,
            'B':np.full(320,100.)
        },
        index=dates
    )

    v=pd.DataFrame(
        1000.,
        index=dates,
        columns=c.columns
    )

    v.iloc[243:253,0]=400

    raw=dict(
        close=c,
        open=c.copy(),
        high=c+.1,
        low=c-.1,
        volume=v,
        value=v*0+2e8,
        shares=v*0+1e6,
        change=c.diff(),
        ordinary=v*0+1
    )

    return dates,raw


def arrays(raw):
    return {
        k:v.to_numpy()
        for k,v in raw.items()
    }


def legacy(*args):
    return {'status':'VCP 후보'}


class VCPBacktestTests(unittest.TestCase):

    def test_asof_invariance(self):
        d,r=fixture()
        a=prepare(r)

        x=signals_at(
            252,d,arrays(r),a,legacy
        )

        self.assertIn(
            (0,'V2_PATTERN'),x
        )

        short={
            k:v.iloc[:253]
            for k,v in r.items()
        }

        self.assertEqual(
            x,
            signals_at(
                252,d[:253],
                arrays(short),
                prepare(short),
                legacy
            )
        )

        # A future split must not alter past signals.
        r['shares'].iloc[270:,0]*=2

        for k in ('close','open','high','low'):
            r[k].iloc[270:,0]*=.5

        r['change'].iloc[270,0]=0

        self.assertEqual(
            x,
            signals_at(
                252,d,arrays(r),
                prepare(r),legacy
            )
        )

    def test_split_adjustment(self):
        d,r=fixture()

        for k in ('close','open','high','low'):
            r[k].iloc[270:,1]*=.5

        r['shares'].iloc[270:,1]*=2

        a=prepare(r)

        self.assertTrue(
            a['known'][270,1]
        )

        self.assertAlmostEqual(
            a['C'][270,1],100
        )

        self.assertFalse(
            a['unknown'][270,1]
        )

    def test_historical_eligibility(self):
        d,r=fixture()

        r['ordinary'].iloc[252,0]=0

        self.assertTrue(
            np.isnan(
                ranks_at(
                    252,arrays(r),prepare(r)
                )[0]
            )
        )

    def test_groups(self):
        v={'status':'VCP 후보'}
        p={'quality_pass':True}

        t={
            'status':'READY',
            'event_type':None,
            'event_date':None
        }

        g=groups(
            v,p,t,{'total':80},'20250101'
        )

        self.assertTrue({
            'V1_V2_BOTH',
            'V2_READY',
            'V2_SCORE_80_PLUS'
        }<=g)

        self.assertNotIn(
            'V2_QUALITY_FAIL',g
        )

    def test_outcome(self):
        d,r=fixture()

        a=prepare(r)
        x=arrays(r)

        y=outcome(252,1,5,x,a)

        self.assertEqual(
            y['status'],'ok'
        )

        self.assertAlmostEqual(
            y['return_pct'],
            100*(.9985/1.0015-1)
        )

        self.assertAlmostEqual(
            y['mae_pct'],-.1
        )

        self.assertEqual(
            outcome(318,1,5,x,a)['status'],
            'censored'
        )

        x['volume'][253,1]=0

        self.assertEqual(
            outcome(252,1,5,x,a)['status'],
            'no_entry'
        )

        x['volume'][253,1]=1000
        x['volume'][254,1]=0

        self.assertEqual(
            outcome(252,1,5,x,a)['status'],
            'missing_path'
        )

        a['known'][254,1]=True

        self.assertEqual(
            outcome(252,1,5,x,a)['status'],
            'corporate_action'
        )

    def test_replay_dedup_and_summary(self):
        d,r=fixture()

        x=arrays(r)
        a=prepare(r)

        events=replay(
            d,['A','B'],x,a,legacy
        )

        self.assertTrue(events)

        t=[
            e for e in events

            if e['cohort']=='TREND_TEMPLATE'
            and e['key']=='A'
        ]

        self.assertEqual(len(t),1)

        self.assertEqual(
            t[0]['date'],d[252]
        )

        for s in summarize(events):

            self.assertEqual(
                s['signals'],
                sum(
                    s[k] for k in (
                        'n',
                        'no_entry',
                        'censored',
                        'corporate_action',
                        'missing_path'
                    )
                )
            )

    def test_no_future_returns_in_signals(self):
        d,r=fixture()

        a=prepare(r)
        x=arrays(r)

        sig=signals_at(
            252,d,x,a,legacy
        )

        x['open'][253,0]*=1.5

        self.assertEqual(
            sig,
            signals_at(
                252,d,x,a,legacy
            )
        )


if __name__=='__main__':
    unittest.main()
