
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd

from vcp_v2 import detect_vcp_v2
from vcp_state import classify_vcp_state
from vcp_score import build_vcp_score

HORIZONS = (5, 10, 21, 63)
COST = .0015
WARMUP = 253

FIELDS = (
    'close','open','high','low',
    'volume','value','shares','change'
)


def load_history(root, classify):
    paths = sorted(
        (root/'days').glob('*.csv.gz')
    )

    dates = [p.name[:8] for p in paths]

    if not dates or len(set(dates)) != len(dates):
        raise ValueError(
            'Missing or duplicate snapshot dates'
        )

    holidays = set(
        json.loads(
            (root/'holidays.json').read_text()
        )
    )

    expected = {
        d.strftime('%Y%m%d')
        for d in pd.bdate_range(dates[0],dates[-1])
    } - holidays

    missing = sorted(expected-set(dates))

    if missing:
        raise ValueError(
            f'Unresolved weekday gaps: {missing[:20]}'
        )

    frames = []

    for p,day in zip(paths,dates):
        f = pd.read_csv(
            p,
            dtype={'key':str,'code':str},
            usecols=['key','code','name',*FIELDS]
        )

        f['date'] = day
        frames.append(f)

    df = pd.concat(frames,ignore_index=True)
    del frames

    labels = df[
        ['key','code','name']
    ].drop_duplicates().copy()

    labels['ordinary'] = [
        classify(r,{})[0].startswith('보통주')
        for r in labels.to_dict('records')
    ]

    df = df.merge(
        labels,
        on=['key','code','name'],
        validate='many_to_one'
    )

    keys = sorted(df.key.unique())

    raw = {
        c:df.pivot(
            index='date',columns='key',values=c
        ).reindex(
            index=dates,columns=keys
        ).astype(float)

        for c in (*FIELDS,'ordinary')
    }

    return dates,keys,raw


def quality_mask(raw):
    """Audit-equivalent row mask; absence is not an invalid-volume row."""
    o,h,l,c,v,t = (raw[k] for k in
                  ('open','high','low','close','volume','value'))
    present = raw['ordinary'].notna()
    positive = lambda x: np.isfinite(x) & (x > 0)
    bad_active = ((v > 0) & (
        ~(positive(o) & positive(h) & positive(l) & positive(c) & positive(t))
        | (h < o) | (h < l) | (h < c)
        | (l > o) | (l > c)))
    return present & (~np.isfinite(v) | (v < 0) | bad_active)


def quality_report(dates, keys, frames, bad):
    """Preserve original values and identify exclusions without modifying files."""
    rows = []
    for i,k in zip(*np.where(bad)):
        row = {'day':dates[i], 'key':keys[k]}
        for field in FIELDS:
            x = float(frames[field].iat[i,k])
            row[field] = x if np.isfinite(x) else None
        row['ordinary'] = bool(frames['ordinary'].iat[i,k] == 1)
        row['rs_lookback_last_day'] = dates[min(i+252,len(dates)-1)]
        row['vcp_lookback_last_day'] = dates[min(i+89,len(dates)-1)]
        rows.append(row)
    return rows

