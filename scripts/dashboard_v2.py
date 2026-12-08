#!/usr/bin/env python3
"""Daily KRX dashboard. No LLM/API key for AI. KRX credentials from environment only."""
import argparse, datetime as dt, gzip, io, json, math, os, re, time, urllib.parse, urllib.request, urllib.error
from pathlib import Path
import numpy as np
import pandas as pd
from market_sentiment import build_market_sentiment
from audit_trading_calendar import HISTORY_START
from data_freshness import build_freshness
from krx_api import KRXError, request_rows
from rs_metrics import build_period_rs, as_number
from rs_changes import build_rs_changes
from rs_line import build_rs_line
from listing_history import build_listing_history
from vcp_v2 import detect_vcp_v2
from vcp_state import classify_vcp_state, print_vcp_states
from vcp_score import build_vcp_score
from sector_mapping import load_sector_mapping
from sector_periods import build_sector_periods
from sector_rotation import build_sector_rotation
from sector_breadth_changes import build_breadth_changes
from theme_dashboard import build_dashboard_themes
from sector_breadth import (
    build_breadth_flags,
    build_sector_breadth
)
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'data/v2'; DAYS=DATA/'days'; WEB=ROOT/'web/data'
BASE='https://data-dbg.krx.co.kr/svc/apis/'; KST=dt.timezone(dt.timedelta(hours=9))
MARKETS={'KOSPI':'stk','KOSDAQ':'ksq'}; COLS={'close':'TDD_CLSPRC','open':'TDD_OPNPRC','high':'TDD_HGPRC','low':'TDD_LWPRC','volume':'ACC_TRDVOL','value':'ACC_TRDVAL','cap':'MKTCAP','shares':'LIST_SHRS','change':'CMPPREVDD_PRC','pct':'FLUC_RT'}

