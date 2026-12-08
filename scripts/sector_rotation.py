import math
import numpy as np
import pandas as pd

from rs_metrics import build_period_rs

from sector_periods import (
    build_sector_periods,
    PERIODS,
    MIN_COUNT,
    MIN_COVERAGE
)

LAGS = (5, 21)

WINDOWS = {
    'today': (1, 0),
    'recent5': (5, 0),
    'prior20': (20, 5)
}


def finite(x):
    return (
        type(x) in (int, float)
        and math.isfinite(x)
    )


def ratio(a, b, factor=100):
    return (
        factor*a/b
        if finite(a) and finite(b) and b > 0
        else None
    )


def diff(a, b):
    return (
        a-b
        if finite(a) and finite(b)
        else None
    )


def build_sector_rotation(
    stocks, adj, unknown, volume, value,
    *,
    period_builder=build_sector_periods,
    group_members=None
):
    keys = [s['key'] for s in stocks]

    markets = pd.Series({
        s['key']: s['market']
        for s in stocks
    })

    ordinary = pd.Series({
        s['key']: s['kind'].startswith('보통주')
        for s in stocks
    })

    dates = list(adj.index)

    current = period_builder(stocks)

    result = {
        sec: {
            'rotation': {},
            'turnover': {}
        }
        for sec in current
    }

    # Recalculate historical sector rankings.
    for lag in LAGS:

        if len(dates) <= lag:
            past, day = {}, None

        else:
            stop = len(dates)-lag

            active = (
                volume.iloc[stop-1]
                .reindex(keys)
                .fillna(0)
                .gt(0)
            )

            eligible = active & ordinary

            rs = build_period_rs(
                adj.iloc[:stop],
                unknown.iloc[:stop],
                eligible,
                markets
            )

            rows = [
                {
                    **s,
                    **rs[s['key']],
                    'active': bool(active[s['key']])
                }
                for s in stocks
            ]

            past = period_builder(rows)
            day = dates[stop-1]

        for sec in result:
            old = past.get(sec)

            result[sec]['rotation'][str(lag)] = {
                'date': day,
                'prior': old,

                'delta': {
                    p: diff(
                        current[sec]['periods'][p]['rs'],
                        old['periods'][p]['rs']
                    ) if old else None

                    for p in PERIODS
                }
            }

    # Raw traded value, not adjusted share volume.
    clean = value.where(
        np.isfinite(value) & value.ge(0)
    )

    members = (
        group_members
        if group_members is not None
        else {
            sec: [
                s['key'] for s in stocks
                if s['sector']==sec
                and s['kind'].startswith('보통주')
            ]
            for sec in result
        }
    )

    if set(members) != set(result):
        raise ValueError(
            'Group membership mismatch'
        )

    for label, (days, offset) in WINDOWS.items():

        ready = len(dates) >= days+offset

        win = clean.iloc[
            len(dates)-offset-days:
            len(dates)-offset
        ] if ready else clean.iloc[:0]

        totals = win.sum(
            axis=1,
            min_count=1
        )

        market = (
            float(totals.mean()/1e8)
            if ready
            and totals.notna().all()
            and totals.gt(0).all()
            else None
        )

        for sec, ks in members.items():

            block = win.reindex(columns=ks)

            expected = len(ks)*days

            observed = int(
                block.notna().sum().sum()
            )

            coverage = (
                observed/expected
                if expected and ready
                else None
            )

            amount = (
                float(
                    block.sum(
                        axis=1,
                        min_count=1
                    ).mean()/1e8
                )

                if coverage is not None
                and coverage >= MIN_COVERAGE
                and block.notna().any(axis=1).all()

                else None
            )

            result[sec]['turnover'][label] = {
                'start': dates[-offset-days]
                    if ready else None,

                'end': dates[-offset-1]
                    if ready else None,

                'expected': expected,
                'observed': observed,

                'coverage_pct': 100*coverage
                    if coverage is not None else None,

                'value_eok': amount,
                'market_eok': market,
                'share_pct': ratio(amount, market)
            }

    for sec in result:

        t = result[sec]['turnover']

        a = t['recent5']
        b = t['prior20']

        t['ratio_5_20'] = ratio(
            a['value_eok'],
            b['value_eok'],
            1
        )

        t['share_delta_pp'] = diff(
            a['share_pct'],
            b['share_pct']
        )

    return result


