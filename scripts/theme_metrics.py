import argparse
import csv
import datetime as dt
import gzip
import json
import math
import subprocess
from collections import Counter
from pathlib import Path

SCOPES = {
    'active': {'CORE', 'SUPPLY'},
    'core': {'CORE'},
    'supply': {'SUPPLY'},
    'rd': {'R&D'},
    'all': {'CORE', 'SUPPLY', 'R&D', 'WATCH'},
}


def read_snapshot(store, names):

    state = json.loads(gzip.decompress(
        (store / 'state.json.gz').read_bytes()
    ))

    summary = json.loads(
        (store / 'summary.json').read_text(
            encoding='utf-8'
        )
    )

    with (store / 'theme_memberships.csv').open(
        encoding='utf-8-sig', newline=''
    ) as f:
        rows = list(csv.DictReader(f))

    manifest = state['manifest']

    by = {
        r['key']: r for r in manifest
    }

    ready = {
        k:r for k,r in by.items()
        if r['status']=='ready'
    }

    records = state['records']
    refs = state['references']

    ref_pairs = {
        (r['theme_id'],r['corp_code'])
        for r in refs
    }

    if (
        len(by)!=len(manifest)
        or set(records)!=set(ready)
        or len(refs)!=84
        or len(ref_pairs)!=84
    ):
        raise ValueError(
            'Invalid stored universe or references'
        )

    for k,x in records.items():

        if (
            x['rcept_no']!=ready[k]['rcept_no']
            or x['body_chars']<200
            or not set(x['features'])<=set(names)
        ):
            raise ValueError(
                'Invalid feature: '+k
            )

    expected = {
        (t,k)
        for k,x in records.items()
        for t in x['features']
    }

    expected_refs = {
        (t,k)
        for k,r in ready.items()
        for t,c in ref_pairs
        if c==r['corp_code']
    }

    expected |= expected_refs

    seen = set()

    for r in rows:

        p = (r['theme_id'],r['key'])
        x = ready.get(r['key'])

        if (
            p in seen
            or p not in expected
            or x is None
            or r['theme_id'] not in names
            or r['theme_name']!=names[r['theme_id']]
            or r['category'] not in SCOPES['all']
            or r['feature_version']!=state['feature_version']
            or r['filing_url']!=x['source_url']
            or any(
                r[f]!=x[f]
                for f in (
                    'code','market','name','rcept_no'
                )
            )
            or (r['status']=='reference')!=(p in expected_refs)
            or r['status'] not in (
                'reference','provisional','watch'
            )
        ):
            raise ValueError(
                'Invalid membership: '+str(p)
            )

        if (
            p not in expected_refs
            and (r['category']=='WATCH')!=(r['status']=='watch')
        ):
            raise ValueError(
                'Invalid role status: '+str(p)
            )

        seen.add(p)

    date = summary.get(
        'market_date',
        summary.get('meta',{}).get('market_date')
    )

    if (
        seen!=expected
        or date!=state['market_date']
        or len(rows)!=summary['memberships']
        or len(records)!=summary['features_complete']
        or dict(Counter(
            r['category'] for r in rows
        ))!=summary['categories']
    ):
        raise ValueError(
            'Snapshot summary mismatch'
        )

    return state['market_date'], rows


