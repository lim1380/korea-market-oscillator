import copy
import unittest
import numpy as np

from vcp_v2 import (
    detect_vcp_v2,
    audit_vcp_v2,
    pivots
)


def fixture():
    dates = [
        f'{i:03d}' for i in range(90)
    ]

    xp = [
        0,10,22,35,43,
        55,63,75,80,89
    ]

    yp = [
        80,120,90,118,100,
        117,110,116,113,116
    ]

    c = np.interp(
        np.arange(90),xp,yp
    )

    h,l = c+.1,c-.1

    v = np.r_[
        np.full(50,1000.),
        np.full(30,700.),
        np.full(10,400.)
    ]

    t = np.full(90,2e8)

    return dates,h,l,v,t


class VCPV2Tests(unittest.TestCase):

    def test_structure(self):
        x = detect_vcp_v2(*fixture())

        self.assertEqual(x['count'],4)
        self.assertTrue(x['quality_pass'])

        self.assertEqual(
            x['legs'][-1]['confirmed_at'],'083'
        )

        self.assertAlmostEqual(
            x['dry_ratio'],400/775
        )

    def test_flat(self):
        d,h,l,v,t = fixture()

        self.assertIsNone(
            detect_vcp_v2(
                d,np.ones(90),np.ones(90),v,t
            )
        )

    def test_short_history(self):
        self.assertIsNone(
            detect_vcp_v2(
                *(x[:-1] for x in fixture())
            )
        )

    def test_missing(self):
        d,h,l,v,t = fixture()
        h[20] = np.nan

        self.assertIsNone(
            detect_vcp_v2(d,h,l,v,t)
        )

    def test_no_lookahead(self):
        h = np.array([1,2,3,4,3,2,1.])
        l = h-.1

        self.assertFalse(
            pivots(h[:-1],l[:-1])
        )

        self.assertEqual(
            pivots(h,l),[('H',3,4.)]
        )

    def test_no_weak_contraction(self):
        d,h,l,v,t = fixture()

        c = np.interp(
            np.arange(90),
            [0,10,22,35,43,89],
            [80,120,96,125,101.5,124]
        )

        self.assertIsNone(
            detect_vcp_v2(d,c+.1,c-.1,v,t)
        )

    def test_falling_low(self):
        d,h,l,v,t = fixture()

        c = np.interp(
            np.arange(90),
            [0,10,22,35,43,89],
            [80,120,90,100,85,98]
        )

        self.assertIsNone(
            detect_vcp_v2(d,c+.1,c-.1,v,t)
        )

    def test_quality_not_structure(self):
        d,h,l,v,t = fixture()

        v[:] = 1000
        t[:] = 5e7

        x = detect_vcp_v2(d,h,l,v,t)

        self.assertEqual(x['count'],4)

        self.assertFalse(
            x['quality_flags']['dry']
        )

        self.assertFalse(
            x['quality_flags']['liquidity']
        )

        self.assertFalse(x['quality_pass'])

    def test_zero_volume(self):
        d,h,l,v,t = fixture()

        v[-2] = 0

        x = detect_vcp_v2(d,h,l,v,t)

        self.assertEqual(
            x['zero_volume20'],1
        )

        self.assertFalse(
            x['quality_flags']['liquidity']
        )

    def test_no_skipping_weak_leg(self):
        d,h,l,v,t = fixture()

        c = np.interp(
            np.arange(90),
            [0,10,22,35,43,55,63,75,80,89],
            [80,120,90,118,100,116,115,117,110,116]
        )

        self.assertIsNone(
            detect_vcp_v2(d,c+.1,c-.1,v,t)
        )

    def test_final_depth(self):
        d,h,l,v,t = fixture()

        c = np.interp(
            np.arange(90),
            [0,10,22,55,70,89],
            [80,120,80,118,96,117]
        )

        x = detect_vcp_v2(
            d,c+.1,c-.1,v,t
        )

        self.assertEqual(x['count'],2)

        self.assertFalse(
            x['quality_flags']['tight']
        )

        self.assertFalse(x['quality_pass'])

    def test_stale(self):
        d,h,l,v,t = fixture()

        c = np.interp(
            np.arange(90),
            [0,10,22,35,43,89],
            [80,120,90,118,110,117]
        )

        x = detect_vcp_v2(
            d,c+.1,c-.1,v,t
        )

        self.assertFalse(
            x['quality_flags']['fresh']
        )

        self.assertFalse(x['quality_pass'])

    def test_audit(self):
        d,*_ = fixture()
        x = detect_vcp_v2(*fixture())

        payload = {
            'history': [
                {'date':day} for day in d
            ],
            'stocks': [
                {
                    'key':'A',
                    'passed':True,
                    'vcp_v2':x
                },
                {
                    'key':'B',
                    'passed':False,
                    'vcp_v2':None
                }
            ]
        }

        self.assertEqual(
            audit_vcp_v2(payload),[]
        )

        for field,value in [
            ('count',1),
            ('quality_pass',False),
            ('as_of','000')
        ]:
            bad = copy.deepcopy(payload)

            bad['stocks'][0]['vcp_v2'][field] = value

            self.assertTrue(
                audit_vcp_v2(bad)
            )

        bad = copy.deepcopy(payload)

        bad['stocks'][0]['vcp_v2']['legs'][0]['depth'] = 0

        self.assertTrue(
            audit_vcp_v2(bad)
        )


if __name__=='__main__':
    unittest.main()