def audit_sector_rotation(d):
    rows = d['sectors']

    dates = [
        r['date'] for r in d['history']
    ]

    errors = []

    members = {
        g['sector']: [
            s for s in d['stocks']
            if s['sector']==g['sector']
            and s['kind'].startswith('보통주')
        ]
        for g in rows
    }

    # Validate historical dates, coverage and rank changes.
    for lag in LAGS:

        prior = []

        for g in rows:

            try:
                x = g['rotation'][str(lag)]

                ready = len(dates)>lag

                assert x['date'] == (
                    dates[-lag-1]
                    if ready else None
                )

                old = x['prior']

                assert (old is not None)==ready

                if old:

                    n = old['active_count']

                    assert (
                        type(n) is int
                        and 0<=n<=len(members[g['sector']])
                    )

                    for p in PERIODS:

                        q = old['periods'][p]
                        k = q['count']

                        assert type(k) is int and 0<=k<=n

                        assert q['coverage_pct']==(
                            100*(k/n) if n else None
                        )

                        assert q['eligible']==(
                            k>=MIN_COUNT
                            and n>0
                            and k/n>=MIN_COVERAGE
                        )

                        assert (
                            finite(q['return_pct'])
                            if k
                            else q['return_pct'] is None
                        )

                        assert (
                            q['rs'] is not None
                        )==q['eligible']

                        assert x['delta'][p]==diff(
                            g['periods'][p]['rs'],
                            q['rs']
                        )

                    prior.append(old)

                else:

                    assert all(
                        x['delta'][p] is None
                        for p in PERIODS
                    )

            except (
                KeyError, TypeError, ValueError,
                AssertionError, IndexError
            ):
                errors.append(
                    f'Sector rotation mismatch: '
                    f'{g["sector"]} lag={lag}'
                )

        # Recalculate prior ranks from saved returns.
        for p in PERIODS:

            rr = sorted(
                (
                    q['periods'][p]
                    for q in prior
                    if q['periods'][p]['eligible']
                ),
                key=lambda q:q['return_pct']
            )

            i = 0

            while i<len(rr):

                j = i+1

                while (
                    j<len(rr)
                    and rr[j]['return_pct']==rr[i]['return_pct']
                ):
                    j += 1

                expected = (
                    50 if len(rr)==1
                    else round(
                        1+98*((i+j-1)/2)/(len(rr)-1)
                    )
                )

                if any(
                    q['rs']!=expected
                    for q in rr[i:j]
                ):
                    errors.append(
                        f'Sector prior rank mismatch: '
                        f'{p} lag={lag}'
                    )

                i = j

    # Validate turnover amounts and concentration.
    for label,(days,offset) in WINDOWS.items():

        market, shares = [], []

        for g in rows:

            try:

                q = g['turnover'][label]

                ready = len(dates)>=days+offset

                assert q['start']==(
                    dates[-offset-days]
                    if ready else None
                )

                assert q['end']==(
                    dates[-offset-1]
                    if ready else None
                )

                n = q['expected']
                k = q['observed']

                assert (
                    n==len(members[g['sector']])*days
                    and type(k) is int
                    and 0<=k<=n
                )

                assert ready or k==0

                assert q['coverage_pct']==(
                    100*(k/n)
                    if ready and n else None
                )

                a = q['value_eok']
                b = q['market_eok']

                assert a is None or (
                    finite(a)
                    and a>=0
                    and q['coverage_pct']>=80
                )

                assert b is None or (
                    finite(b)
                    and b>0
                    and ready
                )

                assert q['share_pct']==ratio(a,b)

                # Check against published stock turnover.
                if label=='today' and a is not None:

                    vals = [
                        s['value']
                        for s in members[g['sector']]
                        if finite(s.get('value'))
                    ]

                    assert (
                        len(vals)==k
                        and abs(a-sum(vals))
                        <=.005001*k+1e-7
                    )

                market.append(b)

                if q['share_pct'] is not None:
                    shares.append(q['share_pct'])

            except (
                KeyError, TypeError, ValueError,
                AssertionError, IndexError
            ):
                errors.append(
                    f'Sector turnover mismatch: '
                    f'{g["sector"]} {label}'
                )

        if (
            len(set(market))>1
            or sum(shares)>100.000001
        ):
            errors.append(
                f'Sector turnover market totals mismatch: {label}'
            )

    for g in rows:

        try:
            t = g['turnover']
            a,b = t['recent5'],t['prior20']

            assert t['ratio_5_20']==ratio(
                a['value_eok'],
                b['value_eok'],
                1
            )

            assert t['share_delta_pp']==diff(
                a['share_pct'],
                b['share_pct']
            )

        except (
            KeyError, TypeError, ValueError,
            AssertionError
        ):
            errors.append(
                f'Sector turnover change mismatch: '
                f'{g["sector"]}'
            )

    return errors
