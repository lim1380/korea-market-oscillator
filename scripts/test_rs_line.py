import copy
import unittest
import numpy as np
import pandas as pd

from rs_line import build_rs_line, audit_rs_line, FIELDS


def fixture():
    dates = pd.bdate_range(
        '2025-01-01', periods=253
    ).strftime('%Y%m%d')

    base = pd.Series(100., index=dates)
    base.iloc[-1] = 80.

    a = pd.DataFrame(
        100., index=dates,
        columns=['A','B','C','D','E']
    )

    a.iloc[-1] = [90.,110.,80.,70.,90.]

    bad = pd.DataFrame(
        False,
        index=dates,
        columns=a.columns
    )

    eligible = pd.Series(
        [True,True,True,True,False],
        index=a.columns
    )

    return a,bad,eligible,base


class RSLineTests(unittest.TestCase):

    def test_high_and_leading(self):
        a,b,e,i=fixture()
        x=build_rs_line(a,b,e,i)

        self.assertTrue(x['A']['rs_line_leading'])

        self.assertAlmostEqual(
            x['A']['rs_line_gap_52w'],12.5
        )

        self.assertAlmostEqual(
            x['A']['rs_line_price_gap_52w'],-10
        )

        self.assertTrue(x['B']['rs_line_high_52w'])
        self.assertFalse(x['B']['rs_line_leading'])

    def test_tie_and_decline(self):
        a,b,e,i=fixture()
        x=build_rs_line(a,b,e,i)

        self.assertFalse(x['C']['rs_line_high_52w'])
        self.assertFalse(x['D']['rs_line_high_52w'])

    def test_ineligible_and_unknown(self):
        a,b,e,i=fixture()

        b.iloc[-20,0]=True

        x=build_rs_line(a,b,e,i)

        self.assertTrue(
            all(x['A'][f] is None for f in FIELDS)
        )

        self.assertTrue(
            all(x['E'][f] is None for f in FIELDS)
        )

    def test_missing_price(self):
        a,b,e,i=fixture()

        a.iloc[0,0]=np.nan

        x=build_rs_line(a,b,e,i)

        self.assertIsNone(x['A']['rs_line'])

    def test_missing_benchmark(self):
        a,b,e,i=fixture()

        i.iloc[0]=np.nan

        x=build_rs_line(a,b,e,i)

        self.assertTrue(
            all(v['rs_line'] is None for v in x.values())
        )

    def test_short_history(self):
        a,b,e,i=fixture()

        x=build_rs_line(
            a.iloc[1:],b.iloc[1:],e,i
        )

        self.assertTrue(
            all(v['rs_line'] is None for v in x.values())
        )

    def test_audit(self):
        a,b,e,i=fixture()
        x=build_rs_line(a,b,e,i)

        d={
            'history':[
                {'date':k,'kospi':float(v)}
                for k,v in i.items()
            ],
            'stocks':[
                dict(
                    key=k,
                    close=float(a[k].iloc[-1]),
                    rs_12m=50 if e[k] else None,
                    **x[k]
                )
                for k in e.index
            ]
        }

        self.assertEqual(audit_rs_line(d),[])

        for field,value in [
            ('rs_line',99),
            ('rs_line_gap_52w',0),
            ('rs_line_price_gap_52w',0),
            ('rs_line_leading',False)
        ]:
            broken=copy.deepcopy(d)

            broken['stocks'][0][field]=value

            self.assertTrue(audit_rs_line(broken))


if __name__=='__main__':
    unittest.main()
