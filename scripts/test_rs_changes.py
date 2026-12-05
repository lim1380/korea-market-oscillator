import copy
import unittest
import numpy as np
import pandas as pd
from rs_changes import build_rs_changes, audit_rs_changes, rising
from rs_metrics import rank_rs, as_number


def fixture():
    dates = pd.bdate_range(
        '2025-01-01', periods=274
    ).strftime('%Y%m%d')

    keys = ['A','B','C','D']

    a = pd.DataFrame({
        k:100*(1+r)**np.arange(274)
        for k,r in zip(keys,[.001,.002,.003,.004])
    }, index=dates)

    a.loc[dates[-5:], 'A'] *= 10

    bad = pd.DataFrame(
        False,index=dates,columns=keys
    )

    vol = pd.DataFrame(
        100,index=dates,columns=keys
    )

    ordinary = pd.Series(
        [True,True,True,False],index=keys
    )

    rank = pd.Series(
        [99.,1.,50.,np.nan],index=keys
    )

    return a,bad,vol,ordinary,rank


def payload(a, ordinary, rank, out, anchors):
    return {
        'history':[{'date':d} for d in a.index],
        'rs_change_dates':anchors,
        'stocks':[
            dict(
                key=k,
                kind='보통주' if ordinary[k] else '우선주',
                rs=as_number(rank[k]),
                **out[k]
            )
            for k in ordinary.index
        ]
    }


class RSChangeTests(unittest.TestCase):

    def test_anchors_and_delta(self):
        a,b,v,o,r = fixture()
        d,dates = build_rs_changes(a,b,v,o,r)

        self.assertEqual(
            dates, {'5':a.index[-6],'21':a.index[-22]}
        )

        self.assertEqual(d['A']['rs_prev_5'],1)
        self.assertEqual(d['A']['rs_delta_5'],98)
        self.assertTrue(d['A']['rs_rising'])
        self.assertIsNone(d['D']['rs_prev_5'])

    def test_future_prices_do_not_change_prior_rank(self):
        a,b,v,o,r = fixture()
        x,_=build_rs_changes(a,b,v,o,r)

        a.iloc[-5:] *= 999

        y,_=build_rs_changes(a,b,v,o,r)

        self.assertEqual(x,y)

    def test_historical_volume(self):
        a,b,v,o,r=fixture()

        v.loc[a.index[-6],'A']=0

        x,_=build_rs_changes(a,b,v,o,r)

        self.assertIsNone(x['A']['rs_prev_5'])
        self.assertIsNotNone(x['A']['rs_prev_21'])

    def test_unknown(self):
        a,b,v,o,r=fixture()

        b.loc[a.index[-7],'A']=True

        x,_=build_rs_changes(a,b,v,o,r)

        self.assertIsNone(x['A']['rs_prev_5'])
        self.assertIsNotNone(x['A']['rs_prev_21'])

    def test_min_history(self):
        a,b,v,o,r=fixture()

        x,dates=build_rs_changes(
            a.iloc[1:],b.iloc[1:],v.iloc[1:],o,r
        )

        self.assertIsNone(dates['21'])
        self.assertIsNone(x['A']['rs_delta_21'])
        self.assertIsNotNone(x['A']['rs_delta_5'])

    def test_thresholds(self):
        self.assertTrue(rising(70,10,None))
        self.assertTrue(rising(70,None,20))
        self.assertFalse(rising(69,99,99))
        self.assertFalse(rising(99,9,19))
        self.assertFalse(rising(None,None,None))

    def test_audit(self):
        a,b,v,o,r=fixture()

        x,dates=build_rs_changes(a,b,v,o,r)

        d=payload(a,o,r,x,dates)

        self.assertEqual(audit_rs_changes(d),[])

        for field,value in [
            ('rs_delta_5',0),
            ('rs_prev_5',99),
            ('rs_rising',False)
        ]:
            bad=copy.deepcopy(d)
            bad['stocks'][0][field]=value

            self.assertTrue(audit_rs_changes(bad))

        bad=copy.deepcopy(d)
        bad['rs_change_dates']['5']=a.index[-1]

        self.assertTrue(audit_rs_changes(bad))


if __name__=='__main__':
    unittest.main()
