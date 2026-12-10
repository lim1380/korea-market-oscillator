"""Export a compact, source-labelled group history for static Pages."""
import argparse
import gzip
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

from group_history import canonical, digest, date, payload

DATASET = 'cbb4a538ec4978d363100420'
BASE_COUNT = 802

REBUILT = (
    'reconstructed_current_mapping_not_point_in_time'
)

OBSERVED = (
    'observed_dashboard_not_historical_point_in_time'
)

SCOPES = (
    'active', 'core', 'supply', 'rd', 'all'
)

PERIODS = (
    '1m', '3m', '6m', '12m'
)

BREADTH = (
    ('rs80', 'RS ≥ 80'),
    ('rs90', 'RS ≥ 90'),
    ('price_high_52w', '52주 신고가'),
    ('rs_line_high_52w', 'RS Line 신고가'),
    ('above_ma50', 'MA50 상회'),
    ('above_ma200', 'MA200 상회'),
    ('vcp_ready', 'VCP READY 확산도')
)

METRICS = (
    [
        (f'rs_{p}', f'RS {p.upper()}', '점', True)
        for p in PERIODS
    ]
    + [
        (
            f'rs_{p}_d{lag}',
            f'RS {p.upper()} Δ{lag}일',
            'p',
            False
        )
        for p in PERIODS
        for lag in ('5', '21')
    ]
    + [
        ('value', '당일 거래대금', '억', False),
        ('share', '당일 거래대금 비중', '%', False),
        ('share5', '최근 5일 거래대금 비중', '%', False),
        ('ratio', '5일/직전20일 거래대금', '배', False),
        ('share_delta', '거래대금 비중 변화', '%p', False)
    ]
    + [
        (k, label, '%', True)
        for k, label in BREADTH
    ]
    + [
        ('active_count', '거래 가능 종목 수', '개', False),
        ('vcp_count', 'VCP READY 종목 수', '개', False)
    ]
)


def load(p):

    return json.loads(p.read_bytes())


def num(v):

    if (
        isinstance(v, (int, float))
        and not isinstance(v, bool)
    ):
        if math.isfinite(v):
            return v

    return None


def metric_row(g):

    periods = g.get('periods', {})
    rot = g.get('rotation', {})
    t = g.get('turnover', {})
    b = g.get('breadth', {})

    vcp = b.get('vcp_ready_count')

    if (
        not g.get('active_count')
        or b.get('vcp_ready_valid') == 0
    ):
        vcp = None

    values = (
        [
            periods.get(p, {}).get('rs')
            for p in PERIODS
        ]
        + [
            rot.get(lag, {}).get('delta', {}).get(p)
            for p in PERIODS
            for lag in ('5', '21')
        ]
        + [
            t.get('today', {}).get('value_eok'),
            t.get('today', {}).get('share_pct'),
            t.get('recent5', {}).get('share_pct'),
            t.get('ratio_5_20'),
            t.get('share_delta_pp')
        ]
        + [
            b.get('metrics', {}).get(k, {}).get('pct')
            for k, _ in BREADTH
        ]
        + [
            g.get('active_count'),
            vcp
        ]
    )

    return [num(v) for v in values]


def read_day(path, day, basis):

    x = json.loads(
        gzip.decompress(path.read_bytes())
    )

    d = x['data']

    if (
        digest(canonical(d)) != x['content_sha256']
        or d['market_date'] != day
        or d['basis'] != basis
    ):
        raise ValueError(
            'Invalid history file: ' + str(path)
        )

    if (
        basis == REBUILT
        and d['dataset'] != DATASET
    ):
        raise ValueError(
            'Rebuilt dataset mismatch'
        )

    return d


def calendar(first, last, holidays):

    d = datetime.strptime(
        first, '%Y%m%d'
    ).date()

    end = datetime.strptime(
        last, '%Y%m%d'
    ).date()

    days = []

    while d <= end:

        s = d.strftime('%Y%m%d')

        if d.weekday() < 5 and s not in holidays:
            days.append(s)

        d += timedelta(days=1)

    return days


