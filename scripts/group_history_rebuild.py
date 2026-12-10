"""Reconstruct group history; never write to observed archive."""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

BASIS = 'reconstructed_current_mapping_not_point_in_time'


def canonical(x):
    return json.dumps(
        x, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False
    ).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(root, *args):
    return subprocess.check_output(
        ['git', '-C', str(root), *args],
        text=True
    ).strip()


def load(p):
    return json.loads(
        p.read_text(encoding='utf-8')
    )


def day(s):
    if not re.fullmatch(r'\d{8}', s):
        raise ValueError('Invalid date: ' + s)

    return datetime.strptime(
        s, '%Y%m%d'
    ).date()


def calendar(market):
    data = market / 'data/v2'

    files = {
        p.name[:8]: p
        for p in (data / 'days').glob('*.csv.gz')
    }

    dates = sorted(files)

    if not dates:
        raise ValueError('No market snapshots')

    holidays = set(load(data / 'holidays.json'))

    expected = []
    d = day(dates[0])

    while d <= day(dates[-1]):

        s = d.strftime('%Y%m%d')

        if d.weekday() < 5 and s not in holidays:
            expected.append(s)

        d += timedelta(days=1)

    if dates != expected:
        raise ValueError(
            'Source calendar has gaps or conflicts'
        )

    return data, files, dates


def plan(a):

    _, _, dates = calendar(a.market)

    if not re.fullmatch(r'[0-9a-f]{40}', a.theme_ref):
        raise ValueError('Invalid theme commit')

    manifest = dict(
        schema_version=1,
        basis=BASIS,
        market_commit=git(a.market, 'rev-parse', 'HEAD'),
        theme_commit=a.theme_ref,
        replay_sha256=sha(Path(__file__).read_bytes()),
        numpy='2.2.6',
        pandas='2.2.3',
        dates=dates,
        lookback=275
    )

    dataset = sha(canonical(manifest))[:24]

    selected = (
        dates if a.mode == 'full'
        else sorted(set([
            dates[0],
            dates[min(252, len(dates)-1)],
            *dates[-2:]
        ]))
    )

    matrix = {
        'include': [
            dict(
                shard=i//20+1,
                dates=','.join(selected[i:i+20])
            )
            for i in range(0, len(selected), 20)
        ]
    }

    a.out.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    a.out.write_bytes(canonical(dict(
        dataset=dataset,
        manifest=manifest,
        selected=selected
    )))

    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        f.write(
            'matrix='+
            json.dumps(matrix, separators=(',', ':'))+
            '\n'
        )

    print(
        'Rebuild plan:',
        dataset,
        len(selected), 'days',
        len(matrix['include']), 'shards'
    )


def verify_plan(p):

    if p['dataset'] != sha(canonical(p['manifest']))[:24]:
        raise ValueError('Dataset ID mismatch')

    if (
        not p['selected']
        or len(set(p['selected'])) != len(p['selected'])
    ):
        raise ValueError('Invalid selection')

    if not set(p['selected']) <= set(p['manifest']['dates']):
        raise ValueError('Selection outside source dates')


