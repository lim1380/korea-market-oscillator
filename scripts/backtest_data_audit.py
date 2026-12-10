"""STEP 10-A: data availability audit; never certifies PIT returns."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
START = '20230823'
DATASET = 'cbb4a538ec4978d363100420'
REBUILT = 'reconstructed_current_mapping_not_point_in_time'
OBSERVED = 'observed_dashboard_not_historical_point_in_time'
WARMUP = 253
HORIZONS = (5, 10, 21, 63)

FIELDS = {
    'key', 'market', 'code', 'name',
    'open', 'high', 'low', 'close',
    'volume', 'value', 'shares',
    'change', 'cap', 'pct'
}


def load(p):
    return json.loads(p.read_bytes())


def sha(obj):
    b = json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
        allow_nan=False
    ).encode('utf-8')

    return hashlib.sha256(b).hexdigest()


def date(s):
    if (
        not isinstance(s, str)
        or not re.fullmatch(r'\d{8}', s)
    ):
        raise ValueError('Invalid date')

    return datetime.strptime(s, '%Y%m%d')


def number(s):
    try:
        n = float(s)
        return n if math.isfinite(n) else None

    except (ValueError, TypeError):
        return None


def positive(x):
    return x is not None and x > 0


def sessions(first, last, holidays):
    d, end = date(first), date(last)
    out = []

    while d <= end:

        s = d.strftime('%Y%m%d')

        if d.weekday() < 5 and s not in holidays:
            out.append(s)

        d += timedelta(days=1)

    return out


def next_open(day, holidays):
    d = date(day) + timedelta(days=1)

    while (
        d.weekday() >= 5
        or d.strftime('%Y%m%d') in holidays
    ):
        d += timedelta(days=1)

    return d.replace(
        hour=9,
        tzinfo=KST
    )


def timestamp(s):
    t = datetime.fromisoformat(
        s.replace('Z', '+00:00')
    )

    if t.tzinfo is None:
        raise ValueError(
            'Timestamp lacks timezone'
        )

    return t.astimezone(KST)


def read_record(p, day, basis):
    x = json.loads(
        gzip.decompress(p.read_bytes())
    )

    d = x['data']

    if (
        d['market_date'] != day
        or d['basis'] != basis
        or d['schema_version'] != 1
        or sha(d) != x['content_sha256']
    ):
        raise ValueError(
            'Invalid archive: ' + str(p)
        )

    return x


def audit_raw(paths, meta):
    totals = Counter()
    known = set()
    prev = {}
    names = {}
    markets = defaultdict(set)
    daily = []

    for p in paths:

        d = p.name[:-7]
        cur = {}
        c = Counter()
        mc = Counter()

        with gzip.open(
            p,
            'rt',
            encoding='utf-8-sig',
            newline=''
        ) as f:

            reader = csv.DictReader(f)

            if not FIELDS <= set(
                reader.fieldnames or []
            ):
                raise ValueError(
                    'Missing columns: ' + d
                )

            for r in reader:

                if None in r or any(
                    r[k] is None
                    for k in FIELDS
                ):
                    raise ValueError(
                        'Malformed row: ' + d
                    )

                k = r['key']
                m = r['market']
                code = r['code']

                if (
                    m not in ('KOSPI', 'KOSDAQ')
                    or k != m+':'+code
                    or not re.fullmatch(
                        r'[0-9A-Z]{6}', code
                    )
                    or k in cur
                ):
                    raise ValueError(
                        'Invalid/duplicate key: '
                        + d + ' ' + k
                    )

                mc[m] += 1
                c['rows'] += 1

                o,h,l,cl,vol,val,sh,ch = (
                    number(r[x])
                    for x in (
                        'open','high','low','close',
                        'volume','value','shares','change'
                    )
                )

                cur[k] = (cl,sh)
                markets[code].add(m)

                if (
                    k in names
                    and names[k] != r['name']
                ):
                    c['name_changes'] += 1

                names[k] = r['name']

                if k not in prev and k in known:
                    c['reappearances'] += 1

                if vol == 0:

                    c['no_trade_rows'] += 1

                elif positive(vol):

                    c['active_rows'] += 1

                    if (
                        not all(
                            positive(v)
                            for v in (o,h,l,cl,val)
                        )
                        or h < max(o,l,cl)
                        or l > min(o,h,cl)
                    ):
                        c['active_invalid_ohlcv'] += 1

                else:

                    c['invalid_volume'] += 1

                if not positive(sh):
                    c['missing_shares'] += 1

                if ch is None:
                    c['missing_change'] += 1

                if (
                    meta.get('date') == d
                    and k in meta.get('items', {})
                ):
                    c['same_date_metadata_rows'] += 1

                if k in prev:

                    old, oldsh = prev[k]

                    if positive(old) and positive(cl):

                        ref = (
                            cl-ch
                            if ch is not None
                            else None
                        )

                        changed = (
                            positive(sh)
                            and positive(oldsh)
                            and abs(sh/oldsh-1) > .005
                        )

                        if positive(ref):

                            if abs(ref/old-1) > .005:

                                flag = (
                                    'reference_gap_share_change'
                                    if changed
                                    else 'reference_gap_unexplained'
                                )

                                c[flag] += 1

                        elif abs(cl/old-1) > .35:

                            c['large_gap_no_reference'] += 1

        if any(
            mc[m] < 500
            for m in ('KOSPI','KOSDAQ')
        ):
            raise ValueError(
                'Incomplete market snapshot: '+d
            )

        if prev:

            c['disappearances'] = len(
                prev.keys()-cur.keys()
            )

            c['new_keys'] = len(
                cur.keys()-known
            )

        known.update(cur)
        prev = cur

        totals.update(c)

        daily.append(
            dict(day=d, **dict(c))
        )

    return dict(
        totals=dict(totals),

        unique_keys=len(known),

        codes_seen_in_both_markets=sum(
            len(v)>1
            for v in markets.values()
        )

    ), daily


def audit(data, rebuilt, observed):

    paths = sorted(
        (data/'days').glob('*.csv.gz')
    )

    days = [
        p.name[:-7]
        for p in paths
    ]

    holidays = set(
        load(data/'holidays.json')
    )

    for d in holidays | set(days):
        date(d)

    if (
        not days
        or days[0] != START
        or days != sessions(
            START, days[-1], holidays
        )
    ):
        raise ValueError(
            'Raw market calendar incomplete or inconsistent'
        )

    meta = load(data/'metadata.json')

    raw, daily = audit_raw(paths, meta)

    # Keep source rows unchanged. Diagnose every flagged row.
    fields = ('open','high','low','close','volume','value')
    issues = []
    flagged = {
        r['day']: r for r in daily
        if r.get('active_invalid_ohlcv', 0)
        or r.get('invalid_volume', 0)
    }

    for p in paths:
        d = p.name[:-7]
        if d not in flagged:
            continue

        with gzip.open(p, 'rt', encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                o, h, l, cl, vol, val = (
                    number(r[k]) for k in fields
                )
                reasons = []

                if vol is None or vol < 0:
                    reasons.append('invalid_volume')

                elif vol > 0:
                    for k, v in zip(
                        ('open','high','low','close','value'),
                        (o,h,l,cl,val)
                    ):
                        if not positive(v):
                            reasons.append('nonpositive_or_missing_' + k)

                    if all(positive(v) for v in (o,h,l,cl)):
                        if h < max(o,l,cl) or l > min(o,h,cl):
                            reasons.append('ohlc_range_mismatch')

                if reasons:
                    issues.append(dict(
                        day=d,
                        key=r['key'],
                        name=r['name'],
                        reasons=reasons,
                        raw={k:r[k] for k in fields}
                    ))

    expected_issues = (
        raw['totals'].get('active_invalid_ohlcv', 0)
        + raw['totals'].get('invalid_volume', 0)
    )

    if len(issues) != expected_issues:
        raise ValueError('OHLCV diagnostic count mismatch')

    raw['quality_issue_count'] = len(issues)
    raw['quality_issue_days'] = sorted(flagged)
    raw['quality_issues'] = issues

    raw['quality_reason_counts'] = dict(Counter(
        reason for row in issues for reason in row['reasons']
    ))

    print(
        'Raw OHLCV quality issues:', len(issues),
        'across', len(flagged), 'days', flush=True
    )

    for row in issues[:20]:
        print(
            '::warning::OHLCV issue:',
            row['day'], row['key'],
            ','.join(row['reasons']),
            flush=True
        )

    with (data/'sectors.csv').open(
        encoding='utf-8-sig',
        newline=''
    ) as f:

        sector_dates = Counter(
            r['observed_date']
            for r in csv.DictReader(f)
        )

    for d in sector_dates:
        date(d)

    root = rebuilt/'datasets'/DATASET
    manifest = load(root/'manifest.json')
    base = manifest['dates']

    if (
        sha(manifest)[:24] != DATASET
        or manifest['basis'] != REBUILT
        or len(base) != 802
        or base != days[:len(base)]
        or {
            p.name
            for p in (root/'days').glob('*.json.gz')
        } != {
            d+'.json.gz'
            for d in base
        }
    ):
        raise ValueError(
            'Reconstructed baseline mismatch'
        )

    for d in base:

        x = read_record(
            root/'days'/(d+'.json.gz'),
            d,
            REBUILT
        )

        if x['data']['dataset'] != DATASET:

            raise ValueError(
                'Reconstructed dataset mismatch'
            )

    obs = []

    for p in sorted(
        (observed/'days').glob('*.json.gz')
    ):

        d = p.name[:-8]

        if d not in days:

            raise ValueError(
                'Observation outside market calendar'
            )

        x = read_record(
            p, d, OBSERVED
        )

        s = x['source']

        available = max(
            timestamp(s['run_updated_at']),
            timestamp(s['archived_at'])
        )

        deadline = next_open(
            d, holidays
        )

        obs.append(dict(
            day=d,

            recorded_available_at=available.isoformat(),

            next_open=deadline.isoformat(),

            before_next_open=available < deadline,

            source_run_id=s['run_id'],

            content_sha256=x['content_sha256']
        ))

    aux = load(data/'aux.json')
    credit = load(data/'credit.json')

    availability = {
        k: sum(
            positive(
                number(aux.get(d, {}).get(k))
            )
            for d in days
        )
        for k in ('kospi','vkospi','bond')
    }

    availability['credit'] = sum(
        number(credit.get(d)) is not None
        for d in days
    )

    report = dict(

        audit_status='PASS_WITH_LIMITATIONS',

        strict_pit_certified=False,

        first=days[0],

        last=days[-1],

        sessions=len(days),

        raw=raw,

        first_rs_signal_day=(
            days[WARMUP-1]
            if len(days)>=WARMUP
            else None
        ),

        potential_signal_days={
            str(h):max(
                0,
                len(days)-WARMUP-h+1
            )
            for h in HORIZONS
        },

        latest_metadata_date=meta.get('date'),

        sector_mapping_observed_dates=dict(
            sector_dates
        ),

        reconstructed_days=len(base),

        observed=obs,

        observed_before_next_open=sum(
            x['before_next_open']
            for x in obs
        ),

        auxiliary_date_coverage=availability,

        gates={
            'stock_rs_vcp':
                'RESEARCH_ONLY',

            'historical_sector_theme_filters':
                'RESEARCH_ONLY_CURRENT_MAPPING',

            'observed_group_next_open':
                'TIMESTAMP_SCREEN_ONLY',

            'market_oscillator':
                'BLOCKED_UNTIL_RELEASE_VINTAGES_AUDITED',

            'strict_portfolio_returns':
                'BLOCKED'
        },

        limitations=[
            'Raw current repository snapshots are not historical ingestion vintages.',

            'Historical instrument type and stable security ID not fully verified.',

            'Reference-price gaps are heuristic, not corporate-action or dividend records.',

            'Disappearances are not verified delistings; terminal proceeds unavailable.',

            'Ex-post missing-path exclusions may bias event-study performance.',

            'Sector/theme reconstruction uses current mappings, not point-in-time.',

            'Observation timestamps are an availability screen, not publication proof.',

            'Auxiliary observation date is not release timestamp; revisions may leak.',

            'Next-open fills, costs, liquidity and portfolio constraints remain unverified.'
        ]
    )

    if raw['quality_issue_count']:

        report['audit_status'] = 'COMPLETED_WITH_DATA_ISSUES'

        report['gates']['stock_rs_vcp'] = 'BLOCKED_RAW_DATA_QUALITY'

        report['gates']['historical_sector_theme_filters'] = (
            'BLOCKED_RAW_DATA_QUALITY_AND_CURRENT_MAPPING'
        )

        report['limitations'].append(
            'Flagged raw OHLCV rows remain unchanged. '
            'Review and explicitly handle affected lookbacks and outcomes '
            'before running research backtests.'
        )

    return report, daily


def self_test():

    assert sessions(
        '20261204',
        '20261208',
        {'20261207'}
    ) == [
        '20261204',
        '20261208'
    ]

    assert next_open(
        '20261204',
        {'20261207'}
    ).isoformat() == (
        '2026-12-08T09:00:00+09:00'
    )

    assert timestamp(
        '2026-12-10T07:54:18Z'
    ) > next_open(
        '20261209',set()
    )

    assert timestamp(
        '2026-12-09T23:00:00+09:00'
    ) < next_open(
        '20261209',set()
    )

    assert (
        number('NaN') is None
        and number('') is None
        and number('-3') == -3
    )

    print(
        'Backtest audit self-test: PASS'
    )


if __name__ == '__main__':

    p = argparse.ArgumentParser()

    for k in (
        'data',
        'rebuilt',
        'observed',
        'out'
    ):

        p.add_argument(
            '--'+k,
            type=Path,
            required=True
        )

    a = p.parse_args()

    self_test()

    report, daily = audit(
        a.data,
        a.rebuilt,
        a.observed
    )

    a.out.mkdir(
        parents=True,
        exist_ok=True
    )

    (a.out/'report.json').write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )

    fields = ['day'] + sorted(
        set().union(*(
            set(r)-{'day'}
            for r in daily
        ))
    )

    with (a.out/'daily.csv').open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        w = csv.DictWriter(
            f,
            fieldnames=fields
        )

        w.writeheader()

        w.writerows(
            {
                k:r.get(k,0)
                for k in fields
            }
            for r in daily
        )

    print(
        'Backtest data audit:',
        report['audit_status']
    )

    print(
        'Raw sessions:',
        report['sessions'],
        'historical keys:',
        report['raw']['unique_keys']
    )

    print(
        'Rebuilt integrity: PASS',
        report['reconstructed_days']
    )

    print(
        'Observed before next open:',
        report['observed_before_next_open'],
        '/',
        len(report['observed'])
    )

    print(
        'Strict point-in-time certification: BLOCKED'
    )
