from collections import defaultdict
from math import isfinite
import numpy as np

METRICS = (
    'price_high_52w',
    'rs_line_high_52w',
    'rs90',
    'rs80',
    'above_ma50',
    'above_ma200'
)


def number(x):
    return type(x) in (int, float) and isfinite(x)


def eligible(s):
    return (
        s['active']
        and s['kind'].startswith('보통주')
        and s['sector'] != '미분류'
    )


def build_breadth_flags(stocks, adj, unknown):
    keys = [
        s['key'] for s in stocks
        if eligible(s)
    ]

    out = {
        s['key']: dict.fromkeys(METRICS)
        for s in stocks
    }

    if not keys:
        return out

    prices = adj.loc[:, keys].iloc[-253:]
    bad = unknown.loc[prices.index, keys]

    for w, metric in (
        (253, 'price_high_52w'),
        (50, 'above_ma50'),
        (200, 'above_ma200')
    ):
        if len(prices) < w:
            continue

        tail = prices.iloc[-w:]

        valid = (
            (np.isfinite(tail) & tail.gt(0)).all()
            & ~bad.iloc[-w:].fillna(True).any()
        )

        last = tail.iloc[-1]

        if w == 253:
            hit = (
                last / tail.iloc[:-1].max() - 1
            ) * 100 > 1e-8
        else:
            hit = last > tail.mean()

        for k in valid.index[valid]:
            out[k][metric] = bool(hit[k])

    for s in stocks:
        if not eligible(s):
            continue

        flags = out[s['key']]

        line = s.get('rs_line_high_52w')

        if type(line) is bool:
            flags['rs_line_high_52w'] = line

        rs = s.get('rs')

        if number(rs):
            flags['rs90'] = rs >= 90
            flags['rs80'] = rs >= 80

    return out


def build_sector_breadth(stocks):
    groups = defaultdict(list)

    for s in stocks:
        if s['sector'] != '미분류':
            rows = groups[s['sector']]

            if eligible(s):
                rows.append(s)

    result = {}

    for sector, rows in groups.items():
        n = len(rows)
        metrics = {}

        for metric in METRICS:
            vals = [
                s.get('breadth_flags', {}).get(metric)
                for s in rows
            ]

            valid = sum(
                type(x) is bool for x in vals
            )

            hits = sum(x is True for x in vals)

            coverage = valid / n if n else None

            metrics[metric] = {
                'hits': hits,
                'valid': valid,

                'coverage_pct': (
                    round(100 * coverage, 2)
                    if n else None
                ),

                'pct': (
                    round(100 * hits / valid, 2)
                    if valid >= 5 and coverage >= 0.8
                    else None
                )
            }

        result[sector] = {
            'active_count': n,
            'metrics': metrics,

            'vcp_ready_count': sum(
                (s.get('vcp_state') or {}).get(
                    'status'
                ) == 'READY'
                for s in rows
            )
        }

    return result


def audit_sector_breadth(d):
    errors = []

    for s in d['stocks']:
        f = s.get('breadth_flags')

        if (
            not isinstance(f, dict)
            or set(f) != set(METRICS)
            or any(
                x is not None and type(x) is not bool
                for x in f.values()
            )
        ):
            errors.append(
                f'Breadth flags invalid: {s["key"]}'
            )
            continue

        if not eligible(s):
            if any(x is not None for x in f.values()):
                errors.append(
                    f'Breadth ineligible: {s["key"]}'
                )
            continue

        rs = s.get('rs')

        for m, threshold in (
            ('rs80', 80),
            ('rs90', 90)
        ):
            if f[m] != (
                rs >= threshold if number(rs) else None
            ):
                errors.append(
                    f'Breadth {m} mismatch: {s["key"]}'
                )

        if (
            f['rs_line_high_52w']
            != s.get('rs_line_high_52w')
        ):
            errors.append(
                f'Breadth RS Line mismatch: {s["key"]}'
            )

    if errors:
        return errors

    expected = build_sector_breadth(d['stocks'])
    sectors = d['sectors']

    if (
        len(sectors) != len(expected)
        or {g['sector'] for g in sectors}
        != set(expected)
    ):
        return ['Breadth group set mismatch']

    return [
        f'Breadth mismatch: {g["sector"]}'
        for g in sectors

        if g.get('breadth') != expected[g['sector']]

        or g.get('active_count')
        != expected[g['sector']]['active_count']
    ]