def prepare(raw):
    quality_bad = quality_mask(raw)
    c = raw['close'].where(raw['close']>0)

    prev = c.shift()
    ref = c-raw['change']

    ratio = (ref/prev).where(
        (ref>0)&(prev>0)
    )

    mismatch = (ratio-1).abs()>.005

    # STEP 10-B3
    # Corporate action classification

    shares = raw['shares']
    prior = shares.shift()

    share_ratio = (shares / prior).where(
        (shares > 0) & (prior > 0)
    )

    changed = (share_ratio - 1).abs() > .005

    inverse = mismatch & changed & (
        (ratio * share_ratio - 1).abs() <= .01
    )

    mixed = mismatch & changed & ~inverse

    no_ref = ratio.isna() & (
        (c / prev - 1).abs() > .35
    )

    # Proxy adjustment only.
    # Corporate actions remain unconfirmed.

    known = inverse

    unknown = (
        (mismatch & ~inverse)
        | no_ref
    )

    print("STEP 10-B3", {
        "INVERSE": int(
            inverse.to_numpy().sum()
        ),
        "MIXED": int(
            mixed.to_numpy().sum()
        ),
        "REF_ONLY": int(
            (mismatch & ~changed).to_numpy().sum()
        ),
        "NO_REF": int(
            no_ref.to_numpy().sum()
        )
    }, flush=True)

    # Forward cumulative adjustment.
    # No future corporate-action factors.

    factor = ratio.where(
        known,1.
    ).cumprod()

    C = c/factor

    H = raw['high'].where(
        (raw['high']>0) & ~quality_bad
    )/factor

    L = raw['low'].where(
        (raw['low']>0) & ~quality_bad
    )/factor

    V = raw['volume']*factor

    out = dict(
        C=C,
        H=H,
        L=L,
        V=V,
        F=factor,
        known=known,
        unknown=unknown,
        quality_bad=quality_bad,

        hi=H.rolling(
            252,min_periods=252
        ).max(),

        lo=L.rolling(
            252,min_periods=252
        ).min()
    )

    for w in (50,150,200):
        out[f'm{w}'] = C.rolling(
            w,min_periods=w
        ).mean()

    return {
        k:v.to_numpy()
        for k,v in out.items()
    }



def ranks_at(i, raw, a):
    c = a['C']

    eligible = (
        (raw['volume'][i]>0)
        &(raw['ordinary'][i]==1)
    )

    valid = (
        np.isfinite(c[i-252:i+1]).all(axis=0)
        & (c[i-252:i+1]>0).all(axis=0)
        & ~a['unknown'][i-252:i+1].any(axis=0)
        & ~a['quality_bad'][i-252:i+1].any(axis=0)
        & eligible
    )

    with np.errstate(
        divide='ignore',invalid='ignore'
    ):
        p = [c[i-63*j] for j in range(5)]

        score = (
            .4*(p[0]/p[1]-1)
            +.2*(p[1]/p[2]-1)
            +.2*(p[2]/p[3]-1)
            +.2*(p[3]/p[4]-1)
        )

    s = pd.Series(
        np.where(
            valid&np.isfinite(score),
            score,
            np.nan
        )
    )

    n = s.count()

    return (
        ((s.rank(method='average')-1)
            *98/(n-1)+1).round()
        if n>1
        else s.where(s.isna(),50)
    ).to_numpy()


def groups(v1,p,t,q,day):
    out = set()

    if v1 and p:
        out.add('V1_V2_BOTH')

    elif v1:
        out.add('V1_ONLY')

    elif p:
        out.add('V2_ONLY')

    if v1:
        out.add('V1_PATTERN')

        if v1['status']=='VCP 후보':
            out.add('V1_CANDIDATE')

        if v1['status']=='돌파 확인(거래량)':
            out.add('V1_BREAKOUT')

    if p:
        out.add('V2_PATTERN')

        out.add(
            'V2_QUALITY_PASS'
            if p['quality_pass']
            else 'V2_QUALITY_FAIL'
        )

        score=q['total']

        out.add(
            'V2_SCORE_80_PLUS'
            if score>=80 else
            'V2_SCORE_60_79'
            if score>=60 else
            'V2_SCORE_BELOW_60'
        )

        if t['status']=='READY':
            out.add('V2_READY')

        if (
            t['event_type']=='cross'
            and t['event_date']==day
            and t['status'] in (
                'BREAKOUT_CONFIRMED',
                'BREAKOUT_UNCONFIRMED'
            )
        ):
            confirmed=t['volume_confirmed']

            out.add(
                'V2_BREAKOUT_VOLUME'
                if confirmed is True else
                'V2_BREAKOUT_LOW_VOLUME'
                if confirmed is False else
                'V2_BREAKOUT_UNKNOWN_VOLUME'
            )

    return out


