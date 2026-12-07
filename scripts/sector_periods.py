from collections import defaultdict
from statistics import mean
from math import isfinite

PERIODS = ('1m', '3m', '6m', '12m')
MIN_COUNT = 5
MIN_COVERAGE = 0.8


def number(x):
    return type(x) in (int, float) and isfinite(x)


def build_sector_periods(stocks):
    groups = defaultdict(list)

    for s in stocks:
        if s['sector'] == '미분류':
            continue

        rows = groups[s['sector']]

        if s['active'] and s['kind'].startswith('보통주'):
            rows.append(s)

    out = {}

    for sector, rows in sorted(groups.items()):
        n = len(rows)
        periods = {}

        for p in PERIODS:
            valid = [
                s for s in rows
                if number(s.get('rs_return_' + p))
                and number(s.get('rs_' + p))
            ]

            k = len(valid)
            coverage = k/n if n else 0

            periods[p] = {
                'count': k,
                'coverage_pct': 100*coverage if n else None,
                'return_pct': (
                    100*mean(
                        s['rs_return_'+p] for s in valid
                    ) if k else None
                ),
                'mean_stock_rs': (
                    mean(
                        s['rs_'+p] for s in valid
                    ) if k else None
                ),
                'eligible': (
                    k >= MIN_COUNT
                    and coverage >= MIN_COVERAGE
                ),
                'rs': None
            }

        out[sector] = {
            'active_count': n,
            'periods': periods
        }

    for p in PERIODS:
        ranked = sorted(
            (x['periods'][p]['return_pct'], sec)
            for sec, x in out.items()
            if x['periods'][p]['eligible']
        )

        n = len(ranked)
        i = 0

        while i < n:
            j = i + 1

            while (
                j < n
                and ranked[j][0] == ranked[i][0]
            ):
                j += 1

            rs = (
                50 if n == 1
                else round(
                    1+98*((i+j-1)/2)/(n-1)
                )
            )

            for _, sec in ranked[i:j]:
                out[sec]['periods'][p]['rs'] = rs

            i = j

    return out


def audit_sector_periods(d):
    expected = build_sector_periods(d['stocks'])
    rows = d['sectors']

    if (
        len(rows) != len(expected)
        or {s['sector'] for s in rows} != set(expected)
    ):
        return ['Sector period group set mismatch']

    return [
        f'Sector period mismatch: {s["sector"]}'
        for s in rows
        if any(
            s.get(k) != v
            for k,v in expected[s['sector']].items()
        )
    ]
