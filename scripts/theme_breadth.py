import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from theme_metrics import (
    read_snapshot, read_market,
    build_theme_metrics, audit
)

from rs_metrics import rank_rs, as_number

from sector_breadth import (
    METRICS, build_breadth_flags,
    build_sector_breadth
)

from sector_breadth_changes import (
    build_change, delta_pp
)

from sector_periods import (
    MIN_COUNT, MIN_COVERAGE
)

from rs_changes import build_rs_changes
from rs_line import build_rs_line


LAGS = (5, 21)
VCP = 'vcp_ready'
ALL_METRICS = (*METRICS, VCP)


def weighted_rank(
    adj, unknown, active, ordinary
):

    keys = ordinary.index

    raw = pd.Series(
        np.nan,
        index=keys,
        dtype=float
    )

    if len(adj) >= 253:

        tail = adj.loc[:, keys].iloc[-253:]

        valid = (
            (np.isfinite(tail)
             & tail.gt(0)).all()

            & ~unknown.loc[
                tail.index, keys
            ].any()

            & active
            & ordinary
        )

        p = [
            tail.iloc[-1-i*63]
            for i in range(5)
        ]

        raw = (
            .4*(p[0]/p[1]-1)
            + .2*(p[1]/p[2]-1)
            + .2*(p[2]/p[3]-1)
            + .2*(p[3]/p[4]-1)
        ).where(valid)

        raw = raw.where(
            np.isfinite(raw)
        )

    return rank_rs(raw)


def extra_prices(data, adj):

    fields = [
        'close', 'high', 'low',
        'shares', 'change'
    ]

    frames = []

    for day in adj.index:

        f = pd.read_csv(
            data/'days'/f'{day}.csv.gz',
            usecols=['key', *fields],
            dtype={'key': str}
        ).set_index('key')

        frames.append(
            f.reindex(adj.columns)
        )

    mats = {
        c: pd.DataFrame(
            [
                f[c].to_numpy(dtype=float)
                for f in frames
            ],
            index=adj.index,
            columns=adj.columns
        )
        for c in fields
    }

    close = mats['close'].where(
        mats['close'] > 0
    )

    prev = close.shift()
    ref = close-mats['change']

    ratio = (ref/prev).where(
        (ref>0)&(prev>0)
    )

    mismatch = (ratio-1).abs()>.005

    changed = (
        mats['shares']
        /mats['shares'].shift()-1
    ).abs()>.005

    known = mismatch & changed

    fac = ratio.where(known, 1.)

    scale = (
        fac.iloc[::-1]
        .cumprod().iloc[::-1]/fac
    )

    if not np.allclose(
        adj,
        close*scale,
        equal_nan=True
    ):
        raise ValueError(
            'Price adjustment mismatch'
        )

    return {
        'scale':scale,
        'known':known,

        'high':mats['high'].where(
            mats['high']>0
        )*scale,

        'low':mats['low'].where(
            mats['low']>0
        )*scale
    }


def vcp_flag(
    k, stop, rs,
    adj, unknown, volume, value,
    extra
):

    from dashboard_v2 import nullable

    from vcp_v2 import (
        detect_vcp_v2, WINDOW
    )

    from vcp_state import (
        classify_vcp_state
    )

    if stop < 253 or rs is None:
        return None

    # Rebase adjustments to the
    # historical calculation anchor.

    anchor = (
        extra['scale'][k].iloc[stop-1]
    )

    if (
        not np.isfinite(anchor)
        or anchor<=0
    ):
        return None

    c = adj[k].iloc[:stop]/anchor

    h = (
        extra['high'][k]
        .iloc[:stop]/anchor
    )

    l = (
        extra['low'][k]
        .iloc[:stop]/anchor
    )

    v = (
        volume[k].iloc[:stop]
        /extra['scale'][k].iloc[:stop]
        *anchor
    )

    t = value[k].iloc[:stop]

    if (
        extra['known'][k]
        .iloc[stop-WINDOW:stop].any()

        or unknown[k]
        .iloc[stop-WINDOW:stop].any()

        or not all(
            np.isfinite(x).all()

            for x in (
                c.iloc[-253:],
                h.iloc[-252:],
                l.iloc[-252:],
                v.iloc[-WINDOW:],
                t.iloc[-20:]
            )
        )

        or (c.iloc[-253:]<=0).any()
        or (l.iloc[-252:]<=0).any()

        or (
            h.iloc[-252:]
            <l.iloc[-252:]
        ).any()

        or (v.iloc[-WINDOW:]<0).any()
        or (t.iloc[-20:]<0).any()
    ):
        return None

    # Existing dashboard
    # trend-template screening.

    last = nullable(c.iloc[-1])

    high = nullable(
        h.iloc[-252:].max()
    )

    low = nullable(
        l.iloc[-252:].min()
    )

    ma = {
        w:nullable(
            c.iloc[-w:].mean()
        )
        for w in (50,150,200)
    }

    previous_ma200 = (
        c.iloc[-220:-20].mean()
    )

    if not all(
        x is not None and x>0
        for x in (
            last,high,low,
            *ma.values(),
            previous_ma200
        )
    ):
        return None

    passed = (
        last>ma[150]
        and last>ma[200]

        and ma[150]>ma[200]
        and ma[200]>previous_ma200

        and ma[50]>max(
            ma[150],ma[200]
        )

        and last>ma[50]
        and last>=1.3*low
        and last>=.75*high
        and rs>=70
    )

    if not passed:
        return False

    dates = list(c.index[-WINDOW:])

    pattern = detect_vcp_v2(
        dates,
        h.iloc[-WINDOW:].to_numpy(),
        l.iloc[-WINDOW:].to_numpy(),
        v.iloc[-WINDOW:].to_numpy(),
        t.iloc[-WINDOW:].to_numpy()
    )

    if pattern is None:
        return False

    points = [
        [
            day,
            None,None,None,
            nullable(c.loc[day]),
            nullable(v.loc[day],0)
        ]
        for day in dates
    ]

    if any(
        p[4] is None or p[4]<=0
        or p[5] is None or p[5]<0

        for p in points
    ):
        return None

    return (
        classify_vcp_state(
            pattern,points
        )['status']=='READY'
    )


