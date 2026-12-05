import csv
import gzip
import io
import math
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAYS = ROOT / 'data/v2/days'
MARKETS = ('KOSPI', 'KOSDAQ')

REQUIRED = {
    'key', 'market', 'code',
    'close', 'open', 'high', 'low',
    'volume', 'value'
}


def git(*args):
    return subprocess.check_output(
        ['git', *args], cwd=ROOT
    )


def number(row, field, optional=False):
    raw = row[field]

    if optional and raw == '':
        return None

    x = float(raw)

    if not math.isfinite(x) or x < 0:
        raise ValueError(f'invalid {field}')

    return x


def inspect(stream, label, prices=True):
    reader = csv.DictReader(stream)

    if not REQUIRED.issubset(reader.fieldnames or []):
        raise ValueError(f'{label}: missing CSV columns')

    counts = Counter()
    seen = set()
    active = inactive = 0

    for row in reader:
        try:
            if None in row or any(
                row[f] is None for f in REQUIRED
            ):
                raise ValueError('malformed CSV row')

            market = row['market']
            code = row['code']
            key = row['key']

            if (
                market not in MARKETS
                or not re.fullmatch(r'[0-9A-Z]{6}', code)
                or key != f'{market}:{code}'
                or key in seen
            ):
                raise ValueError(
                    'invalid or duplicate stock key'
                )

            seen.add(key)
            counts[market] += 1

            if not prices:
                continue

            volume = number(row, 'volume')
            value = number(row, 'value')

            # No-trade stocks can have zero OHLC values.
            if volume == 0:
                inactive += 1

                for f in ('open', 'high', 'low', 'close'):
                    number(row, f, optional=True)

                if value != 0:
                    raise ValueError(
                        'zero volume with positive turnover'
                    )

                continue

            active += 1

            o, h, l, c = (
                number(row, f)
                for f in ('open', 'high', 'low', 'close')
            )

            if min(o, h, l, c) <= 0 or value <= 0:
                raise ValueError(
                    'nonpositive active price or turnover'
                )

            if h < max(o, l, c) or l > min(o, h, c):
                raise ValueError('OHLC range mismatch')

        except (ValueError, TypeError) as e:
            raise ValueError(
                f'{label} {row.get("key", "?")}: {e}'
            ) from None

    for market in MARKETS:
        if counts[market] < 500:
            raise ValueError(
                f'{label}: insufficient {market} coverage'
            )

    if prices:
        print(
            f'Snapshot {label}: {sum(counts.values())} rows, '
            f'active={active}, inactive={inactive}',
            flush=True
        )

    return counts


def coverage(current, reference, label):
    for market in MARKETS:
        if current[market] < reference[market] * 0.95:
            raise ValueError(
                f'{label}: {market} coverage below 95%'
            )


def read_file(path, prices=True):
    with gzip.open(
        path, 'rt', encoding='utf-8', newline=''
    ) as f:
        return inspect(f, path.name, prices)


def main():
    files = sorted(DAYS.glob('*.csv.gz'))

    if not files:
        raise RuntimeError('No stock snapshots')

    changed = git(
        'diff', '--name-only', '--no-renames', '-z',
        'HEAD', '--', 'data/v2/days'
    )

    untracked = git(
        'ls-files', '--others', '--exclude-standard',
        '-z', '--', 'data/v2/days'
    )

    names = set(
        (changed + untracked).decode('utf-8').split('\0')
    )

    targets = {
        ROOT / n for n in names
        if re.fullmatch(
            r'data/v2/days/\d{8}\.csv\.gz', n
        )
    }

    # Always validate the latest snapshot.
    targets.add(files[-1])

    print(
        'Stock snapshots to validate:',
        len(targets),
        flush=True
    )

    for path in sorted(targets):
        if not path.is_file() or path.is_symlink():
            raise RuntimeError(
                f'Missing or unsafe snapshot: {path.name}'
            )

        current = read_file(path)

        # Compare coverage with the previous saved session.
        older = [
            p for p in files
            if p.name < path.name
        ]

        if older:
            previous = read_file(
                older[-1], prices=False
            )

            coverage(
                current,
                previous,
                path.name + ' vs previous'
            )

        # Protect already committed same-day snapshots.
        rel = path.relative_to(ROOT).as_posix()

        if git(
            'ls-tree', '--name-only',
            'HEAD', '--', rel
        ).strip():

            raw = gzip.decompress(
                git('show', 'HEAD:' + rel)
            )

            old = inspect(
                io.StringIO(raw.decode('utf-8')),
                rel,
                False
            )

            coverage(
                current,
                old,
                path.name + ' vs committed'
            )

    print('Stock snapshot validation: PASS', flush=True)


if __name__ == '__main__':
    main()
