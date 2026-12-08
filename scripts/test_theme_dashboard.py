import tempfile
import unittest

from pathlib import Path

from theme_dashboard import (
    FILES,
    snapshot_signature,
    source,
    validate_dashboard_themes
)


class ThemeDashboardTests(unittest.TestCase):

    def test_missing(self):

        with tempfile.TemporaryDirectory() as tmp:

            p = Path(tmp)

            t, rows, names = source(
                p, '20261207'
            )

            self.assertEqual(
                t['status'],
                'unavailable'
            )

            self.assertEqual(
                (rows, names),
                ([], {})
            )

            validate_dashboard_themes(
                {
                    'date':'20261207',
                    'themes':t
                },
                p
            )

            with self.assertRaises(ValueError):

                validate_dashboard_themes(
                    {
                        'date':'20261207'
                    },
                    p
                )

    def test_partial(self):

        with tempfile.TemporaryDirectory() as tmp:

            p = Path(tmp)

            (p / FILES[0]).write_bytes(b'x')

            with self.assertRaises(ValueError):

                snapshot_signature(p)

    def test_fingerprint(self):

        with tempfile.TemporaryDirectory() as tmp:

            p = Path(tmp)

            for f in FILES:

                (p/f).write_bytes(
                    f.encode()
                )

            old = snapshot_signature(p)

            (p/'pending.json.gz').write_bytes(
                b'pending'
            )

            self.assertEqual(
                old,
                snapshot_signature(p)
            )

            for f in FILES:

                (p/f).write_bytes(
                    b'changed'
                )

                self.assertNotEqual(
                    old,
                    snapshot_signature(p)
                )

                (p/f).write_bytes(
                    f.encode()
                )

                self.assertEqual(
                    old,
                    snapshot_signature(p)
                )


if __name__ == '__main__':
    unittest.main()