def metric(flags):

    n = len(flags)

    valid = sum(
        type(x) is bool
        for x in flags
    )

    hits = sum(
        x is True
        for x in flags
    )

    coverage = (
        valid/n if n else None
    )

    return {
        'hits':hits,
        'valid':valid,

        'coverage_pct':(
            round(100*coverage,2)
            if n else None
        ),

        'pct':(
            round(100*hits/valid,2)

            if valid>=MIN_COUNT
            and coverage>=MIN_COVERAGE

            else None
        )
    }


def group_summary(rows, keys):

    expanded = [
        dict(
            rows[k],
            sector='theme'
        )
        for k in keys
    ]

    if not expanded:

        expanded = [
            dict(
                sector='theme',
                active=False,
                kind=''
            )
        ]

    out = build_sector_breadth(
        expanded
    )['theme']

    eligible = [
        s for s in expanded

        if s['active']
        and s['kind'].startswith(
            '보통주'
        )
    ]

    out['metrics'][VCP] = metric([
        s.get('vcp_ready')
        for s in eligible
    ])

    out['vcp_ready_count'] = (
        out['metrics'][VCP]['hits']
    )

    return out


def change(current, prior, day):

    out = build_change(
        current, prior, day
    )

    out['delta_pp'][VCP] = delta_pp(
        current['metrics'][VCP]['pct'],

        prior['metrics'][VCP]['pct']
        if prior else None
    )

    return out


def build(
    stocks, adj, unknown,
    volume, value, scopes,
    benchmark, extra
):

    keys = [
        s['key'] for s in stocks
    ]

    selected = {
        k

        for g in scopes['all']
        for k in g['member_keys']
    }

    ordinary = pd.Series({
        s['key']:
        s['kind'].startswith('보통주')

        for s in stocks
    })

    active = (
        volume.iloc[-1]
        .reindex(keys)
        .fillna(0).gt(0)
    )

    rank = weighted_rank(
        adj,unknown,active,ordinary
    )

    changes,_ = build_rs_changes(
        adj,unknown,volume,
        ordinary,rank
    )

    by_lag = {}

    for lag in (0,*LAGS):

        stop = len(adj)-lag

        if stop<=0:

            by_lag[lag] = None

            continue

        a = adj.iloc[:stop]
        u = unknown.iloc[:stop]

        active = (
            volume.iloc[stop-1]
            .reindex(keys)
            .fillna(0).gt(0)
        )

        line = build_rs_line(
            a,u,
            active&ordinary,
            benchmark.reindex(a.index)
        )

        rows = [
            dict(
                s,
                sector='theme',

                active=bool(
                    active[s['key']]
                ),

                rs=(
                    as_number(rank[s['key']])
                    if lag==0

                    else changes[s['key']][
                        f'rs_prev_{lag}'
                    ]
                ),

                rs_line_high_52w=(
                    line[s['key']][
                        'rs_line_high_52w'
                    ]
                )
            )
            for s in stocks
        ]

        flags = build_breadth_flags(
            rows,a,u
        )

        for s in rows:

            k=s['key']

            s['breadth_flags']=flags[k]

            s['vcp_ready']=vcp_flag(
                k,stop,s['rs'],
                adj,unknown,volume,
                value,extra
            ) if (
                k in selected
                and s['active']
                and ordinary[k]
            ) else None

        by_lag[lag] = {
            s['key']:s for s in rows
        }

        print(
            'Theme breadth anchor:',
            str(a.index[-1]),
            'lag=',lag,

            'VCP READY=',sum(
                s['vcp_ready'] is True
                for s in rows
            ),
            flush=True
        )

    for groups in scopes.values():

        for g in groups:

            ks=g['member_keys']

            now=group_summary(
                by_lag[0],ks
            )

            if (
                now['active_count']
                !=g['active_count']
            ):
                raise ValueError(
                    'Current active count mismatch'
                )

            g['breadth']=now

            g['breadth_changes']={}

            for lag in LAGS:

                before=by_lag[lag]

                day=(
                    str(adj.index[-lag-1])
                    if before is not None
                    else None
                )

                prior=(
                    group_summary(before,ks)
                    if before is not None
                    else None
                )

                rotation=g['rotation'][str(lag)]

                if (
                    day!=rotation['date']

                    or (prior is None)
                    !=(rotation['prior'] is None)
                ):
                    raise ValueError(
                        'Historical anchor mismatch'
                    )

                if (
                    prior

                    and prior['active_count']
                    !=rotation['prior']['active_count']
                ):
                    raise ValueError(
                        'Historical active count mismatch'
                    )

                g['breadth_changes'][str(lag)]=change(
                    now,prior,day
                )

    return scopes


