import math
import numpy as np
import pandas as pd

PERIODS = {'1m': 21, '3m': 63, '6m': 126, '12m': 252}
MARKETS = ('KOSPI', 'KOSDAQ')


def rank_rs(s):
    n = s.count()

    if n <= 1:
        return s.where(s.isna(), 50)

    return (
        (s.rank(method='average') - 1)
        * 98 / (n - 1) + 1
    ).round()


def as_number(x):
    return (
        float(x)
        if pd.notna(x) and math.isfinite(float(x))
        else None
    )


def build_period_rs(adj, unknown, eligible, markets):
    keys = eligible.index
    out = {k: {} for k in keys}

    for name, days in PERIODS.items():
        raw = pd.Series(
            np.nan, index=keys, dtype=float
        )

        if len(adj) >= days + 1:
            tail = adj.reindex(
                columns=keys
            ).iloc[-(days+1):]

            bad = unknown.reindex(
                columns=keys
            ).iloc[-(days+1):]

            valid = (
                tail.notna().all()
                & (tail > 0).all()
                & np.isfinite(tail).all()
                & ~bad.any()
                & eligible
            )

            raw = (
                tail.iloc[-1] / tail.iloc[0] - 1
            ).where(valid)

            raw = raw.where(np.isfinite(raw))

        ranked = rank_rs(raw)

        local = {
            m: rank_rs(raw.where(markets == m))
            for m in MARKETS
        }

        for k in keys:
            out[k].update({
                'rs_return_' + name:
                    as_number(raw[k]),

                'rs_' + name:
                    as_number(ranked[k]),

                'rs_market_' + name:
                    as_number(local[markets[k]][k])
            })

        print(
            'Period RS:', name,
            'total=', raw.count(),
            'KOSPI=', raw.where(
                markets == 'KOSPI'
            ).count(),
            'KOSDAQ=', raw.where(
                markets == 'KOSDAQ'
            ).count(),
            flush=True
        )

    return out


def audit_rs(stocks):
    errors = []

    if not stocks:
        return ['RS audit: no stocks']

    frame = pd.DataFrame(stocks).set_index('key')

    specs = [
        ('weighted', 'rs_weighted_score',
         'rs', 'rs_market')
    ]

    specs += [
        (p, 'rs_return_' + p,
         'rs_' + p, 'rs_market_' + p)
        for p in PERIODS
    ]

    for label, raw_key, rs_key, local_key in specs:

        for s in stocks:

            for key in (raw_key, rs_key, local_key):

                if key not in s:
                    errors.append(
                        f'RS missing field: {s["key"]} {key}'
                    )

                elif s[key] is not None:
                    x = s[key]

                    if (
                        isinstance(x, bool)
                        or not isinstance(x, (int, float))
                        or not math.isfinite(x)
                    ):
                        errors.append(
                            f'RS invalid number: {s["key"]} {key}'
                        )

                    elif key != raw_key and not (
                        1 <= x <= 99 and x == int(x)
                    ):
                        errors.append(
                            f'RS invalid rank: {s["key"]} {key}'
                        )

            if s.get(raw_key) is not None and not (
                s['active']
                and s['kind'].startswith('보통주')
            ):
                errors.append(
                    f'RS ineligible: {s["key"]} {label}'
                )

        if errors:
            return errors

        raw = pd.to_numeric(
            frame[raw_key], errors='raise'
        ).astype(float)

        expected = rank_rs(raw)

        for key, want in expected.items():
            if as_number(want) != as_number(
                frame.at[key, rs_key]
            ):
                errors.append(
                    f'RS rank mismatch: {key} {label}'
                )

        for market in MARKETS:

            keys = frame.index[frame.market == market]
            local = rank_rs(raw.loc[keys])

            for key, want in local.items():
                if as_number(want) != as_number(
                    frame.at[key, local_key]
                ):
                    errors.append(
                        f'RS market rank mismatch: {key} {label}'
                    )

        print(
            'RS audit:', label,
            'ranked=', raw.count(),
            flush=True
        )

    for s in stocks:

        present = [
            s['rs_' + p] is not None
            for p in PERIODS
        ]

        if any(
            b and not a
            for a, b in zip(present, present[1:])
        ):
            errors.append(
                f'RS history coverage mismatch: {s["key"]}'
            )

        if (s['rs'] is not None) != present[-1]:
            errors.append(
                f'RS weighted/12m coverage mismatch: {s["key"]}'
            )

    return errors