def build_theme_metrics(
    stocks, adj, unknown, volume, value,
    memberships, names
):

    from sector_periods import build_sector_periods
    from sector_rotation import build_sector_rotation

    by = {
        s['key']:s for s in stocks
    }

    if len(by)!=len(stocks):
        raise ValueError('Duplicate market key')

    members = {
        f'{scope}|{tid}':set()
        for scope in SCOPES
        for tid in names
    }

    dropped = Counter()
    seen = set()

    for r in memberships:

        tid,k,cat = (
            r['theme_id'],
            r['key'],
            r['category']
        )

        if (
            (tid,k) in seen
            or tid not in names
            or cat not in SCOPES['all']
        ):
            raise ValueError(
                'Invalid or duplicate theme pair'
            )

        seen.add((tid,k))

        s = by.get(k)

        if s is None:
            dropped['missing_market_key'] += 1
            continue

        if not s['kind'].startswith('보통주'):
            dropped['not_ordinary'] += 1
            continue

        for scope,roles in SCOPES.items():

            if cat in roles:
                members[f'{scope}|{tid}'].add(k)

    members = {
        g:sorted(ks)
        for g,ks in members.items()
    }

    def period_builder(rows):

        current = {
            s['key']:s for s in rows
        }

        result = {}

        # Rank themes independently within each role scope.

        for scope in SCOPES:

            expanded = []

            for tid in names:

                group = f'{scope}|{tid}'
                ks = members[group]

                if ks:

                    expanded.extend(
                        dict(
                            current[k],
                            sector=group
                        )
                        for k in ks
                    )

                else:

                    expanded.append(dict(
                        sector=group,
                        active=False,
                        kind=''
                    ))

            result.update(
                build_sector_periods(expanded)
            )

        return result

    periods = period_builder(stocks)

    rotation = build_sector_rotation(
        stocks,
        adj,
        unknown,
        volume,
        value,
        period_builder=period_builder,
        group_members=members
    )

    scopes = {}

    for scope in SCOPES:

        groups = []

        for tid,name in names.items():

            g = f'{scope}|{tid}'

            groups.append(dict(
                theme_id=tid,
                theme_name=name,
                member_count=len(members[g]),
                member_keys=members[g],
                **periods[g],
                **rotation[g]
            ))

        scopes[scope] = groups

    return scopes, dict(dropped)


def audit(scopes, dates):

    from sector_periods import (
        PERIODS, MIN_COUNT, MIN_COVERAGE
    )

    from sector_rotation import (
        LAGS, WINDOWS, ratio, diff
    )

    from rs_metrics import rank_rs
    import pandas as pd

    market_totals = {
        w:set() for w in WINDOWS
    }

    for scope,groups in scopes.items():

        for g in groups:

            n = g['member_count']

            assert n==len(set(g['member_keys']))
            assert 0<=g['active_count']<=n

            for lag in LAGS:

                x = g['rotation'][str(lag)]

                assert x['date']==(
                    dates[-lag-1]
                    if len(dates)>lag else None
                )

                assert (
                    x['prior'] is not None
                )==(len(dates)>lag)

                for p in PERIODS:

                    assert x['delta'][p]==(
                        diff(
                            g['periods'][p]['rs'],
                            x['prior']['periods'][p]['rs']
                        )
                        if x['prior'] else None
                    )

            for label,(days,offset) in WINDOWS.items():

                x = g['turnover'][label]
                enough = len(dates)>=days+offset

                assert x['start']==(
                    dates[-days-offset]
                    if enough else None
                )

                assert x['end']==(
                    dates[-offset-1]
                    if enough else None
                )

                assert x['expected']==n*days
                assert 0<=x['observed']<=x['expected']

                coverage = (
                    100*(x['observed']/x['expected'])
                    if enough and x['expected']
                    else None
                )

                assert x['coverage_pct']==coverage

                assert x['share_pct']==ratio(
                    x['value_eok'],
                    x['market_eok']
                )

                if x['value_eok'] is not None:

                    assert coverage is not None
                    assert coverage>=80
                    assert x['value_eok']>=0

                if x['share_pct'] is not None:

                    assert 0<=x['share_pct']<=100.000001

                market_totals[label].add(
                    x['market_eok']
                )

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

        # Independently audit current and historical ranks.

        for lag in (None,*LAGS):

            rows = (
                groups
                if lag is None
                else [
                    g['rotation'][str(lag)]['prior']
                    for g in groups
                ]
            )

            rows = [
                r for r in rows
                if r is not None
            ]

            for p in PERIODS:

                raw = []

                for r in rows:

                    q = r['periods'][p]
                    n = r['active_count']
                    k = q['count']

                    assert 0<=k<=n

                    assert q['coverage_pct']==(
                        100*(k/n) if n else None
                    )

                    assert q['eligible']==(
                        k>=MIN_COUNT
                        and n>0
                        and k/n>=MIN_COVERAGE
                    )

                    assert (
                        q['return_pct'] is not None
                    )==(k>0)

                    raw.append(
                        q['return_pct']
                        if q['eligible']
                        else float('nan')
                    )

                ranked = rank_rs(
                    pd.Series(raw,dtype=float)
                )

                for r,want in zip(rows,ranked):

                    assert r['periods'][p]['rs']==(
                        None if pd.isna(want)
                        else int(want)
                    )

    assert all(
        len(s)==1
        for s in market_totals.values()
    )

    # Do not cap the sum of theme shares at 100%.
    # Themes can contain overlapping stocks.


