import unittest
import numpy as np

from test_backtest_quality import fixture, arrays
from vcp_backtest import prepare, ranks_at, outcome


class PITTests(unittest.TestCase):

    def event(self, shares):

        _, raw = fixture()

        raw["change"].iloc[260, 1] = 50

        raw["shares"].iloc[260:, 1] *= shares

        a = prepare(raw)

        return arrays(raw), a

    def test_inverse(self):

        raw, a = self.event(2)

        self.assertTrue(
            a["known"][260, 1]
        )

        self.assertFalse(
            a["unknown"][260, 1]
        )

        self.assertAlmostEqual(
            a["F"][260, 1], 0.5
        )

    def test_mixed_and_ref_only(self):

        for shares in (1.5, 1):

            raw, a = self.event(shares)

            self.assertFalse(
                a["known"][260, 1]
            )

            self.assertTrue(
                a["unknown"][260, 1]
            )

            self.assertEqual(
                a["F"][260, 1], 1
            )

    def test_rs_window(self):

        raw, a = self.event(1.5)

        self.assertTrue(
            np.isfinite(
                ranks_at(259, raw, a)[1]
            )
        )

        for i in (260, 512):

            self.assertTrue(
                np.isnan(
                    ranks_at(i, raw, a)[1]
                )
            )

        self.assertTrue(
            np.isfinite(
                ranks_at(513, raw, a)[1]
            )
        )

    def test_holding_path(self):

        for shares in (1, 1.5, 2):

            raw, a = self.event(shares)

            for i in (255, 259):

                result = outcome(
                    i, 1, 5, raw, a
                )

                self.assertEqual(
                    result["status"],
                    "corporate_action"
                )

                self.assertIsNone(
                    result["return_pct"]
                )

            self.assertEqual(
                outcome(
                    254, 1, 5, raw, a
                )["status"],
                "ok"
            )

    def test_missing_reference(self):

        _, raw = fixture()

        raw["change"].iloc[260, 1] = np.nan

        for field in (
            "open",
            "high",
            "low",
            "close"
        ):

            raw[field].iloc[260:, 1] *= 1.5

        a = prepare(raw)

        self.assertTrue(
            a["unknown"][260, 1]
        )

        self.assertEqual(
            a["F"][260, 1], 1
        )