def signals_at(i, dates, raw, a, legacy):
    rs = ranks_at(i,raw,a)
    hits = {}

    for k in np.flatnonzero(rs>=70):

        f = a['F'][i,k]

        c = round(float(raw['close'][i,k]),2)

        m50,m150,m200,h,l = [
            round(float(a[x][i,k]*f),2)
            for x in ('m50','m150','m200','hi','lo')
        ]

        old200 = a['m200'][i-20,k]*f

        if not (
            c>m150
            and c>m200
            and m150>m200
            and m200>old200
            and m50>max(m150,m200)
            and c>m50
            and c>=1.3*l
            and c>=.75*h
            and h>0
            and l>0
        ):
            continue

        hits[(int(k),'TREND_TEMPLATE')] = dict(
            rs=float(rs[k]),
            score=None,
            quality=None,
            state=None
        )

        sl = slice(i-89,i+1)

        if (a['known'][sl,k].any()
                or a['quality_bad'][sl,k].any()):
            continue

        hd = a['H'][sl,k]*f
        ld = a['L'][sl,k]*f
        vd = a['V'][sl,k]/f
        cd = a['C'][sl,k]*f

        prev = round(float(cd[-2]),2)

        v1 = legacy(hd,ld,c,vd,prev)

        p=t=q=None

        if not a['unknown'][sl,k].any():

            p=detect_vcp_v2(
                dates[sl],
                hd,ld,vd,
                raw['value'][sl,k]
            )

            if p:

                if not (
                    np.isfinite(cd).all()
                    and np.isfinite(vd).all()
                    and (vd>=0).all()
                ):
                    raise ValueError(
                        'Invalid state history'
                    )

                points=[
                    [
                        d,None,None,None,
                        round(float(x),2),
                        round(float(v),0)
                    ]

                    for d,x,v in zip(
                        dates[sl],cd,vd
                    )
                ]

                t=classify_vcp_state(p,points)

                q=build_vcp_score(
                    p,t,float(rs[k])
                )

        for g in groups(v1,p,t,q,dates[i]):

            hits[(int(k),g)] = dict(
                rs=float(rs[k]),
                score=q['total'] if q else None,
                quality=p['quality_pass'] if p else None,
                state=t['status'] if t else None
            )

    return hits


def outcome(i,k,h,raw,a):
    start,end=i+1,i+h

    def result(status,r=None,mae=None):
        return dict(
            status=status,
            return_pct=r,
            mae_pct=mae
        )

    n=len(raw['close'])

    if start>=n:
        return result('censored')

    if a['quality_bad'][start,k]:
        return result('data_quality_entry')

    entry=raw['open'][start,k]

    if not (
        np.isfinite(entry)
        and entry>0
        and raw['volume'][start,k]>0
    ):
        return result('no_entry')

    if end>=n:
        return result('censored')

    sl=slice(start,end+1)

    if a['quality_bad'][sl,k].any():
        return result('data_quality_path')

    if (
        a['known'][sl,k].any()
        or a['unknown'][sl,k].any()
    ):
        return result('corporate_action')

    close=raw['close'][sl,k]
    low=raw['low'][sl,k]
    vol=raw['volume'][sl,k]

    if not all(
        (np.isfinite(x)&(x>0)).all()
        for x in (close,low,vol)
    ):
        return result('missing_path')

    r=100*(
        close[-1]*(1-COST)
        /(entry*(1+COST))-1
    )

    mae=100*(
        min(1.,float(low.min()/entry))-1
    )

    return result(
        'ok',float(r),float(mae)
    )


def replay(dates,keys,raw,a,legacy):
    prev=set()
    events=[]

    for i in range(WARMUP-1,len(dates)):

        hits=signals_at(
            i,dates,raw,a,legacy
        )

        for k,g in sorted(hits.keys()-prev):

            row=dict(
                date=dates[i],
                key=keys[k],
                cohort=g,
                **hits[k,g]
            )

            for h in HORIZONS:

                row.update({
                    f'{f}_{h}':v

                    for f,v in outcome(
                        i,k,h,raw,a
                    ).items()
                })

            events.append(row)

        prev=set(hits)

        if i%50==0 or i==len(dates)-1:
            print(
                'VCP replay:',
                dates[i],
                'events=',len(events),
                flush=True
            )

    return events


