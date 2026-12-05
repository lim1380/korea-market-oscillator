import copy
import json
import tempfile
import unittest
from pathlib import Path

from vcp_state import (
    classify_vcp_state,
    audit_vcp_state
)


def fixture():
    dates = [
        f'{i:03d}' for i in range(90)
    ]

    p = dict(
        window_start=dates[0],
        as_of=dates[-1],
        legs=[
            dict(
                high=100.,
                low=92.,
                confirmed_at='083'
            )
        ],
        last_low_age=9,
        quality_pass=True,
        quality_flags={'tight': True}
    )

    rows = [
        [d,98,99,97,98,100]
        for d in dates
    ]

    return p, rows


class VCPStateTests(unittest.TestCase):

    def test_ready(self):
        p,r=fixture()

        x=classify_vcp_state(p,r)

        self.assertEqual(
            x['status'],'READY'
        )

        self.assertIsNone(x['event_date'])

        r[-1][4]=94

        self.assertEqual(
            classify_vcp_state(p,r)['status'],
            'TIGHT'
        )

    def test_quality_and_stale(self):
        p,r=fixture()

        p['quality_pass']=False
        p['quality_flags']['tight']=False

        self.assertEqual(
            classify_vcp_state(p,r)['status'],
            'FORMING'
        )

        p['last_low_age']=30

        self.assertEqual(
            classify_vcp_state(p,r)['status'],
            'STALE'
        )

    def test_breakout_volume(self):
        p,r=fixture()

        r[-1][4:6]=[101,150]

        x=classify_vcp_state(p,r)

        self.assertEqual(
            x['status'],'BREAKOUT_CONFIRMED'
        )

        self.assertEqual(
            x['event_volume_ratio'],1.5
        )

        self.assertEqual(x['event_age'],0)

        r[-1][5]=149

        self.assertEqual(
            classify_vcp_state(p,r)['status'],
            'BREAKOUT_UNCONFIRMED'
        )

    def test_preconfirmed(self):
        p,r=fixture()

        r[82][4]=101

        for row in r[83:]:
            row[4]=102

        x=classify_vcp_state(p,r)

        self.assertEqual(
            x['event_type'],'already_above'
        )

        self.assertEqual(
            x['event_date'],'083'
        )

        self.assertIsNone(
            x['volume_confirmed']
        )

        self.assertEqual(
            x['status'],'HOLDING'
        )

    def test_retest_and_extended(self):
        p,r=fixture()

        r[84][4:6]=[102,200]

        x=classify_vcp_state(p,r)

        self.assertEqual(
            x['status'],'RETEST'
        )

        self.assertEqual(
            x['event_date'],'084'
        )

        r[-1][4]=106

        self.assertEqual(
            classify_vcp_state(p,r)['status'],
            'EXTENDED'
        )

    def test_failure_persists(self):
        p,r=fixture()

        r[84][4:6]=[102,200]
        r[85][4]=95
        r[-1][4]=110

        x=classify_vcp_state(p,r)

        self.assertEqual(
            x['status'],'FAILED_BREAKOUT'
        )

        self.assertEqual(
            x['failure_date'],'085'
        )

    def test_broken_base(self):
        p,r=fixture()

        r[84][4]=91
        r[-1][4]=110

        x=classify_vcp_state(p,r)

        self.assertEqual(
            x['status'],'BROKEN_BASE'
        )

        self.assertIsNone(
            x['event_date']
        )

    def test_unknown_volume(self):
        p,r=fixture()

        for row in r[-21:-1]:
            row[5]=0

        r[-1][4:6]=[101,200]

        x=classify_vcp_state(p,r)

        self.assertEqual(
            x['status'],
            'BREAKOUT_UNCONFIRMED'
        )

        self.assertIsNone(
            x['volume_confirmed']
        )

    def test_no_pattern_and_bad_dates(self):
        p,r=fixture()

        self.assertIsNone(
            classify_vcp_state(None,[])
        )

        with self.assertRaises(ValueError):
            classify_vcp_state(p,r[1:])

        r[2][0]=r[1][0]

        with self.assertRaises(ValueError):
            classify_vcp_state(p,r)

    def test_audit(self):
        p,r=fixture()

        d={
            'history':[
                {'date':row[0]} for row in r
            ],
            'stocks':[
                {
                    'key':'KOSDAQ:A',
                    'close':98,
                    'vcp_v2':p,
                    'vcp_state':
                        classify_vcp_state(p,r)
                },
                {
                    'key':'B',
                    'vcp_v2':None,
                    'vcp_state':None
                }
            ]
        }

        with tempfile.TemporaryDirectory() as t:
            root=Path(t)

            (root/'KOSDAQ_A.json').write_text(
                json.dumps(r)
            )

            self.assertEqual(
                audit_vcp_state(d,root),[]
            )

            bad=copy.deepcopy(d)

            bad['stocks'][0]['vcp_state']['status']='EXTENDED'

            self.assertTrue(
                audit_vcp_state(bad,root)
            )

            bad=copy.deepcopy(d)

            del bad['stocks'][1]['vcp_state']

            self.assertTrue(
                audit_vcp_state(bad,root)
            )


if __name__=='__main__':
    unittest.main()
