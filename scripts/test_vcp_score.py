import copy
import unittest
from vcp_score import build_vcp_score, audit_vcp_score


def fixture():
    p = dict(
        legs=[
            {'depth':24},
            {'depth':12},
            {'depth':6}
        ],
        dry_ratio=.4,
        leg_volume_ratio=.4,
        zero_volume20=0,
        avg_value20_eok=10
    )

    s = dict(status='READY',distance_pct=-2)

    return p,s


class VCPScoreTests(unittest.TestCase):

    def test_total(self):
        p,s=fixture()
        x=build_vcp_score(p,s,99)

        self.assertEqual(
            x['parts'],
            dict(
                structure=26.7,
                tight=16.5,
                volume=20.,
                proximity=12.,
                strength=10.,
                liquidity=5.
            )
        )

        self.assertEqual(x['total'],90.2)

    def test_missing(self):
        self.assertIsNone(
            build_vcp_score(None,None,None)
        )

        p,s=fixture()

        with self.assertRaises(ValueError):
            build_vcp_score(p,None,90)

        with self.assertRaises(ValueError):
            build_vcp_score(p,s,None)

    def test_volume_and_liquidity(self):
        p,s=fixture()

        p.update(
            dry_ratio=None,
            leg_volume_ratio=1.2,
            zero_volume20=1
        )

        x=build_vcp_score(p,s,90)

        self.assertEqual(x['parts']['volume'],0)
        self.assertEqual(x['parts']['liquidity'],0)

    def test_distance(self):
        p,s=fixture()

        for gap in (-10,10,100):
            s['distance_pct']=gap

            self.assertEqual(
                build_vcp_score(p,s,90)
                    ['parts']['proximity'],
                0
            )

        s.update(
            status='FAILED_BREAKOUT',
            distance_pct=0
        )

        self.assertEqual(
            build_vcp_score(p,s,90)
                ['parts']['proximity'],
            0
        )

    def test_bounds(self):
        p,s=fixture()

        p['legs']=[
            {'depth':48},
            {'depth':24},
            {'depth':12},
            {'depth':3}
        ]

        s['distance_pct']=0

        self.assertEqual(
            build_vcp_score(p,s,99)['total'],
            100
        )

    def test_audit(self):
        p,s=fixture()

        d={
            'stocks':[
                dict(
                    key='A',
                    vcp_v2=p,
                    vcp_state=s,
                    rs=99,
                    vcp_score=build_vcp_score(p,s,99)
                ),
                dict(
                    key='B',
                    vcp_v2=None,
                    vcp_state=None,
                    rs=None,
                    vcp_score=None
                )
            ]
        }

        self.assertEqual(audit_vcp_score(d),[])

        bad=copy.deepcopy(d)

        bad['stocks'][0]['vcp_score']['total']=1

        self.assertTrue(audit_vcp_score(bad))

        del bad['stocks'][1]['vcp_score']

        self.assertEqual(
            len(audit_vcp_score(bad)),2
        )


if __name__=='__main__':
    unittest.main()