def verify(scopes):

    for groups in scopes.values():

        for g in groups:

            b=g['breadth']

            assert (
                b['active_count']
                ==g['active_count']
            )

            history = [
                g['breadth_changes'][str(l)]['prior']
                for l in LAGS
            ]

            for x in [b,*history]:

                if x is None:
                    continue

                n=x['active_count']

                assert (
                    set(x['metrics'])
                    ==set(ALL_METRICS)
                )

                for m in ALL_METRICS:

                    q=x['metrics'][m]

                    h,v=q['hits'],q['valid']

                    assert 0<=h<=v<=n

                    assert q['coverage_pct']==(
                        round(100*(v/n),2)
                        if n else None
                    )

                    assert q['pct']==(
                        round(100*h/v,2)

                        if v>=MIN_COUNT
                        and v/n>=MIN_COVERAGE

                        else None
                    )

                assert (
                    x['vcp_ready_count']
                    ==x['metrics'][VCP]['hits']
                )

                assert (
                    x['metrics']['rs90']['hits']
                    <=x['metrics']['rs80']['hits']
                )

            for lag in LAGS:

                x=g['breadth_changes'][str(lag)]

                assert x==change(
                    b,
                    x['prior'],
                    g['rotation'][str(lag)]['date']
                )


def selftest():

    rows={
        str(i):dict(
            key=str(i),
            active=True,
            kind='보통주',

            breadth_flags={
                m:i<2 for m in METRICS
            },

            vcp_ready=i==0
        )
        for i in range(6)
    }

    a=group_summary(
        rows,list(rows)
    )

    assert (
        a['metrics']['rs80']['pct']
        ==33.33
    )

    assert (
        a['metrics'][VCP]['pct']
        ==16.67
    )

    assert a['vcp_ready_count']==1

    assert (
        group_summary(rows,[])
        ['metrics'][VCP]['pct']
        is None
    )

    assert (
        group_summary(rows,['0','1'])
        ['metrics'][VCP]['pct']
        is None
    )

    prior=group_summary(
        rows,
        ['0','1','2','3','4','5']
    )

    rows['0']['vcp_ready']=False

    b=group_summary(
        rows,list(rows)
    )

    assert (
        change(b,prior,'20260101')
        ['delta_pp'][VCP]
        ==-16.67
    )

    assert (
        change(b,None,None)
        ['delta_pp'][VCP]
        is None
    )

    rows['0']['vcp_ready']=None
    rows['1']['vcp_ready']=None

    assert (
        group_summary(rows,list(rows))
        ['metrics'][VCP]['pct']
        is None
    )

    dates=pd.bdate_range(
        '2025-01-01',
        periods=253
    )

    a=pd.DataFrame(
        {
            'A':np.linspace(100,200,253),
            'B':100.
        },
        index=dates
    )

    u=a.isna()

    e=pd.Series(
        True,index=a.columns
    )

    assert weighted_rank(
        a,u,e,e
    ).to_dict()=={
        'A':99.,
        'B':1.
    }

    assert weighted_rank(
        a.iloc[:-1],
        u.iloc[:-1],
        e,e
    ).isna().all()

    # Test historical VCP processing
    # without future prices.

    from unittest.mock import patch

    dates=pd.bdate_range(
        '2025-01-01',periods=300
    ).strftime('%Y%m%d')

    raw=pd.DataFrame(
        {
            'A':np.linspace(
                100,220,300
            )
        },
        index=dates
    )

    scale=raw*0+1.
    stop=279

    scale.iloc[:stop]=.5

    a=raw*scale
    u=a.isna()
    v=raw*0+100
    t=v*1e6

    extra=dict(
        scale=scale,
        known=u.copy(),
        high=a*1.01,
        low=a*.99
    )

    with patch(
        'vcp_v2.detect_vcp_v2',
        return_value={'test':True}

    ) as detect, patch(

        'vcp_state.classify_vcp_state',
        return_value={'status':'READY'}

    ) as state:

        assert vcp_flag(
            'A',stop,99,
            a,u,v,t,extra
        ) is True

        args=detect.call_args.args

        assert (
            args[0][-1]
            ==dates[stop-1]
        )

        assert np.isclose(
            args[1][-1],
            raw.iloc[stop-1,0]*1.01
        )

        assert args[3][-1]==100

        assert (
            state.call_args.args[1][-1][0]
            ==dates[stop-1]
        )

        extra['known'].iloc[
            stop-1,0
        ]=True

        assert vcp_flag(
            'A',stop,99,
            a,u,v,t,extra
        ) is None

        assert detect.call_count==1

    print(
        'Theme breadth selftest: PASS'
    )


