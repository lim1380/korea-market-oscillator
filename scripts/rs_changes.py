import math
import numpy as np
import pandas as pd
from rs_metrics import rank_rs, as_number

LAGS = (5, 21)


def rising(rs, d5, d21):
    return bool(rs is not None and rs >= 70 and (
        (d5 is not None and d5 >= 10) or
        (d21 is not None and d21 >= 20)
    ))


def build_rs_changes(adj, unknown, volume, ordinary, rank):
    keys = ordinary.index
    out = {k: {} for k in keys}
    anchors = {}

    for lag in LAGS:
        raw = pd.Series(np.nan, index=keys, dtype=float)
        anchors[str(lag)] = None

        if len(adj) >= 253 + lag:
            end = len(adj) - lag
            anchors[str(lag)] = str(adj.index[end-1])
            tail = adj.loc[:, keys].iloc[end-253:end]
            bad = unknown.loc[:, keys].iloc[end-253:end]
            active = volume.loc[:, keys].iloc[end-1].fillna(0) > 0
            valid = (tail.notna().all() & (tail > 0).all()
                     & np.isfinite(tail).all() & ~bad.any()
                     & ordinary & active)
            p = [tail.iloc[-1-i*63] for i in range(5)]
            raw = (.4*(p[0]/p[1]-1) + .2*(p[1]/p[2]-1)
                   + .2*(p[2]/p[3]-1) + .2*(p[3]/p[4]-1)).where(valid)
            raw = raw.where(np.isfinite(raw))

        prior = rank_rs(raw)
        count = 0

        for k in keys:
            now = as_number(rank[k])
            before = as_number(prior[k])
            delta = now - before if now is not None and before is not None else None

            out[k].update({
                f'rs_score_prev_{lag}': as_number(raw[k]),
                f'rs_prev_{lag}': before,
                f'rs_delta_{lag}': delta
            })

            count += int(delta is not None)

        print('RS change:', lag, 'date=', anchors[str(lag)],
              'prior=', raw.count(), 'comparable=', count, flush=True)

    for k in keys:
        out[k]['rs_rising'] = rising(as_number(rank[k]),
                                     out[k]['rs_delta_5'],
                                     out[k]['rs_delta_21'])

    print('RS rising candidates:',
          sum(x['rs_rising'] for x in out.values()),
          flush=True)

    return out, anchors


def audit_rs_changes(d):
    errors = []
    stocks = d['stocks']
    dates = [r['date'] for r in d['history']]
    anchors = d.get('rs_change_dates', {})

    if not isinstance(anchors, dict) or set(anchors) != {'5', '21'}:
        return ['RS change dates missing or invalid']

    for lag in LAGS:
        expected_date = dates[-1-lag] if len(dates) >= 253+lag else None

        if anchors[str(lag)] != expected_date:
            errors.append(f'RS change anchor mismatch: {lag}')

        fields = [
            f'rs_score_prev_{lag}',
            f'rs_prev_{lag}',
            f'rs_delta_{lag}'
        ]

        raw = {}

        for s in stocks:
            k = s['key']

            if any(f not in s for f in fields):
                errors.append(f'RS change fields missing: {k} {lag}')
                continue

            a, b, c = (s[f] for f in fields)

            if any(x is not None and (isinstance(x, bool) or
                   not isinstance(x, (int, float)) or not math.isfinite(x))
                   for x in (a,b,c)):
                errors.append(f'RS change invalid number: {k} {lag}')
                continue

            if a is not None and (
                expected_date is None
                or not s['kind'].startswith('보통주')
            ):
                errors.append(f'RS change invalid historical score: {k} {lag}')

            raw[k] = a

            now = s['rs']
            want = now-b if now is not None and b is not None else None

            if c != want:
                errors.append(f'RS change delta mismatch: {k} {lag}')

        if len(raw) != len(stocks):
            continue

        prior = rank_rs(pd.Series(raw, dtype=float))

        for s in stocks:
            if s[fields[1]] != as_number(prior[s['key']]):
                errors.append(f'RS prior rank mismatch: {s["key"]} {lag}')

    for s in stocks:
        if not all(k in s for k in ('rs_delta_5','rs_delta_21','rs_rising')):
            errors.append(f'RS rising fields missing: {s["key"]}')
            continue

        if errors:
            continue

        if s['rs_rising'] is not rising(
            s['rs'], s['rs_delta_5'], s['rs_delta_21']
        ):
            errors.append(f'RS rising flag mismatch: {s["key"]}')

    return errors
