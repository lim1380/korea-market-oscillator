
"""STEP 10-A: synthetic regression checks for raw-row quarantine."""
import unittest
import numpy as np
import pandas as pd
from vcp_backtest import (prepare, ranks_at, outcome, summarize,
                          quality_mask, quality_report, HORIZONS, signals_at)


def fixture():
    d = pd.bdate_range('2024-01-01', periods=520).strftime('%Y%m%d').tolist()
    c = pd.DataFrame({'A':np.linspace(50,200,len(d)), 'B':100.},index=d)
    v = c*0+1000
    return d, dict(close=c,open=c.copy(),high=c+1,low=c-1,
                   volume=v,value=v*100,shares=v*1000,
                   change=c.diff(),ordinary=v*0+1)


def arrays(raw):
    return {k:v.to_numpy() for k,v in raw.items()}


class QualityTests(unittest.TestCase):
    def bad_bar(self,r,i=260,k=0):
        for f in ('open','high','low'):
            r[f].iat[i,k]=0

    def test_zero_ohl_and_missing_distinct(self):
        d,r=fixture()
        self.bad_bar(r)
        for f in r:
            r[f].iat[10,1]=np.nan
        r['volume'].iat[20,1]=0
        for f in ('open','high','low'):
            r[f].iat[20,1]=0
        r['volume'].iat[21,1]=np.nan
        r['high'].iat[22,1]=50
        mask=quality_mask(r)
        self.assertEqual(int(mask.to_numpy().sum()),3)
        self.assertTrue(mask.iat[260,0])
        self.assertTrue(mask.iat[21,1])
        self.assertTrue(mask.iat[22,1])
        self.assertFalse(mask.iat[10,1])
        self.assertFalse(mask.iat[20,1])

    def test_rs_expiry_and_no_mutation(self):
        d,r=fixture()
        self.bad_bar(r)
        before={k:v.copy(deep=True) for k,v in r.items()}
        a=prepare(r); x=arrays(r)
        self.assertTrue(np.isfinite(ranks_at(259,x,a)[0]))
        for i in (260,350,512):
            self.assertTrue(np.isnan(ranks_at(i,x,a)[0]))
        self.assertTrue(np.isfinite(ranks_at(513,x,a)[0]))
        self.assertTrue(np.isnan(a['hi'][511,0]))
        self.assertTrue(np.isfinite(a['hi'][512,0]))
        issues=quality_report(d,['A','B'],r,a['quality_bad'])
        self.assertEqual(len(issues),1)
        self.assertEqual(issues[0]['open'],0)
        self.assertEqual(issues[0]['rs_lookback_last_day'],d[512])
        for k in r:
            pd.testing.assert_frame_equal(r[k],before[k])

    def test_outcome_and_summary(self):
        d,r=fixture(); self.bad_bar(r)
        a=prepare(r); x=arrays(r)
        self.assertEqual(outcome(259,0,5,x,a)['status'],'data_quality_entry')
        self.assertEqual(outcome(257,0,5,x,a)['status'],'data_quality_path')
        self.assertIsNone(outcome(257,0,5,x,a)['return_pct'])
        self.assertIsNone(outcome(257,0,5,x,a)['mae_pct'])
        self.assertEqual(outcome(260,0,5,x,a)['status'],'ok')
        self.assertEqual(outcome(259,1,5,x,a)['status'],'ok')
        events=[]
        for i in (257,259,260):
            e=dict(date=d[i],key='A',cohort='TEST')
            for h in HORIZONS:
                e.update({f'{k}_{h}':v for k,v in outcome(i,0,h,x,a).items()})
            events.append(e)
        for s in summarize(events):
            self.assertEqual(s['signals'],sum(s[k] for k in
                ('n','no_entry','censored','corporate_action','missing_path',
                 'data_quality_entry','data_quality_path')))
        self.assertEqual(summarize(events)[0]['data_quality_entry'],1)

    def test_quality_blocked_candidate_never_reaches_vcp(self):
        d,r=fixture(); self.bad_bar(r)
        def forbidden(*args):
            self.fail('Quarantined candidate reached legacy VCP')
        self.assertEqual(signals_at(260,d,arrays(r),prepare(r),forbidden),{})

    def test_future_defect_does_not_change_prior_ranks(self):
        d,r=fixture(); x=arrays(r)
        old=ranks_at(259,x,prepare(r))
        self.bad_bar(r)
        np.testing.assert_equal(old,ranks_at(259,arrays(r),prepare(r)))

if __name__=='__main__':
    unittest.main()
