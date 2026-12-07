import copy
import unittest

from sector_periods import (
    build_sector_periods,
    audit_sector_periods,
    PERIODS
)


def stock(sector, r=.1, active=True, kind='보통주'):
    s = dict(
        sector=sector,
        active=active,
        kind=kind
    )

    for p in PERIODS:
        s['rs_return_'+p] = r
        s['rs_'+p] = 75 if r is not None else None

    return s


class SectorPeriodTests(unittest.TestCase):

    def test_rank_and_return(self):
        rows = (
            [stock('A', .1)]*5
            + [stock('B', .2)]*5
        )

        x = build_sector_periods(rows)

        self.assertEqual(
            x['A']['periods']['1m']['rs'], 1
        )

        self.assertEqual(
            x['B']['periods']['1m']['rs'], 99
        )

        self.assertAlmostEqual(
            x['B']['periods']['1m']['return_pct'], 20
        )

        self.assertEqual(
            x['B']['periods']['1m']['mean_stock_rs'], 75
        )

    def test_ties_and_single(self):
        x = build_sector_periods(
            [stock('A')]*5 + [stock('B')]*5
        )

        self.assertEqual(
            x['A']['periods']['1m']['rs'], 50
        )

        self.assertEqual(
            x['B']['periods']['1m']['rs'], 50
        )

        x = build_sector_periods([stock('A')]*5)

        self.assertEqual(
            x['A']['periods']['1m']['rs'], 50
        )

    def test_small_and_coverage(self):
        x = build_sector_periods(
            [stock('A')]*4
            + [stock('B')]*5
            + [stock('B',None)]*2
        )

        self.assertIsNone(
            x['A']['periods']['1m']['rs']
        )

        self.assertIsNone(
            x['B']['periods']['1m']['rs']
        )

        self.assertEqual(
            x['B']['periods']['1m']['count'], 5
        )

        x = build_sector_periods(
            [stock('A')]*8
            + [stock('A',None)]*2
        )

        self.assertTrue(
            x['A']['periods']['1m']['eligible']
        )

    def test_exclusions(self):
        x = build_sector_periods(
            [stock('미분류')]*5
            + [
                stock('A',active=False),
                stock('A',kind='우선주')
            ]
        )

        self.assertNotIn('미분류',x)

        self.assertEqual(
            x['A']['active_count'],0
        )

        self.assertIsNone(
            x['A']['periods']['1m']['coverage_pct']
        )

    def test_period_specific(self):
        rows = [stock('A') for _ in range(5)]

        for s in rows:
            s['rs_return_12m'] = None
            s['rs_12m'] = None

        x = build_sector_periods(rows)['A']['periods']

        self.assertEqual(x['1m']['rs'],50)
        self.assertIsNone(x['12m']['rs'])

    def test_audit(self):
        rows = [stock('A')]*5
        x = build_sector_periods(rows)

        d = {
            'stocks':rows,
            'sectors':[dict(sector='A',**x['A'])]
        }

        self.assertEqual(audit_sector_periods(d),[])

        bad = copy.deepcopy(d)

        bad['sectors'][0]['periods']['1m']['rs'] = 99

        self.assertTrue(audit_sector_periods(bad))

        bad['sectors'] = []

        self.assertTrue(audit_sector_periods(bad))


if __name__ == '__main__':
    unittest.main()
