import datetime as dt
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/v2'
KST = dt.timezone(dt.timedelta(hours=9))
HISTORY_START = dt.date(2023, 8, 23)
CUTOFF = dt.time(22, 17)


def parse_day(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{8}', value):
        raise ValueError('Invalid calendar date')

    return dt.datetime.strptime(value, '%Y%m%d').date()


def main(now=None):
    now = now or dt.datetime.now(KST)

    raw = json.loads(
        (DATA / 'holidays.json').read_text(encoding='utf-8')
    )

    if not isinstance(raw, list):
        raise ValueError('holidays.json must be a list')

    holidays = {parse_day(s) for s in raw}

    if len(holidays) != len(raw):
        raise ValueError('Duplicate holiday dates')

    saved = {
        parse_day(p.name[:-7])
        for p in (DATA / 'days').glob('*.csv.gz')
    }

    if not saved:
        raise RuntimeError('No stock snapshots found')

    conflicts = sorted(
        d for d in saved
        if d in holidays
        or d.weekday() >= 5
        or d > now.date()
    )

    if conflicts:
        raise RuntimeError(
            f'Calendar conflicts: {conflicts}'
        )

    end = now.date()

    if now.time() < CUTOFF:
        end -= dt.timedelta(days=1)

    expected = set()
    day = HISTORY_START

    while day <= end:
        if day.weekday() < 5 and day not in holidays:
            expected.add(day)

        day += dt.timedelta(days=1)

    missing = sorted(expected - saved)

    print('Calendar expected sessions:', len(expected))
    print('Calendar available sessions:', len(expected & saved))
    print('Calendar missing sessions:', len(missing))
    print('Calendar conflicts: 0')

    pending_path = DATA / 'pending_dates.json'

    pending = json.loads(
        pending_path.read_text(encoding='utf-8')
    ) if pending_path.exists() else {}

    for day in missing:
        key = day.strftime('%Y%m%d')

        status = pending.get(key, {}).get(
            'status', 'not_attempted'
        )

        print(
            f'::warning::Missing session {key}: {status}'
        )

    if not any(d.year == now.year + 1 for d in holidays):
        print(
            '::warning::Next-year holiday calendar not registered'
        )

    print('Calendar audit:', 'WARN' if missing else 'PASS')


if __name__ == '__main__':
    main()