def dump(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf8'); tmp.replace(path)
def load(path,default): return json.loads(path.read_text(encoding='utf8')) if path.exists() else default
def num(v):
    try:
        a=float(str(v).replace(',','').replace('−','-'));return a if math.isfinite(a) else None
    except (ValueError,TypeError):return None
def request(endpoint, day):
    key = os.environ.get('KRX_API_KEY', '').strip()

    return request_rows(
        BASE, endpoint, day, key
    )
def code_of(r):
    c=str(r.get('ISU_SRT_CD') or r.get('ISU_CD') or '').strip().upper();return c if re.fullmatch('[0-9A-Z]{6}',c) else ''
def stock_rows(day):
    raw = {
        m: request(f'sto/{prefix}_bydd_trd', day)
        for m, prefix in MARKETS.items()
    }

    counts = {
        m: len(items)
        for m, items in raw.items()
    }

    print(
        'KRX market response:', day, counts,
        flush=True
    )

    # Both markets empty: unresolved, not a holiday.
    if not any(raw.values()):
        return None

    if any(len(v) < 500 for v in raw.values()):
        raise KRXError(
            'incomplete_market', 'stock_pair', day
        )

    rows = []
    seen = set()

    for market, items in raw.items():
        for r in items:
            c = code_of(r)

            if not c:
                raise KRXError(
                    'invalid_stock_code', market, day
                )

            k = market + ':' + c

            if k in seen:
                raise KRXError(
                    'duplicate_stock', market, day
                )

            seen.add(k)

            row = {
                'key': k,
                'market': market,
                'code': c,
                'name': str(r.get('ISU_NM', '')),
                'board': str(r.get('SECT_TP_NM', ''))
            }

            row.update({
                k: num(r.get(v))
                for k, v in COLS.items()
            })

            rows.append(row)

    if sum((r['close'] or 0) > 0 for r in rows) < 1000:
        raise KRXError(
            'invalid_close_coverage',
            'stock_pair', day
        )

    return rows

def snapshot(day,rows):
    DAYS.mkdir(parents=True,exist_ok=True); path=DAYS/(day+'.csv.gz');tmp=path.with_suffix('.tmp')
    pd.DataFrame(rows).to_csv(tmp,index=False,compression={'method':'gzip','mtime':0},encoding='utf8');tmp.replace(path)
AUX_SOURCES = {
    'kospi': ('idx/kospi_dd_trd', '코스피'),
    'vkospi': ('idx/drvprod_dd_trd', '코스피200변동성지수'),
    'bond': ('etp/etf_bydd_trd', 'KODEX국고채3년')
}


def aux_valid(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


def fetch_aux(day, disabled, failures, attempted, fields=None):
    out = {}
    fields = set(AUX_SOURCES) if fields is None else set(fields)

    for field, (endpoint, name) in AUX_SOURCES.items():
        if (field not in fields or field in disabled
                or (day, field) in attempted):
            continue

        attempted.add((day, field))

        try:
            rows = request(endpoint, day)

        except Exception as e:
            failures[field] = failures.get(field, 0) + 1

            blocked = (
                isinstance(e, KRXError)
                and e.code in (
                    'authorization',
                    'missing_credentials',
                    'rate_limited'
                )
            )

            if blocked or failures[field] >= 3:
                disabled.add(field)
                print('Aux source paused:', field, flush=True)

            print(
                'Aux request failed:', day, field,
                str(e) if isinstance(e, KRXError)
                else type(e).__name__,
                flush=True
            )
            continue

        failures[field] = 0

        try:
            matches = [
                r for r in rows
                if ''.join(str(
                    r.get('IDX_NM') or r.get('ISU_NM') or ''
                ).split()).upper() == name.upper()
            ]

            if field == 'bond':
                matches = [
                    r for r in matches
                    if '114260' in str(
                        r.get('ISU_CD') or r.get('ISU_SRT_CD')
                    )
                ]

            if len(matches) != 1:
                raise ValueError('missing or ambiguous instrument')

            value = num(
                matches[0].get('CLSPRC_IDX')
                or matches[0].get('TDD_CLSPRC')
            )

            if not aux_valid(value):
                raise ValueError('invalid index price')

            out[field] = value

        except (ValueError, TypeError, AttributeError):
            print(
                'Aux observation unavailable:',
                day, field, flush=True
            )

    return out


def recover_aux(aux, disabled, failures, attempted, budget=10):
    path = DATA / 'aux_retry_state.json'
    previous = load(path, {})
    now_s = dt.datetime.now(KST).isoformat(timespec='seconds')

    available = sorted(
        p.name[:8] for p in DAYS.glob('*.csv.gz')
    )

    latest = available[-1] if available else ''

    missing = [
        (d, f) for d in available for f in AUX_SOURCES
        if not aux_valid(aux.get(d, {}).get(f))
    ]

    def pair_key(pair):
        return ':'.join(pair)

    state = {
        pair_key(p): previous[pair_key(p)]
        for p in missing
        if pair_key(p) in previous
    }

    for p in missing:
        if p in attempted:
            state[pair_key(p)] = now_s

    missing.sort(key=lambda p: (
        p[0] != latest,
        state.get(pair_key(p), ''),
        p[0],
        p[1]
    ))

    calls = recovered = 0

    for day, field in missing:
        if calls >= budget:
            break

        if field in disabled or (day, field) in attempted:
            continue

        got = fetch_aux(
            day, disabled, failures, attempted, {field}
        )

        calls += 1
        k = pair_key((day, field))

        if field in got:
            aux.setdefault(day, {})[field] = got[field]
            dump(DATA / 'aux.json', aux)
            state.pop(k, None)
            recovered += 1

            print('Aux recovered:', day, field, flush=True)

        else:
            state[k] = now_s

    if state != previous or not path.exists():
        dump(path, state)

    print('Aux missing before:', len(missing), flush=True)
    print('Aux recovery requests:', calls, '/', budget, flush=True)
    print('Aux recovered fields:', recovered, flush=True)
    print('Aux missing after:', len(missing) - recovered, flush=True)
    print('Aux paused sources:', sorted(disabled), flush=True)

def metadata(day):
    path = DATA / 'metadata_cache.json'
    cache = load(path, {})
    now = dt.datetime.now(KST)
    result = {}

    for m, p in MARKETS.items():
        state = cache.setdefault(m, {})

        # Reuse verified same-date metadata
        if state.get('date') == day and state.get('items'):
            result.update(state['items'])
            print('Metadata cache hit:', m, day, flush=True)
            continue

        # Avoid repeated authorization failures
        if state.get('retry_after', '') > now.isoformat(timespec='seconds'):
            print('Metadata cooldown:', m, state['retry_after'], flush=True)
            continue

        try:
            rows = request(f'sto/{p}_isu_base_info', day)
            items = {}

            for r in rows:
                c = code_of(r)
                if not c:
                    continue

                k = m + ':' + c
                if k in items:
                    raise RuntimeError('duplicate instrument code')

                items[k] = {
                    'kind': str(r.get('KIND_STKCERT_TP_NM') or '').strip(),
                    'group': str(r.get('SECUGRP_NM') or '').strip()
                }

            if len(items) < 500 or not any(x['kind'] for x in items.values()):
                raise RuntimeError('insufficient instrument classification')

            cache[m] = {
                'date': day,
                'items': items
            }

            result.update(items)

            print('Metadata verified:', m, day, len(items), flush=True)

        except Exception as e:
            if isinstance(e, RuntimeError) and str(e).endswith((' HTTP 401', ' HTTP 403')):
                state['retry_after'] = (
                    now + dt.timedelta(hours=24)
                ).isoformat(timespec='seconds')

                print('Metadata authorization failure:', m, str(e), flush=True)
            else:
                print('Optional instrument classification unavailable', m, type(e).__name__, flush=True)

    if cache != load(path, {}):
        dump(path, cache)

    return result

def classify(row,meta):
    name=str(row['name']);c=str(row['code']);m=meta.get(row['key'],{});kind=m.get('kind','');group=m.get('group','')
    if '스팩' in name or '기업인수목적' in name or 'SPAC' in name.upper() or '리츠' in name or any(x in group.upper() for x in ('ETF','ETN','REIT')):return '제외', '종목명/증권구분'
    if kind:return ('보통주' if '보통' in kind else '제외'),'KRX 종목기본정보'
    if re.search(r'(우[BC]?|[0-9]+우[BC]?)$',name) or (c.isdigit() and c[-1]!='0'):return '제외 추정','코드/종목명 추정'
    return '보통주 추정','코드/종목명 추정'

def collect(backfill,refresh=False):
    DATA.mkdir(parents=True,exist_ok=True); DAYS.mkdir(exist_ok=True)
    today=dt.datetime.now(KST).date(); today_s=today.strftime('%Y%m%d'); aux=load(DATA/'aux.json',{}); holidays=set(load(DATA/'holidays.json',[]));disabled=set(); attempts=0
    history_days = (today - HISTORY_START).days + 1

    dates = [
        today - dt.timedelta(days=i)
        for i in range(history_days)
    ]

    dates = [
        d.strftime('%Y%m%d')
        for d in dates
        if d.weekday() < 5
    ]

    print(
        'Collection history start:',
        HISTORY_START.strftime('%Y%m%d'),
        flush=True
    )

    print(
        'Collection history calendar days:',
        history_days,
        flush=True
    )
    aux_failures = {}
    aux_attempted = set()

    # Track unresolved KRX trading dates
    pending_path = DATA / 'pending_dates.json'
    pending = load(pending_path, {})

    # Remove dates already resolved or listed as holidays
    for d in list(pending):
        if d in holidays or (DAYS / (d + '.csv.gz')).exists():
            pending.pop(d, None)

    if pending != load(pending_path, {}):
        dump(pending_path, pending)

    def record_pending(day, status, reason):
        now_s = dt.datetime.now(KST).isoformat(timespec='seconds')
        entry = pending.get(day, {})

        pending[day] = {
            'first_seen': entry.get('first_seen', now_s),
            'last_attempt': now_s,
            'attempts': int(entry.get('attempts', 0)) + 1,
            'status': status,
            'reason': reason
        }

        dump(pending_path, dict(sorted(pending.items())))

        print(
            'Pending date:', day,
            'attempts:', pending[day]['attempts'],
            'status:', status,
            flush=True
        )

    # Prioritize completed trading sessions and unresolved dates
    now = dt.datetime.now(KST)
    after_close = now.time() >= dt.time(16, 30)

    eligible_dates = [
        d for d in dates
        if d not in holidays
        and (d != today_s or after_close)
    ]

    candidates = [
        d for d in eligible_dates
        if not (DAYS / (d + '.csv.gz')).exists()
        or (refresh and d == today_s)
    ]

    latest_due = eligible_dates[0] if eligible_dates else None

    priority = [
        d for d in candidates
        if d == latest_due
    ]

    retry = sorted(
        (
            d for d in candidates
            if d in pending and d != latest_due
        ),
        key=lambda d: (
            pending[d].get('last_attempt', ''),
            d
        )
    )

    selected = set(priority + retry)

    ordered_dates = priority + retry + [
        d for d in candidates
        if d not in selected
    ]

    print('Stock collection cutoff: 16:30 KST', flush=True)
    print('Latest eligible session:', latest_due, flush=True)
    print('Pending retry candidates:', len(retry), flush=True)
    print('Stock collection priority:', ordered_dates[:10], flush=True)

    for d in ordered_dates:
        exists = (DAYS / (d + '.csv.gz')).exists()

        if exists and not (refresh and d == today_s):
            continue
        if d in holidays:
            continue
        if attempts >= backfill:
            break

        attempts += 1

        try:
            rows = stock_rows(d)

        except KRXError as e:
            if not exists:
                record_pending(d, e.code, str(e))

            print(
                'KRX stock collection failed:',
                str(e), flush=True
            )

            raise

        except Exception as e:
            if not exists:
                record_pending(
                    d, 'api_error', type(e).__name__
                )

            raise

        if rows is None:
            if not exists:
                record_pending(d, 'no_rows', 'KRX returned no rows')
            else:
                print('Refresh returned no rows; saved snapshot retained:', d, flush=True)

            print(
                'No rows (unconfirmed; will retry on next run):',
                d, flush=True
            )
            continue

        if exists and d == today_s:
            old = pd.read_csv(
                DAYS / (d + '.csv.gz'),
                usecols=['key']
            )
            new = {r['key'] for r in rows}

            if len(new) < .95 * len(old):
                raise RuntimeError(
                    'Same-day refresh lost more than 5% coverage'
                )

        snapshot(d, rows)

        if d in pending:
            pending.pop(d)
            dump(pending_path, dict(sorted(pending.items())))
            print('Pending date recovered:', d, flush=True)

        fields = {
            f for f in AUX_SOURCES
            if not aux_valid(aux.get(d, {}).get(f))
        }

        if refresh and d == today_s:
            fields = set(AUX_SOURCES)

        got = fetch_aux(
            d, disabled, aux_failures, aux_attempted, fields
        )

        aux[d] = {**aux.get(d, {}), **got}
        dump(DATA / 'aux.json', aux)
        dump(DATA / 'holidays.json', sorted(holidays))
        print('Verified', d, len(rows), flush=True)

    dump(DATA / 'holidays.json', sorted(holidays))

    if not pending_path.exists():
        dump(pending_path, pending)

    print('Pending trading dates:', len(pending), flush=True)
    # Recover missing auxiliary data with a separate budget
    recover_aux(
        aux,
        disabled,
        aux_failures,
        aux_attempted,
        budget=10
    )
    available=sorted(p.name[:8] for p in DAYS.glob('*.csv.gz'))
    if not available:raise RuntimeError('No KRX sessions available')
    latest=available[-1]
    previous_meta = load(DATA/'metadata.json', {})
    info = metadata(latest)

    if previous_meta.get('date') == latest:
        info = {**previous_meta.get('items', {}), **info}

    if info:
        new_meta = {'date': latest, 'items': info}
        if new_meta != previous_meta:
            dump(DATA/'metadata.json', new_meta)
            print('Metadata saved:', latest, len(info), flush=True)
        else:
            print('Metadata unchanged:', latest, len(info), flush=True)
    else:
        print('No current metadata; existing file retained', flush=True)
    update_credit(available)


def update_credit(available):
    key = os.environ.get('ECOS_API_KEY', '').strip()
    if not key:
        print('ECOS key missing; previous observations retained', flush=True)
        return

    path = DATA / 'credit.json'
    state_path = DATA / 'credit_fetch_state.json'
    old = load(path, {})
    state = load(state_path, {})
    today = dt.datetime.now(KST).date()
    first, latest = available[0], available[-1]
    today_s = today.isoformat()

    def as_date(s):
        return dt.datetime.strptime(s, '%Y%m%d').date()

    try:
        full_due = (today - dt.date.fromisoformat(state.get('last_full', ''))).days >= 7
    except (ValueError, TypeError):
        full_due = True

    known = [d for d in old if first <= d <= latest and num(old[d]) is not None]
    full = full_due or not known or first < state.get('first', first)

    if (not full and latest in known
            and state.get('checked_on') == today_s
            and state.get('latest') == latest):
        print('ECOS cache hit:', latest, len(old), flush=True)
        return

    start = as_date(first) if full else max(
        as_date(first), as_date(max(known)) - dt.timedelta(days=13)
    )
    end = as_date(latest)
    print('ECOS mode:', 'full' if full else 'incremental', flush=True)
    print('ECOS range:', start.strftime('%Y%m%d'), latest, flush=True)

    try:
        vals = []
        calls = 0
        for series in ('010200000', '010310000'):
            values = {}
            cursor = start
            while cursor <= end:
                stop = min(end, cursor + dt.timedelta(days=899))
                a, b = cursor.strftime('%Y%m%d'), stop.strftime('%Y%m%d')
                url = ('https://ecos.bok.or.kr/api/StatisticSearch/'
                       + urllib.parse.quote(key, safe='')
                       + f'/json/kr/1/1000/817Y002/D/{a}/{b}/{series}')
                calls += 1
                with urllib.request.urlopen(url, timeout=35) as response:
                    obj = json.load(response)
                block = obj['StatisticSearch']
                rows = block['row']
                if not isinstance(rows, list) or not rows:
                    raise RuntimeError('empty ECOS response')
                if int(block.get('list_total_count', len(rows))) != len(rows):
                    raise RuntimeError('incomplete ECOS response')
                for r in rows:
                    d = str(r['TIME'])
                    if not a <= d <= b or d in values:
                        raise RuntimeError('invalid ECOS date')
                    values[d] = num(r['DATA_VALUE'])
                cursor = stop + dt.timedelta(days=1)
            vals.append(values)

        spread = {d: (vals[1][d] - vals[0][d]) * 100
                  for d in vals[0].keys() & vals[1].keys()
                  if vals[0][d] is not None and vals[1][d] is not None}
        if not spread:
            raise RuntimeError('no matched ECOS observations')

        merged = {**old, **spread}
        if merged != old:
            dump(path, dict(sorted(merged.items())))
        new_state = {**state, 'first': first, 'latest': latest,
                     'checked_on': today_s}
        if full:
            new_state['last_full'] = today_s
        if new_state != state:
            dump(state_path, new_state)
        print('ECOS API requests:', calls, flush=True)
        print('ECOS observations:', len(old), '->', len(merged), flush=True)
        print('ECOS latest:', max(merged), flush=True)
        if latest not in merged:
            print('ECOS latest observation pending:', latest, flush=True)
    except Exception as e:
        print('ECOS update failed; previous observations retained:',
              type(e).__name__, flush=True)

def vcp(high,low,close,vol,prev_close=None):
    # Confirm pivots only after 3 subsequent sessions; require alternating high->low, no look-ahead past as-of date.
    h=np.asarray(high[-90:],float);l=np.asarray(low[-90:],float);v=np.asarray(vol[-50:],float)
    if len(h)<90 or not np.isfinite(h).all() or not np.isfinite(l).all() or (h<=0).any() or (l<=0).any() or len(v)<50 or not np.isfinite(v).all() or np.mean(v)<=0:return None
    extrema=[]
    for i in range(3,len(h)-3):
        hi=h[i]==max(h[i-3:i+4]) and h[i]>max(h[i-3:i]);lo=l[i]==min(l[i-3:i+4]) and l[i]<min(l[i-3:i])
        if hi==lo:continue
        typ='H' if hi else 'L';p=h[i] if hi else l[i]
        if extrema and extrema[-1][0]==typ:
            if (typ=='H' and p>extrema[-1][2]) or (typ=='L' and p<extrema[-1][2]):extrema[-1]=(typ,i,p)
        else:extrema.append((typ,i,p))
    legs=[]
    for a,b in zip(extrema,extrema[1:]):
        if a[0]=='H' and b[0]=='L' and b[2]<a[2]:
            depth=100*(a[2]-b[2])/a[2]
            if depth>=2:legs.append((a[1],b[1],float(a[2]),float(depth)))
    if len(legs)<2:return None
    seq=[legs[-1]]
    for leg in reversed(legs[:-1]):
        if leg[3]>seq[0][3] and leg[1]<seq[0][0]:seq.insert(0,leg)
        else:break
        if len(seq)>=4:break
    if len(seq)<2:return None
    pivot=seq[-1][2];dist=(close/pivot-1)*100;dry=float(np.mean(v[-10:])/np.mean(v));vday=float(v[-1]/np.mean(v[-50:-1])) if np.mean(v[-50:-1])>0 else 0
    if dist>5:status='피벗 상회'
    elif -10<=dist<=5 and dry<1:status='VCP 후보'
    else:status='수축 진행 중'
    if 0<dist<=5 and vday>=1.5 and prev_close is not None and prev_close<=pivot:status='돌파 확인(거래량)'
    return {'status':status,'count':len(seq),'depth':[round(x[3],1) for x in seq],'pivot':round(pivot,2),'distance':round(dist,2),'dry':round(dry,2),'volume_ratio':round(vday,2),'legs':[[x[0],x[1]] for x in seq]}

def percentile(series):
    return series.rolling(252,min_periods=252).apply(lambda a:100*(np.sum(a<a[-1])+0.5*np.sum(a==a[-1]))/len(a),raw=True)
def nullable(v,n=2):
    try:return round(float(v),n) if math.isfinite(float(v)) else None
    except (TypeError,ValueError):return None

def build():
    files=sorted(DAYS.glob('*.csv.gz'))
    if not files:raise RuntimeError('No stock history; run collect first')
    # Only contiguous verified sessions; any unqueried weekday breaks the lookback.
    saved={p.name[:8]:p for p in files};holidays=set(load(DATA/'holidays.json',[]));end=dt.datetime.strptime(max(saved),'%Y%m%d').date();usable=[]
    for i in range(1200):
        d=end-dt.timedelta(days=i);s=d.strftime('%Y%m%d')
        if s in saved:usable.append(saved[s])
        elif d.weekday()<5 and s not in holidays:break
    files=sorted(usable); dates=[p.name[:8] for p in files]; last=dates[-1]
    frames=[]
    for p,d in zip(files,dates):
        f=pd.read_csv(p,dtype={'code':str,'key':str},keep_default_na=True);f['date']=d;frames.append(f)
    df=pd.concat(frames,ignore_index=True);latest=frames[-1].copy();meta_info=load(DATA/'metadata.json',{});meta=meta_info.get('items',{}) if meta_info.get('date')==last else {};latest[['kind','class_source']]=pd.DataFrame([classify(r,meta) for r in latest.to_dict('records')],index=latest.index)
    latest=latest.set_index('key',drop=False);keys=latest.index.tolist();allkeys=sorted(df.key.unique());
    def matrix(c):return df.pivot(index='date',columns='key',values=c).reindex(index=dates,columns=allkeys).astype(float)
    close=matrix('close'); high=matrix('high');high=high.where(high>0);low=matrix('low');low=low.where(low>0);op=matrix('open');op=op.where(op>0);volume=matrix('volume');value=matrix('value');shares=matrix('shares');change=matrix('change');
    close=close.where(close>0);prev=close.shift();ref=close-change;ratio=(ref/prev).where((ref>0)&(prev>0));mismatch=(ratio-1).abs()>0.005
    # Approximate reference-price adjustment only when share count changes. Unexplained gaps invalidate screening.
    shares_changed=(shares/shares.shift()-1).abs()>0.005;known=mismatch&shares_changed;unknown=(mismatch&~shares_changed)|((close/prev-1).abs()>0.35)&ratio.isna()
    fac=ratio.where(known,1.0);scale=fac.iloc[::-1].cumprod().iloc[::-1]/fac;adj=close*scale;ah=high*scale;al=low*scale;ao=op*scale;av=volume/scale
    ret=adj.pct_change(fill_method=None);n=len(dates);active=latest['volume'].fillna(0)>0;ordinary=latest['kind'].str.startswith('보통주');eligible=active&ordinary
    # Four non-overlapping quarter returns, 40/20/20/20; require 253 consecutive valid sessions.
    score=pd.Series(np.nan,index=allkeys)
    if n>=253:
        tail=adj.iloc[-253:];valid=tail.notna().all()&~unknown.iloc[-253:].any();p=[adj.iloc[-1-i*63] for i in range(5)];score=(.4*(p[0]/p[1]-1)+.2*(p[1]/p[2]-1)+.2*(p[2]/p[3]-1)+.2*(p[3]/p[4]-1)).where(valid)
    score=score.reindex(keys).where(eligible)
    def rs_rank(s):
        count=s.count()
        return ((s.rank(method='average')-1)*98/max(1,count-1)+1).round() if count>1 else s.where(s.isna(),50)
    rank=rs_rank(score);ranks={m:rs_rank(score.where(latest.market==m)) for m in MARKETS}

    period_rs = build_period_rs(
        adj,
        unknown,
        eligible,
        latest.market
    )

    rs_changes, rs_change_dates = build_rs_changes(
        adj,
        unknown,
        volume,
        ordinary,
        rank
    )

    rs_aux = load(DATA / 'aux.json', {})

    rs_benchmark = pd.Series(
        {
            d: item.get('kospi')
            for d, item in rs_aux.items()
        },
        dtype=float
    ).reindex(dates)

    rs_lines = build_rs_line(
        adj,
        unknown,
        eligible,
        rs_benchmark
    )

    listing_history = build_listing_history(
        df, dates, latest, eligible
    )

    print(
        'New listing candidates:',
        sum(
            x['new_listing_candidate']
            for x in listing_history.values()
        ),
        flush=True
    )
    ma={w:adj.rolling(w,min_periods=w).mean() for w in [20,50,60,150,200]}; hi52=ah.rolling(252,min_periods=252).max().iloc[-1];lo52=al.rolling(252,min_periods=252).min().iloc[-1]
    sectors = load_sector_mapping(
        DATA/'sectors.csv',
        latest.to_dict('records')
    )

    print(
        'Sector mapping:',
        len(sectors), '/', len(latest),
        flush=True
    )
    stocks=[];charts=WEB/'charts';charts.mkdir(parents=True,exist_ok=True)
    for k,r in latest.iterrows():
        c=nullable(r.close);a=adj[k];rs=nullable(rank.get(k),0);h=nullable(hi52[k]);l=nullable(lo52[k]);m={w:nullable(ma[w][k].iloc[-1]) for w in ma};pct=nullable(r.pct);valid_history=bool(rs is not None and all(m[w] is not None for w in [50,150,200]) and n>=220 and pd.notna(ma[200][k].iloc[-21]) and h and l and c)
        checks={}
        if valid_history:
            checks={'주가>150·200일선':c>m[150] and c>m[200],'150일선>200일선':m[150]>m[200],'200일선 상승':m[200]>ma[200][k].iloc[-21],'50일선>150·200일선':m[50]>max(m[150],m[200]),'주가>50일선':c>m[50],'저가 대비 +30%':c>=1.3*l,'고가 대비 -25% 이내':c>=.75*h,'RS≥70':rs>=70}
        passed=bool(checks and all(checks.values()));v=None
        if passed and not known[k].iloc[-90:].any():v=vcp(ah[k].to_numpy(),al[k].to_numpy(),c,av[k].to_numpy(),nullable(a.iloc[-2]))

        v2 = None

        if (
            passed
            and not known[k].iloc[-90:].any()
            and not unknown[k].iloc[-90:].any()
        ):
            v2 = detect_vcp_v2(
                dates,
                ah[k].to_numpy(),
                al[k].to_numpy(),
                av[k].to_numpy(),
                value[k].to_numpy()
            )
        ret3=nullable((a.iloc[-1]/a.iloc[-64]-1)*100) if n>=64 and a.iloc[-64:].notna().all() and not unknown[k].iloc[-64:].any() else None
        stocks.append({'key':k,'code':r.code,'name':r['name'],'market':r.market,'sector':sectors.get(r.code,'미분류'),'kind':r.kind,'class_source':r.class_source,'active':bool(active[k]),'close':c,'pct':pct,'rs':rs,'rs_market':nullable(ranks[r.market].get(k),0),'high_gap':nullable((c/h-1)*100) if c and h else None,'low_gain':nullable((c/l-1)*100) if c and l else None,'ret3':ret3,'value':nullable(r.value/1e8),'cap':nullable(r.cap/1e8),'passed':passed,'failed':[x for x,y in checks.items() if not y] if checks else ['데이터 부족 또는 스크리닝 제외'],'vcp':v,'history':int(a.notna().sum())})
        stocks[-1].update(period_rs[k])
        stocks[-1].update(rs_changes[k])
        stocks[-1].update(rs_lines[k])
        stocks[-1].update(listing_history[k])
        stocks[-1]['vcp_v2'] = v2

        stocks[-1]['rs_weighted_score'] = (
            as_number(score.get(k))
        )
        # Publish per-stock charts only after approved data use; files lazy-loaded by browser.
        relative = (a / rs_benchmark).where(
            ~unknown[k] & rs_benchmark.gt(0)
        )

        j0=max(0,n-252);points=[]
        for i in range(j0,n):
            if pd.isna(a.iloc[i]):continue
            points.append([
                dates[i],
                nullable(ao[k].iloc[i]),
                nullable(ah[k].iloc[i]),
                nullable(al[k].iloc[i]),
                nullable(a.iloc[i]),
                nullable(av[k].iloc[i],0),
                nullable(ma[50][k].iloc[i]),
                nullable(ma[150][k].iloc[i]),
                nullable(ma[200][k].iloc[i]),
                as_number(relative.iloc[i])
            ])
        stocks[-1]['vcp_state'] = classify_vcp_state(
            v2, points
        )

        stocks[-1]['vcp_score'] = build_vcp_score(
            v2,
            stocks[-1]['vcp_state'],
            stocks[-1]['rs']
        )

        dump(charts/(k.replace(':','_')+'.json'),points)
    print_vcp_states(stocks)

    legacy_vcp = [
        s for s in stocks
        if s['vcp'] is not None
    ]

    v2_patterns = [
        s for s in stocks
        if s['vcp_v2'] is not None
    ]

    v2_quality = [
        s for s in v2_patterns
        if s['vcp_v2']['quality_pass']
    ]

    print(
        'VCP comparison:',
        'legacy_patterns=', len(legacy_vcp),
        'legacy_candidates=',
        sum(
            s['vcp']['status'] == 'VCP 후보'
            for s in legacy_vcp
        ),
        'v2_patterns=', len(v2_patterns),
        'v2_quality_pass=', len(v2_quality),
        'overlap=',
        sum(
            s['vcp'] is not None
            for s in v2_patterns
        ),
        flush=True
    )

    for flag in (
        'tight', 'fresh', 'dry',
        'leg_volume', 'liquidity'
    ):
        print(
            'VCP V2 quality:', flag,
            'pass=',
            sum(
                s['vcp_v2']['quality_flags'][flag]
                for s in v2_patterns
            ),
            'fail=',
            sum(
                not s['vcp_v2']['quality_flags'][flag]
                for s in v2_patterns
            ),
            flush=True
        )
    stocks.sort(key=lambda r:(r['rs'] is not None,r['rs'] or 0,r['value'] or 0),reverse=True)
    # Historical universe: all observed KRX stock rows, excludes known current non-common codes; no claim of point-in-time verified classification.
    exclusions=latest.index[~ordinary];histcols=[k for k in allkeys if k not in exclusions];ac=adj[histcols];ar=ret[histcols];vv=value[histcols];
    aux_raw = load(DATA / 'aux.json', {})
    credit_raw = load(DATA / 'credit.json', {})

    freshness = build_freshness(
        dates, aux_raw, credit_raw
    )

    aux = pd.DataFrame.from_dict(
        aux_raw, orient='index'
    ).reindex(dates)

    credit = pd.Series(
        credit_raw, dtype=float
    ).reindex(dates).ffill(limit=3)

    idx = aux.get(
        'kospi', pd.Series(np.nan, index=dates)
    )

    vk = aux.get(
        'vkospi', pd.Series(np.nan, index=dates)
    )

    bond = aux.get(
        'bond', pd.Series(np.nan, index=dates)
    )

    for field in ('kospi', 'vkospi', 'bond', 'credit'):
        info = freshness[field]

        print(
            'Data freshness:', field,
            info['status'],
            'observed:', info['observed_date'],
            'lag:', info['lag_sessions'],
            flush=True
        )
    pmax=ac.shift().rolling(252,min_periods=252).max();pmin=ac.shift().rolling(252,min_periods=252).min();valid=ac.notna()&pmax.notna();hl=((ac>pmax).sum(axis=1)-(ac<pmin).sum(axis=1))/valid.sum(axis=1).replace(0,np.nan)*100
    b=[]
    for w in [20,60]:
        mm=ac.rolling(w,min_periods=w).mean();b.append((ac>mm).sum(axis=1)/(ac.notna()&mm.notna()).sum(axis=1).replace(0,np.nan)*100)
    up=vv.where(ar>0).sum(axis=1);down=vv.where(ar<0).sum(axis=1);ad=((ar>0).sum(axis=1)-(ar<0).sum(axis=1))/ar.notna().sum(axis=1).replace(0,np.nan)*100
    raw=pd.DataFrame({'시장 모멘텀':(idx/idx.rolling(125).mean()-1)*100,'시장 변동성(VKOSPI)':-vk,'52주 고가·저가 강도':hl,'시장 확산도(20·60일)':(b[0]+b[1])/2,'상승 거래대금 비율':up/(up+down).replace(0,np.nan)*100,'주식·채권 상대수익률':(idx/idx.shift(20)-bond/bond.shift(20))*100,'신용 위험(스프레드·최대 3일 이월)':-credit,'20일 상승·하락 확산(대체)':ad.rolling(20).mean()})
    scores=raw.apply(percentile);fear=scores.mean(axis=1).where(scores.notna().sum(axis=1)==8);components=[{'name':c,'score':nullable(scores[c].iloc[-1],1),'raw':nullable(raw[c].iloc[-1]),'observations':int(raw[c].iloc[-252:].notna().sum())} for c in raw]
    market_sentiment = build_market_sentiment(
      ac, ar.mask(unknown[histcols]), vv,
      percentile, nullable
    )
    old=load(DATA/'last_candidates.json',{});prev_list=set(old.get('prior',[])) if old.get('date')==last else set(old.get('current',[]));curr={s['key'] for s in stocks if s['passed']};has_prev=bool(old and (old.get('date')!=last or old.get('prior_date')));dump(DATA/'last_candidates.json',{'date':last,'current':sorted(curr),'prior':sorted(prev_list),'prior_date':old.get('prior_date') if old.get('date')==last else old.get('date')})
    groups=[]
    for sec in sorted(set(s['sector'] for s in stocks)-{'미분류'}):
        rr=[s['rs'] for s in stocks if s['sector']==sec and s['rs'] is not None];groups.append({'sector':sec,'count':len(rr),'mean_rs':nullable(np.mean(rr)) if rr else None,'rs90':sum(x>=90 for x in rr)})
    sector_periods = build_sector_periods(stocks)

    for group in groups:
        group.update(
            sector_periods[group['sector']]
        )

    for p in ('1m', '3m', '6m', '12m'):
        print(
            'Sector period RS:', p,
            'ranked=',
            sum(
                g['periods'][p]['rs'] is not None
                for g in groups
            ),
            flush=True
        )

    sector_rotation = build_sector_rotation(
        stocks,
        adj,
        unknown,
        volume,
        value
    )

    for group in groups:

        group.update(
            sector_rotation[group['sector']]
        )

    for lag in ('5','21'):

        print(
            'Sector rotation:',
            lag,
            'date=',
            groups[0]['rotation'][lag]['date']
            if groups else None,
            flush=True
        )

        for p in ('1m','3m','6m','12m'):

            print(
                'Sector RS change:',
                lag,p,
                'comparable=',
                sum(
                    g['rotation'][lag]['delta'][p] is not None
                    for g in groups
                ),
                flush=True
            )

    print(
        'Sector turnover:',
        'today=',
        sum(
            g['turnover']['today']['share_pct'] is not None
            for g in groups
        ),
        'recent5=',
        sum(
            g['turnover']['recent5']['share_pct'] is not None
            for g in groups
        ),
        'prior20=',
        sum(
            g['turnover']['prior20']['share_pct'] is not None
            for g in groups
        ),
        flush=True
    )
    # STEP 8-E-1: Sector breadth.
    breadth_flags = build_breadth_flags(
        stocks,
        adj,
        unknown
    )

    for s in stocks:
        s['breadth_flags'] = breadth_flags[s['key']]

    sector_breadth = build_sector_breadth(stocks)

    for group in groups:
        group['breadth'] = sector_breadth[
            group['sector']
        ]

    print(
        'Sector breadth:',
        len(sector_breadth),
        'groups',
        flush=True
    )

    for metric in (
        'price_high_52w',
        'rs_line_high_52w',
        'rs90',
        'rs80',
        'above_ma50',
        'above_ma200'
    ):
        print(
            'Sector breadth coverage:',
            metric,
            sum(
                g['breadth']['metrics'][metric]['pct']
                is not None
                for g in groups
            ),
            '/',
            len(groups),
            flush=True
        )
    # STEP 8-E-2: Historical sector breadth changes.
    breadth_changes = build_breadth_changes(
        stocks,
        adj,
        unknown,
        volume,
        rs_benchmark
    )

    for group in groups:
        group['breadth_changes'] = breadth_changes[
            group['sector']
        ]

    print(
        'Sector breadth changes complete:',
        len(breadth_changes),
        'groups',
        flush=True
    )
    # STEP 8-F-5: Theme dashboard integration.

    themes = build_dashboard_themes(
        stocks,
        adj,
        unknown,
        volume,
        value,
        rs_benchmark,
        scale,
        known,
        ah,
        al
    )
    groups.sort(key=lambda x:x['mean_rs'] or -1,reverse=True)
    hst=[{'date':d,'fear':nullable(fear.loc[d],1),'kospi':nullable(idx.loc[d])} for d in dates]
    now=dt.datetime.now(KST);today=now.strftime('%Y%m%d');age=(now.date()-end).days
    dump(WEB/'dashboard.json',{'date':last,'updated':now.isoformat(timespec='seconds'),'stale':age>4,'today_pending':today>last and now.weekday()<5,'sessions':n,'total':len(stocks),'markets':{m:sum(s['market']==m for s in stocks) for m in MARKETS},'ranked':sum(s['rs'] is not None for s in stocks),'verified_classification':sum(s['class_source']=='KRX 종목기본정보' for s in stocks),'passed':len(curr),'fear':nullable(fear.iloc[-1],1),'fear_1w':nullable(fear.iloc[-6],1) if n>=6 else None,'fear_1m':nullable(fear.iloc[-22],1) if n>=22 else None,'fear_1y_avg':nullable(fear.iloc[-252:].mean(),1) if fear.iloc[-252:].notna().sum()==252 else None,'components':components,'data_freshness':freshness,'market_sentiment':market_sentiment,'history':hst,'stocks':stocks,'rs_change_dates':rs_change_dates,'sectors':groups,'themes':themes,'new':sorted(curr-prev_list) if has_prev else [],'removed':sorted(prev_list-curr) if has_prev else [],'comparison_ready':has_prev,'comparison_date':old.get('prior_date') if old.get('date')==last else old.get('date'),'source':'한국거래소 통계정보 / 한국은행 ECOS','method':'RS 자체 가중 수익률 백분위, VCP 자동 후보 탐지, 기준가 기반 추정 수정주가. 외국인 수급 대신 20일 상승·하락 확산도 사용. 종목별 이력 부족/기업행사 미확인 시 제외. 과거 보통주 분류는 현재 정보 기준 일부 추정.'})
    print('Build complete:',last,n,'sessions',len(stocks),'stocks',len(curr),'passed',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['collect','build','all']);p.add_argument('--backfill',type=int,default=15);p.add_argument('--refresh',action='store_true');a=p.parse_args()
    if a.mode in ('collect','all'):collect(max(1,min(a.backfill,600)),a.refresh)
    if a.mode in ('build','all'):build()