def summarize(events):
    out=[]

    if not events:
        return out

    df=pd.DataFrame(events)

    for g,rows in df.groupby('cohort'):

        splits=[
            ('ALL',rows)
        ]+list(
            rows.groupby(rows.date.str[:4])
        )

        for year,r in splits:

            for h in HORIZONS:

                status=r[f'status_{h}']

                ok=r[status=='ok']

                v=ok[f'return_pct_{h}']
                m=ok[f'mae_pct_{h}']

                out.append(dict(
                    cohort=g,
                    year=year,
                    horizon=h,
                    signals=len(r),
                    n=len(ok),

                    no_entry=int(
                        (status=='no_entry').sum()
                    ),

                    censored=int(
                        (status=='censored').sum()
                    ),

                    corporate_action=int(
                        (status=='corporate_action').sum()
                    ),

                    missing_path=int(
                        (status=='missing_path').sum()
                    ),

                    data_quality_entry=int(
                        (status=='data_quality_entry').sum()
                    ),
                    data_quality_path=int(
                        (status=='data_quality_path').sum()
                    ),

                    mean_pct=float(v.mean())
                        if len(v) else None,

                    median_pct=float(v.median())
                        if len(v) else None,

                    win_pct=float((v>0).mean()*100)
                        if len(v) else None,

                    mean_mae_pct=float(m.mean())
                        if len(m) else None,

                    mae_le_minus5_pct=float(
                        (m<=-5).mean()*100
                    ) if len(m) else None
                ))

    return out


def main():
    from dashboard_v2 import classify, vcp

    ap=argparse.ArgumentParser()

    ap.add_argument(
        '--data',type=Path,
        default=Path('data/v2')
    )

    ap.add_argument(
        '--out',type=Path,
        default=Path('vcp-backtest-output')
    )

    args=ap.parse_args()

    dates,keys,frames=load_history(
        args.data,classify
    )

    if len(dates)<WARMUP:
        raise ValueError('253 sessions required')

    a=prepare(frames)
    issues=quality_report(dates,keys,frames,a['quality_bad'])

    raw={
        k:v.to_numpy()
        for k,v in frames.items()
    }

    del frames

    events=replay(
        dates,keys,raw,a,vcp
    )

    summary=summarize(events)

    args.out.mkdir(
        parents=True,exist_ok=True
    )

    pd.DataFrame(events).to_csv(
        args.out/'events.csv',
        index=False,
        encoding='utf-8-sig'
    )

    pd.DataFrame(summary).to_csv(
        args.out/'summary.csv',
        index=False,
        encoding='utf-8-sig'
    )

    (args.out/'ohlcv_quarantine.json').write_text(
        json.dumps(issues,ensure_ascii=False,indent=2,allow_nan=False),
        encoding='utf-8'
    )

    meta=dict(
        first=dates[0],
        last=dates[-1],
        first_signal_date=dates[252],
        sessions=len(dates),
        historical_keys=len(keys),
        events=len(events),
        horizons=HORIZONS,
        cost_each_side=COST,
        classification='historical name/code heuristic',
        entry='next session open; exit horizon session close',
        exclusions='no entry, missing path, corporate actions, incomplete horizon, data quality entry/path',
        quality_issue_count=len(issues),
        quality_policy='No raw edits; exclude present invalid OHLCV rows from 253-session RS and VCP signals; classify affected fills and holding paths separately',
        quality_scope='Historical VCP event study only; live dashboard unchanged',
        quality_bias='Outcome exclusions are ex-post; requalification after a quality gap can begin a new cohort episode',
        strict_pit_certified=False,
        dedup='first day of contiguous cohort membership',
        first_scan='first eligible signal day may be an already existing episode',
        note='Exploratory event study, not portfolio returns; overlapping observations'
    )

    (args.out/'metadata.json').write_text(
        json.dumps(
            meta,ensure_ascii=False,indent=2
        ),
        encoding='utf-8'
    )

    print(
        json.dumps(meta,ensure_ascii=False),
        flush=True
    )

    for r in summary:

        if r['year']=='ALL' and r['horizon']==21:
            print(r,flush=True)


if __name__=='__main__':
    main()