def read_market(data):

    import numpy as np
    import pandas as pd

    from dashboard_v2 import classify
    from rs_metrics import build_period_rs

    saved = {
        p.name[:8]:p
        for p in (data/'days').glob('*.csv.gz')
    }

    if not saved:
        raise ValueError(
            'No verified market data'
        )

    holidays_path = data/'holidays.json'

    holidays = (
        set(json.loads(
            holidays_path.read_text()
        ))
        if holidays_path.exists()
        else set()
    )

    end = dt.datetime.strptime(
        max(saved),'%Y%m%d'
    ).date()

    dates = []

    for i in range(1200):

        d = end-dt.timedelta(days=i)
        day = d.strftime('%Y%m%d')

        if day in saved:

            dates.append(day)

        elif (
            d.weekday()<5
            and day not in holidays
        ):
            break

        # 252 days + 21-day comparison +
        # anchor + previous reference.

        if len(dates)==275:
            break

    dates = sorted(dates)

    fields = [
        'key','code','name','market',
        'close','volume','value',
        'shares','change'
    ]

    frames = []

    for day in dates:

        f = pd.read_csv(
            saved[day],
            usecols=fields,
            dtype={
                'code':str,
                'key':str
            }
        )

        if f['key'].duplicated().any():
            raise ValueError(
                'Duplicate market snapshot key: '+day
            )

        f['date'] = day

        frames.append(f)

    df = pd.concat(
        frames,
        ignore_index=True
    )

    latest = (
        frames[-1].copy()
        .set_index('key',drop=False)
    )

    meta = json.loads(
        (data/'metadata.json').read_text(
            encoding='utf-8'
        )
    )

    if meta['date']!=dates[-1]:
        raise ValueError(
            'Market metadata date mismatch'
        )

    latest['kind'] = [
        classify(r,meta['items'])[0]
        for r in latest.to_dict('records')
    ]

    keys = latest.index
    allkeys = sorted(df.key.unique())

    def matrix(c):

        return (
            df.pivot(
                index='date',
                columns='key',
                values=c
            )
            .reindex(
                index=dates,
                columns=allkeys
            )
            .astype(float)
        )

    close = matrix('close')
    close = close.where(close>0)

    volume,value,shares,change = (
        matrix(c)
        for c in (
            'volume','value','shares','change'
        )
    )

    # Same price adjustment logic as dashboard_v2.

    prev = close.shift()
    ref = close-change

    ratio = (ref/prev).where(
        (ref>0)&(prev>0)
    )

    mismatch = (ratio-1).abs()>0.005

    shares_changed = (
        shares/shares.shift()-1
    ).abs()>0.005

    known = mismatch&shares_changed

    unknown = (
        (mismatch&~shares_changed)
        | (
            ((close/prev-1).abs()>0.35)
            & ratio.isna()
        )
    )

    fac = ratio.where(known,1.0)

    scale = (
        fac.iloc[::-1].cumprod().iloc[::-1]/fac
    )

    adj = close*scale

    active = latest['volume'].fillna(0)>0

    ordinary = latest['kind'].str.startswith(
        '보통주'
    )

    rs = build_period_rs(
        adj,
        unknown,
        active&ordinary,
        latest.market
    )

    stocks = [
        dict(
            key=k,
            market=latest.at[k,'market'],
            kind=latest.at[k,'kind'],
            active=bool(active[k]),
            **rs[k]
        )
        for k in keys
    ]

    return stocks,adj,unknown,volume,value