def run(store, output):

    from theme_auto import RULES
    import subprocess

    data=Path('data/v2')

    names={
        t:x[0]
        for t,x in RULES.items()
    }

    theme_date,memberships=read_snapshot(
        store,names
    )

    stocks,adj,unknown,volume,value=read_market(
        data
    )

    dates=list(adj.index)

    if theme_date>dates[-1]:

        raise ValueError(
            'Theme snapshot newer than market data'
        )

    scopes,dropped=build_theme_metrics(
        stocks,
        adj,
        unknown,
        volume,
        value,
        memberships,
        names
    )

    audit(scopes,dates)

    aux=json.loads(
        (data/'aux.json').read_text(
            encoding='utf-8'
        )
    )

    benchmark=pd.Series(
        {
            d:x.get('kospi')
            for d,x in aux.items()
        },
        dtype=float
    ).reindex(dates)

    extra=extra_prices(data,adj)

    build(
        stocks,adj,unknown,
        volume,value,scopes,
        benchmark,extra
    )

    verify(scopes)

    summary=dict(

        schema_version=1,

        market_date=dates[-1],
        theme_date=theme_date,

        market_commit=subprocess.check_output(
            ['git','rev-parse','HEAD'],
            text=True
        ).strip(),

        theme_commit=subprocess.check_output(
            [
                'git','-C',str(store),
                'rev-parse','HEAD'
            ],
            text=True
        ).strip(),

        sessions=len(dates),
        default_scope='active',

        input_memberships=len(
            memberships
        ),

        dropped=dropped,

        membership_basis=(
            'current_snapshot_not_point_in_time'
        ),

        vcp_basis=(
            'trend_template_and_vcp_v2_ready; '
            'invalid_data_excluded'
        ),

        stats={

            s:{

                'themes':len(gs),

                'memberships':sum(
                    g['member_count']
                    for g in gs
                ),

                'breadth_available':{

                    m:sum(
                        g['breadth']
                        ['metrics'][m]['pct']
                        is not None

                        for g in gs
                    )

                    for m in ALL_METRICS
                },

                'changes_available':{

                    str(l):{

                        m:sum(
                            g['breadth_changes']
                            [str(l)]['delta_pp'][m]
                            is not None

                            for g in gs
                        )

                        for m in ALL_METRICS
                    }

                    for l in LAGS
                }
            }

            for s,gs in scopes.items()
        }
    )

    output.mkdir(
        parents=True,
        exist_ok=True
    )

    files=[
        (
            'theme_breadth.json',

            {
                **summary,
                'dates':dates,
                'scopes':scopes
            }
        ),
        ('summary.json',summary)
    ]

    for name,obj in files:

        (output/name).write_text(
            json.dumps(
                obj,
                ensure_ascii=False,
                allow_nan=False,
                separators=(',',':')
            ),
            encoding='utf-8'
        )

    print(
        json.dumps(
            summary,
            ensure_ascii=False
        ),
        flush=True
    )

    print(
        'Theme breadth: PASS',
        flush=True
    )


if __name__=='__main__':

    p=argparse.ArgumentParser()

    p.add_argument(
        '--selftest',
        action='store_true'
    )

    p.add_argument(
        '--store',
        type=Path,
        default=Path('theme-store')
    )

    p.add_argument(
        '--output',
        type=Path,
        default=Path(
            'theme-breadth-output'
        )
    )

    a=p.parse_args()

    if a.selftest:
        selftest()
    else:
        run(a.store,a.output)