def rebuild(a):

    p = load(a.plan)

    verify_plan(p)

    m = p['manifest']

    data, files, dates = calendar(a.market)

    if (
        git(a.market, 'rev-parse', 'HEAD') != m['market_commit']
        or git(a.theme, 'rev-parse', 'HEAD') != m['theme_commit']
        or sha(Path(__file__).read_bytes()) != m['replay_sha256']
        or dates != m['dates']
    ):
        raise ValueError('Pinned input mismatch')

    targets = a.dates.split(',')

    if (
        len(targets) != len(set(targets))
        or not set(targets) <= set(p['selected'])
    ):
        raise ValueError('Invalid shard')

    sys.path.insert(
        0,
        str((a.market / 'scripts').resolve())
    )

    import numpy as np
    import pandas as pd

    from dashboard_v2 import classify
    from rs_metrics import build_period_rs, as_number
    from rs_changes import build_rs_changes
    from rs_line import build_rs_line
    from sector_mapping import load_sector_mapping
    from sector_periods import build_sector_periods
    from sector_rotation import build_sector_rotation

    from sector_breadth import (
        build_breadth_flags,
        build_sector_breadth,
        eligible
    )

    from sector_breadth_changes import build_breadth_changes
    from theme_auto import RULES

    from theme_metrics import (
        read_snapshot,
        build_theme_metrics,
        audit
    )

    from theme_breadth import (
        weighted_rank,
        vcp_flag,
        build,
        verify
    )

    if (
        np.__version__ != m['numpy']
        or pd.__version__ != m['pandas']
    ):
        raise ValueError('Dependency version mismatch')

    names = {
        t: x[0] for t, x in RULES.items()
    }

    theme_date, membership = read_snapshot(
        a.theme, names
    )

    meta = load(data / 'metadata.json')
    aux = load(data / 'aux.json')

    benchmark = pd.Series(
        {d: x.get('kospi') for d, x in aux.items()},
        dtype=float
    )

    fields = [
        'key','code','name','market',
        'close','high','low',
        'volume','value','shares','change'
    ]

    @lru_cache(maxsize=275)
    def frame(d):

        f = pd.read_csv(
            files[d],
            usecols=fields,
            dtype={'key':str,'code':str}
        )

        if f.empty or f['key'].duplicated().any():
            raise ValueError(
                'Invalid source snapshot: '+d
            )

        return f.assign(date=d)

    for target in targets:

        i = dates.index(target)

        win = dates[max(0,i-274):i+1]

        df = pd.concat(
            [frame(d) for d in win],
            ignore_index=True
        )

        latest = (
            frame(target).copy()
            .set_index('key',drop=False)
        )

        # Metadata only when it actually belongs to this date.

        info = (
            meta['items']
            if meta['date']==target
            else {}
        )

        latest['kind'] = [
            classify(r,info)[0]
            for r in latest.to_dict('records')
        ]

        keys = latest.index

        def matrix(c):
            return (
                df.pivot(
                    index='date',
                    columns='key',
                    values=c
                )
                .reindex(index=win)
                .astype(float)
            )

        (
            close, high, low,
            volume, value,
            shares, change
        ) = (
            matrix(c)
            for c in (
                'close','high','low',
                'volume','value',
                'shares','change'
            )
        )

        close = close.where(close>0)

        prev = close.shift()
        ref = close-change

        ratio = (ref/prev).where(
            (ref>0)&(prev>0)
        )

        mismatch = (ratio-1).abs()>0.005

        changed = (
            shares/shares.shift()-1
        ).abs()>0.005

        known = mismatch&changed

        unknown = (
            (mismatch&~changed)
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

        extra = dict(
            scale=scale,
            known=known,
            high=high.where(high>0)*scale,
            low=low.where(low>0)*scale
        )

        active = latest['volume'].fillna(0)>0

        ordinary = latest['kind'].str.startswith(
            '보통주'
        )

        rank = weighted_rank(
            adj,unknown,active,ordinary
        )

        rs = build_period_rs(
            adj,unknown,
            active&ordinary,
            latest.market
        )

        changes,_ = build_rs_changes(
            adj,unknown,volume,
            ordinary,rank
        )

        base = benchmark.reindex(win)

        line = build_rs_line(
            adj,unknown,
            active&ordinary,base
        )

        mapping = load_sector_mapping(
            data/'sectors.csv',
            latest.to_dict('records')
        )

        stocks = [
            dict(
                key=k,
                code=latest.at[k,'code'],
                name=latest.at[k,'name'],
                market=latest.at[k,'market'],
                kind=latest.at[k,'kind'],
                active=bool(active[k]),
                sector=mapping.get(
                    latest.at[k,'code'],
                    '미분류'
                ),
                rs=as_number(rank[k]),
                **rs[k],
                **changes[k],
                **line[k]
            )
            for k in keys
        ]

        flags = build_breadth_flags(
            stocks,adj,unknown
        )

        valid_vcp = {}

        for s in stocks:

            k = s['key']

            s['breadth_flags'] = flags[k]

            v = (
                vcp_flag(
                    k,len(win),s['rs'],
                    adj,unknown,volume,
                    value,extra
                )
                if eligible(s)
                else None
            )

            s['vcp_state'] = (
                {'status':'READY'}
                if v is True
                else None
            )

            valid_vcp[k] = v is not None

        periods = build_sector_periods(stocks)

        rotation = build_sector_rotation(
            stocks,adj,unknown,volume,value
        )

        breadth = build_sector_breadth(stocks)

        history = build_breadth_changes(
            stocks,adj,unknown,volume,base
        )

        sectors = []

        for sec in sorted(periods):

            b = breadth[sec]

            b['vcp_ready_valid'] = sum(
                valid_vcp[s['key']]
                for s in stocks
                if s['sector']==sec
            )

            if not b['vcp_ready_valid']:
                b['vcp_ready_count'] = None

            if b['active_count'] != periods[sec]['active_count']:
                raise ValueError(
                    'Sector active count mismatch'
                )

            sectors.append(dict(
                sector=sec,
                **periods[sec],
                **rotation[sec],
                breadth=b,
                breadth_changes=history[sec]
            ))

        # Exclude ambiguous code reuse or name changes
        # rather than guessing.

        by = {
            s['key']:s for s in stocks
        }

        members = [
            r for r in membership
            if r['key'] in by
            and r['name']==by[r['key']]['name']
            and r['market']==by[r['key']]['market']
        ]

        scopes,dropped = build_theme_metrics(
            stocks,adj,unknown,
            volume,value,members,names
        )

        audit(scopes,win)

        build(
            stocks,adj,unknown,
            volume,value,scopes,
            base,extra
        )

        verify(scopes)

        record = dict(
            dataset=p['dataset'],
            schema_version=1,
            basis=BASIS,
            market_date=target,
            lookback_sessions=len(win),
            stock_count=len(stocks),
            theme_snapshot_date=theme_date,

            classification_basis=(
                'exact_date_metadata'
                if info
                else 'historical_name_code_heuristic'
            ),

            sector_mapping_basis=(
                'fixed_current_dart_exact_name_market'
            ),

            theme_mapping_basis=(
                'fixed_current_theme_exact_name_market'
            ),

            vcp_basis=(
                'historical_theme_vcp_flag_not_live_state_equivalence'
            ),

            unmapped_active=sum(
                s['active']
                and s['kind'].startswith('보통주')
                and s['sector']=='미분류'
                for s in stocks
            ),

            excluded_theme_pairs=(
                len(membership)-len(members)
            ),

            theme_dropped=dropped,
            sectors=sectors,
            themes=scopes
        )

        b = canonical(record)

        path = a.out/(target+'.json.gz')

        path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with path.open('xb') as f:

            f.write(gzip.compress(
                canonical(dict(
                    data=record,
                    content_sha256=sha(b)
                )),
                mtime=0
            ))

        print(
            'Rebuilt:',
            target,
            len(sectors),
            len(names)*len(scopes),
            flush=True
        )

    print(
        'Rebuild shard: PASS',
        len(targets)
    )


def read_record(path,dataset):

    x = json.loads(
        gzip.decompress(path.read_bytes())
    )

    d = x['data']

    if (
        sha(canonical(d))!=x['content_sha256']
        or d['dataset']!=dataset
        or d['basis']!=BASIS
        or d['market_date']+'.json.gz'!=path.name
    ):
        raise ValueError(
            'Invalid rebuilt file: '+str(path)
        )

    day(d['market_date'])

    return x['content_sha256']


def merge(a):

    p = load(a.plan)

    verify_plan(p)

    expected = {
        d+'.json.gz'
        for d in p['selected']
    }

    files = {
        f.name:f
        for f in a.incoming.glob('*.json.gz')
    }

    if set(files)!=expected:
        raise ValueError(
            'Incomplete shard results'
        )

    root = (
        a.store/'datasets'/p['dataset']
    )

    manifest = root/'manifest.json'

    if (
        manifest.exists()
        and load(manifest)!=p['manifest']
    ):
        raise ValueError('Manifest conflict')

    for name,src in sorted(files.items()):

        h = read_record(src,p['dataset'])

        dest = root/'days'/name

        if (
            dest.exists()
            and read_record(dest,p['dataset'])!=h
        ):
            raise ValueError(
                'Immutable archive conflict: '+name
            )

    root.mkdir(
        parents=True,
        exist_ok=True
    )

    if not manifest.exists():

        manifest.write_bytes(
            canonical(p['manifest'])
        )

    for name,src in sorted(files.items()):

        dest = root/'days'/name

        dest.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        if not dest.exists():

            with dest.open('xb') as f:
                f.write(src.read_bytes())

        read_record(dest,p['dataset'])

    print(
        'Rebuild merge: PASS',
        len(files),'days'
    )

    print(
        'Dataset:',
        p['dataset'],
        'total',
        len(list(
            (root/'days').glob('*.json.gz')
        ))
    )


def main():

    p = argparse.ArgumentParser()

    sub = p.add_subparsers(
        dest='cmd',
        required=True
    )

    q = sub.add_parser('plan')

    q.add_argument(
        '--market',type=Path,required=True
    )

    q.add_argument(
        '--theme-ref',required=True
    )

    q.add_argument(
        '--mode',
        choices=['pilot','full'],
        required=True
    )

    q.add_argument(
        '--out',type=Path,required=True
    )

    q.set_defaults(fn=plan)

    q = sub.add_parser('build')

    for name in (
        'market','theme','plan','out'
    ):
        q.add_argument(
            '--'+name,type=Path,required=True
        )

    q.add_argument(
        '--dates',required=True
    )

    q.set_defaults(fn=rebuild)

    q = sub.add_parser('merge')

    for name in (
        'plan','incoming','store'
    ):
        q.add_argument(
            '--'+name,type=Path,required=True
        )

    q.set_defaults(fn=merge)

    a = p.parse_args()

    a.fn(a)


if __name__=='__main__':
    main()