def selftest():

    import numpy as np
    import pandas as pd

    from rs_metrics import build_period_rs

    dates = list(
        pd.bdate_range(
            '2025-01-01',
            periods=274
        ).strftime('%Y%m%d')
    )

    keys = (
        [f'A{i}' for i in range(5)]
        + [f'B{i}' for i in range(5)]
        + ['U']
    )

    c = pd.DataFrame(
        100.,
        index=dates,
        columns=keys
    )

    c.iloc[-5:,:5]=120
    c.iloc[:-5,5:10]=110

    v = c*0+100
    t = c*0+1e8

    t.iloc[-5:,:5]=2e8

    u = c.isna()

    markets = pd.Series(
        'KOSPI',
        index=keys
    )

    rs = build_period_rs(
        c,u,v.iloc[-1]>0,markets
    )

    stocks = [
        dict(
            key=k,
            kind='보통주',
            market='KOSPI',
            active=True,
            **rs[k]
        )
        for k in keys
    ]

    names = {
        'A':'A',
        'B':'B',
        'EMPTY':'EMPTY',
        'C':'C'
    }

    rows = [
        dict(
            theme_id='A',
            key=k,
            category='CORE'
        )
        for k in keys[:5]
    ]

    rows += [
        dict(
            theme_id='B',
            key=k,
            category='SUPPLY'
        )
        for k in ['A0',*keys[5:9]]
    ]

    rows += [
        dict(
            theme_id='C',
            key=k,
            category='R&D'
        )
        for k in keys[:5]
    ]

    rows += [
        dict(
            theme_id='A',
            key='U',
            category='WATCH'
        )
    ]

    result,dropped = build_theme_metrics(
        stocks,c,u,v,t,rows,names
    )

    audit(result,dates)

    a,b,empty,_ = result['active']

    assert not dropped

    assert (
        a['member_count']==b['member_count']==5
    )

    assert (
        set(a['member_keys'])
        & set(b['member_keys'])
    )=={'A0'}

    assert a['periods']['1m']['rs']==99
    assert b['periods']['1m']['rs']==1

    assert (
        a['rotation']['5']['delta']['1m']==49
    )

    assert (
        a['turnover']['today']['market_eok']==16
    )

    assert (
        a['turnover']['today']['share_pct']==62.5
    )

    assert (
        b['turnover']['today']['share_pct']==37.5
    )

    assert a['turnover']['ratio_5_20']==2

    assert empty['periods']['1m']['rs'] is None

    assert (
        empty['turnover']['today']['value_eok']
        is None
    )

    assert (
        result['core'][0]['periods']['1m']['rs']==50
    )

    assert result['all'][0]['member_count']==6
    assert result['rd'][3]['member_count']==5

    assert sum(
        g['turnover']['today']['share_pct'] or 0
        for g in result['all']
    )>100

    # Missing turnover must not become zero.

    t.iloc[-5:,:2]=np.nan

    z,_ = build_theme_metrics(
        stocks,c,u,v,t,rows,names
    )

    audit(z,dates)

    assert (
        z['active'][0]['turnover']['recent5']['value_eok']
        is None
    )

    print(
        'Theme metrics selftest: PASS',
        flush=True
    )


def run(store,output):

    from theme_auto import RULES

    names = {
        t:x[0] for t,x in RULES.items()
    }

    theme_date, rows = read_snapshot(
        store,names
    )

    stocks,adj,unknown,volume,value = read_market(
        Path('data/v2')
    )

    dates = list(adj.index)

    if theme_date>dates[-1]:
        raise ValueError(
            'Theme snapshot newer than market data'
        )

    scopes,dropped = build_theme_metrics(
        stocks,
        adj,
        unknown,
        volume,
        value,
        rows,
        names
    )

    audit(scopes,dates)

    stats = {
        s:dict(
            themes=len(gs),
            memberships=sum(
                g['member_count']
                for g in gs
            ),
            ranked={
                p:sum(
                    g['periods'][p]['rs'] is not None
                    for g in gs
                )
                for p in (
                    '1m','3m','6m','12m'
                )
            }
        )
        for s,gs in scopes.items()
    }

    result = dict(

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
        dates=dates,
        default_scope='active',

        membership_basis=(
            'current_snapshot_not_point_in_time'
        ),

        input_memberships=len(rows),
        dropped=dropped,
        stats=stats,
        scopes=scopes
    )

    output.mkdir(
        parents=True,
        exist_ok=True
    )

    (output/'theme_metrics.json').write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False,
            separators=(',',':')
        ),
        encoding='utf-8'
    )

    summary = {
        k:v for k,v in result.items()
        if k not in ('scopes','dates')
    }

    (output/'summary.json').write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2,
            allow_nan=False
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
        'Theme metrics: PASS',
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
        default=Path('theme-metrics-output')
    )

    a=p.parse_args()

    if a.selftest:
        selftest()
    else:
        run(a.store,a.output)
