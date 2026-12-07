import pandas as pd

from rs_line import build_rs_line

from sector_breadth import (
    METRICS,
    number,
    eligible,
    build_breadth_flags,
    build_sector_breadth
)

LAGS = (5, 21)


def delta_pp(now, prior):
    if number(now) and number(prior):
        return round(now - prior, 2)

    return None


def historical_summary(rows):
    groups = build_sector_breadth(rows)

    return {
        sec: {
            'active_count': g['active_count'],
            'metrics': g['metrics']
        }
        for sec, g in groups.items()
    }


def historical_rows(stocks, lag):
    rows = []

    for s in stocks:
        h = s['breadth_history'][str(lag)]

        rows.append({
            **s,
            'active': h['active'],
            'breadth_flags': h['flags'],
            'vcp_state': None
        })

    return rows


def build_change(current, prior, day):
    return {
        'date': day,
        'prior': prior,
        'delta_pp': {
            m: delta_pp(
                current['metrics'][m]['pct'],
                prior['metrics'][m]['pct']
            ) if prior is not None else None

            for m in METRICS
        }
    }


def build_breadth_changes(
    stocks, adj, unknown, volume, benchmark
):
    keys = [s['key'] for s in stocks]

    ordinary = pd.Series({
        s['key']: s['kind'].startswith('보통주')
        for s in stocks
    }, dtype=bool)

    current = build_sector_breadth(stocks)

    result = {
        sec: {} for sec in current
    }

    for s in stocks:
        s['breadth_history'] = {}

    for lag in LAGS:
        label = str(lag)
        stop = len(adj) - lag

        if stop <= 0:
            for s in stocks:
                s['breadth_history'][label] = None

            past = {}
            day = None

        else:
            past_adj = adj.iloc[:stop]
            past_unknown = unknown.iloc[:stop]

            past_volume = volume.iloc[
                stop-1
            ].reindex(keys)

            active = past_volume.fillna(0).gt(0)

            line = build_rs_line(
                past_adj,
                past_unknown,
                active & ordinary,
                benchmark.reindex(past_adj.index)
            )

            rows = []

            for s in stocks:
                k = s['key']

                rows.append({
                    **s,
                    'active': bool(active[k]),
                    'rs': s.get(f'rs_prev_{lag}'),
                    'rs_line_high_52w': (
                        line[k]['rs_line_high_52w']
                    ),
                    'vcp_state': None
                })

            flags = build_breadth_flags(
                rows,
                past_adj,
                past_unknown
            )

            for s in stocks:
                k = s['key']

                s['breadth_history'][label] = {
                    'active': bool(active[k]),
                    'flags': flags[k]
                }

            past = historical_summary(
                historical_rows(stocks, lag)
            )

            day = str(past_adj.index[-1])

        for sec in result:
            result[sec][label] = build_change(
                current[sec],
                past.get(sec),
                day
            )

        print(
            'Sector breadth change:',
            lag,
            'date=',
            day,
            flush=True
        )

        for metric in METRICS:
            print(
                'Sector breadth comparable:',
                lag,
                metric,
                sum(
                    g[label]['delta_pp'][metric]
                    is not None

                    for g in result.values()
                ),
                flush=True
            )

    return result


def audit_breadth_changes(d):
    errors = []

    stocks = d['stocks']
    sectors = d['sectors']
    dates = [r['date'] for r in d['history']]

    for lag in LAGS:
        label = str(lag)

        ready = len(dates) > lag

        day = (
            str(dates[-lag-1])
            if ready else None
        )

        for s in stocks:
            k = s['key']

            history = s.get('breadth_history')

            if (
                not isinstance(history, dict)
                or set(history) != {'5', '21'}
            ):
                errors.append(
                    f'Breadth history missing: {k}'
                )
                continue

            h = history[label]

            if not ready:
                if h is not None:
                    errors.append(
                        f'Unexpected breadth history: {k} {lag}'
                    )
                continue

            if (
                not isinstance(h, dict)
                or type(h.get('active')) is not bool
                or not isinstance(h.get('flags'), dict)
            ):
                errors.append(
                    f'Invalid breadth history: {k} {lag}'
                )
                continue

            f = h['flags']

            if (
                set(f) != set(METRICS)

                or any(
                    x is not None and type(x) is not bool
                    for x in f.values()
                )
            ):
                errors.append(
                    f'Invalid breadth flags: {k} {lag}'
                )
                continue

            row = {
                **s,
                'active': h['active']
            }

            if not eligible(row):
                if any(x is not None for x in f.values()):
                    errors.append(
                        f'Ineligible breadth history: {k} {lag}'
                    )
                continue

            rs = s.get(f'rs_prev_{lag}')

            for m, threshold in (
                ('rs80', 80),
                ('rs90', 90)
            ):
                expected = (
                    rs >= threshold
                    if number(rs) else None
                )

                if f[m] != expected:
                    errors.append(
                        f'Historical RS mismatch: {k} {lag} {m}'
                    )

            for m, window in (
                ('price_high_52w', 253),
                ('rs_line_high_52w', 253),
                ('above_ma50', 50),
                ('above_ma200', 200)
            ):
                if (
                    len(dates)-lag < window
                    and f[m] is not None
                ):
                    errors.append(
                        f'Insufficient breadth history: {k} {lag} {m}'
                    )

        if errors:
            continue

        past = (
            historical_summary(
                historical_rows(stocks, lag)
            )
            if ready else {}
        )

        for g in sectors:
            sec = g['sector']

            expected = build_change(
                g['breadth'],
                past.get(sec),
                day
            )

            changes = g.get('breadth_changes')

            if (
                not isinstance(changes, dict)
                or set(changes) != {'5', '21'}
                or changes[label] != expected
            ):
                errors.append(
                    f'Breadth change mismatch: {sec} {lag}'
                )
                continue

            rotation = g.get('rotation', {}).get(
                label, {}
            )

            rotation_prior = rotation.get('prior')

            if ready and rotation_prior is not None:
                if (
                    past[sec]['active_count']
                    != rotation_prior['active_count']
                ):
                    errors.append(
                        f'Historical active count mismatch: {sec} {lag}'
                    )

    return errors