def export(
    rebuilt,
    observed,
    dashboard,
    holidays,
    out
):

    root = rebuilt / 'datasets' / DATASET

    m = load(root / 'manifest.json')

    base = m['dates']

    if (
        digest(canonical(m))[:24] != DATASET
        or m['basis'] != REBUILT
        or len(base) != BASE_COUNT
        or base != sorted(set(base))
    ):
        raise ValueError(
            'Invalid reconstruction manifest'
        )

    if {
        p.name
        for p in (root/'days').glob('*.json.gz')
    } != {
        d+'.json.gz'
        for d in base
    }:
        raise ValueError(
            'Incomplete reconstruction dataset'
        )

    current = payload(
        load(dashboard)
    )

    last = date(
        current['market_date']
    )

    if last < base[-1]:
        raise ValueError(
            'Dashboard older than reconstruction baseline'
        )

    # Original 802 dates are frozen.
    # Extend only after the baseline.

    next_day = (
        datetime.strptime(base[-1], '%Y%m%d')
        + timedelta(days=1)
    ).strftime('%Y%m%d')

    dates = base + calendar(
        next_day,
        last,
        set(load(holidays))
    )

    if dates[-1] != last:
        raise ValueError(
            'Current date absent from calendar'
        )

    obs = {
        date(p.name[:-8]): p
        for p in (observed/'days').glob('*.json.gz')
    }

    if set(obs) - set(dates):

        # Never publish future observations.

        if any(
            d <= last
            for d in set(obs)-set(dates)
        ):
            raise ValueError(
                'Observation outside calendar'
            )

    groups = {}
    sources = []
    theme_dates = []

    for i, day in enumerate(dates):

        # Verify reconstructed input even when
        # an actual observation supersedes it.

        d = (
            read_day(
                root/'days'/(day+'.json.gz'),
                day,
                REBUILT
            )
            if day in base
            else None
        )

        source = 'R' if d is not None else 'M'

        if day in obs:

            d = read_day(
                obs[day],
                day,
                OBSERVED
            )

            source = 'O'

        elif day == last:

            d = current
            source = 'C'

        sources.append(source)

        if d is None:

            theme_dates.append(None)
            continue

        if source == 'R':

            scopes = d['themes']

            theme_dates.append(
                d['theme_snapshot_date']
            )

        else:

            scopes = (
                d['themes'].get('scopes') or {}
            )

            theme_dates.append(
                d['themes'].get('theme_date')
            )

        buckets = [
            ('sector', d['sectors'])
        ] + [
            (s, scopes.get(s, []))
            for s in SCOPES
        ]

        seen = set()

        for scope, items in buckets:

            for g in items:

                key = (
                    g['sector']
                    if scope == 'sector'
                    else g['theme_id']
                )

                name = (
                    g['sector']
                    if scope == 'sector'
                    else g['theme_name']
                )

                ident = (scope, key)

                if ident in seen:
                    raise ValueError(
                        'Duplicate group: '+repr(ident)
                    )

                seen.add(ident)

                v = groups.setdefault(
                    ident,
                    {
                        'name': name,
                        'rows': [None]*len(dates)
                    }
                )

                v['name'] = name
                v['rows'][i] = metric_row(g)

    out.mkdir(
        parents=True,
        exist_ok=False
    )

    listing = []

    for (scope, key), g in sorted(groups.items()):

        ident = digest(
            canonical([scope, key])
        )[:20]

        content = canonical({
            'id': ident,
            'rows': g['rows']
        })

        file = (
            ident
            + '-'
            + digest(content)[:16]
            + '.json'
        )

        (out/file).write_bytes(content)

        listing.append({
            'id': ident,
            'scope': scope,
            'key': key,
            'name': g['name'],
            'file': file
        })

    index = {
        'schema_version': 1,
        'dataset': DATASET,
        'dates': dates,
        'sources': sources,
        'theme_dates': theme_dates,
        'metrics': METRICS,
        'groups': listing,
        'market_date': last
    }

    (out/'index.json').write_bytes(
        canonical(index)
    )

    print(
        'Group history web export: PASS',
        len(dates),
        'days',
        len(listing),
        'groups'
    )

    print(
        'History sources:',
        {
            k: sources.count(k)
            for k in 'ROMC'
        }
    )

    return index


if __name__ == '__main__':

    p = argparse.ArgumentParser()

    for k in (
        'rebuilt',
        'observed',
        'dashboard',
        'holidays',
        'out'
    ):
        p.add_argument(
            '--'+k,
            type=Path,
            required=True
        )

    a = p.parse_args()

    export(
        a.rebuilt,
        a.observed,
        a.dashboard,
        a.holidays,
        a.out
    )
