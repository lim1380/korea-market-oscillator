import math
import numpy as np
import pandas as pd

WINDOW = 253
EPS = 1e-8  # percentage points
FIELDS = (
    'rs_line', 'rs_line_prev_high', 'rs_line_price_prev_high',
    'rs_line_gap_52w', 'rs_line_price_gap_52w',
    'rs_line_high_52w', 'rs_line_leading'
)


def build_rs_line(adj, unknown, eligible, benchmark):
    keys = eligible.index
    out = {k: dict.fromkeys(FIELDS) for k in keys}

    if len(adj) < WINDOW:
        return out

    tail = adj.loc[:, keys].iloc[-WINDOW:]
    bad = unknown.loc[:, keys].iloc[-WINDOW:]

    base = pd.to_numeric(
        benchmark.reindex(tail.index), errors='coerce'
    )

    if not (np.isfinite(base) & (base > 0)).all():
        print('RS Line: benchmark history incomplete', flush=True)
        return out

    line = tail.div(base, axis=0)

    valid = (tail.notna().all() & (tail > 0).all()
             & np.isfinite(tail).all() & ~bad.any()
             & np.isfinite(line).all() & (line > 0).all()
             & eligible)

    prior = line.iloc[:-1].max()
    price_prior = tail.iloc[:-1].max()

    for k in keys[valid]:
        current = float(line[k].iloc[-1])
        maximum = float(prior[k])
        price_max = float(price_prior[k])

        gap = 100 * (current / maximum - 1)

        price_gap = 100 * (
            float(tail[k].iloc[-1]) / price_max - 1
        )

        high = gap > EPS

        out[k] = {
            'rs_line': current,
            'rs_line_prev_high': maximum,
            'rs_line_price_prev_high': price_max,
            'rs_line_gap_52w': gap,
            'rs_line_price_gap_52w': price_gap,
            'rs_line_high_52w': high,
            'rs_line_leading': high and price_gap <= EPS
        }

    print(
        'RS Line: valid=',
        sum(x['rs_line'] is not None for x in out.values()),
        'new_high=',
        sum(x['rs_line_high_52w'] is True for x in out.values()),
        'leading=',
        sum(x['rs_line_leading'] is True for x in out.values()),
        flush=True
    )

    return out


def number(x):
    return (
        isinstance(x, (int, float))
        and not isinstance(x, bool)
        and math.isfinite(x)
    )


def audit_rs_line(d):
    errors = []

    history = d['history'][-WINDOW:]

    ready = len(history) == WINDOW and all(
        number(r.get('kospi')) and r['kospi'] > 0
        for r in history
    )

    for s in d['stocks']:
        k = s['key']

        if any(f not in s for f in FIELDS):
            errors.append(f'RS Line missing fields: {k}')
            continue

        expected = ready and s.get('rs_12m') is not None

        if not expected:
            if any(s[f] is not None for f in FIELDS):
                errors.append(f'RS Line ineligible: {k}')
            continue

        a,b,c,g,p,h,l = (s[f] for f in FIELDS)

        if not (
            all(number(x) and x > 0 for x in (a,b,c))
            and all(number(x) for x in (g,p))
            and number(s.get('close')) and s['close'] > 0
            and isinstance(h,bool) and isinstance(l,bool)
        ):
            errors.append(f'RS Line invalid values: {k}')
            continue

        if not math.isclose(
            a,
            s['close']/history[-1]['kospi'],
            rel_tol=1e-9,
            abs_tol=1e-10
        ):
            errors.append(f'RS Line latest ratio mismatch: {k}')

        if not math.isclose(
            g,
            100*(a/b-1),
            rel_tol=1e-9,
            abs_tol=1e-8
        ):
            errors.append(f'RS Line gap mismatch: {k}')

        if not math.isclose(
            p,
            100*(s['close']/c-1),
            rel_tol=1e-9,
            abs_tol=1e-8
        ):
            errors.append(f'RS Line price gap mismatch: {k}')

        if h != (g > EPS) or l != (h and p <= EPS):
            errors.append(f'RS Line flag mismatch: {k}')

    return errors
