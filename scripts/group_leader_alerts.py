"""Daily changes from immutable observed group snapshots only."""
import argparse
import gzip
import hashlib
import json
import math
import os
import subprocess
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

START = '20261209'
BASIS = 'observed_dashboard_not_historical_point_in_time'
BRANCH = 'group-alert-state'

RULES = (
    'leader',
    'surge',
    'flow',
    'combined'
)

LABELS = dict(
    leader='주도권 진입',
    surge='RS 급상승',
    flow='거래대금 집중',
    combined='복합 강세',
    exit='주도권 이탈'
)


def canonical(x):

    return json.dumps(
        x,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
        allow_nan=False
    ).encode()


def digest(b):

    return hashlib.sha256(b).hexdigest()


def finite(x):

    return (
        isinstance(x, (int, float))
        and not isinstance(x, bool)
        and math.isfinite(x)
    )


def day(s):

    if (
        not isinstance(s, str)
        or len(s) != 8
        or not s.isdigit()
    ):
        raise ValueError('Invalid date')

    datetime.strptime(s, '%Y%m%d')

    return s


def read_observed(store, d):

    p = store/'days'/(day(d)+'.json.gz')

    x = json.loads(
        gzip.decompress(p.read_bytes())
    )

    v = x['data']

    if (
        digest(canonical(v)) != x['content_sha256']
        or v['basis'] != BASIS
        or v['market_date'] != d
        or v['schema_version'] != 1
    ):
        raise ValueError(
            'Invalid observation: '+d
        )

    return v, x['content_sha256']


def latest_pair(data):

    raw = sorted(
        day(p.name[:-7])
        for p in (data/'days').glob('*.csv.gz')
    )

    if not raw or raw[-1] < START:

        raise ValueError(
            'No current market data'
        )

    today = raw[-1]

    holidays = set(
        json.loads(
            (data/'holidays.json').read_text()
        )
    )

    d = datetime.strptime(
        today, '%Y%m%d'
    )

    if d.weekday() >= 5 or today in holidays:

        raise ValueError(
            'Market calendar conflict'
        )

    if today == START:

        return today, None

    d -= timedelta(days=1)

    while (
        d.weekday() >= 5
        or d.strftime('%Y%m%d') in holidays
    ):

        d -= timedelta(days=1)

    prior = d.strftime('%Y%m%d')

    if prior not in raw:

        raise ValueError(
            'Prior raw market day missing: '+prior
        )

    return today, prior


def covered(v, n='count'):

    return (
        finite(v.get(n))
        and v[n] >= 3
        and finite(v.get('coverage_pct'))
        and v['coverage_pct'] >= 80
    )


def rank(p):

    v = p.get('rs')

    return v if (
        p.get('eligible') is True
        and covered(p)
        and finite(v)
        and 1 <= v <= 99
    ) else None


def metrics(g):

    rs = rank(
        g.get('periods', {}).get('1m', {})
    )

    def delta(lag):

        v = g.get('rotation', {}).get(lag, {})

        p = rank(
            v.get('prior', {})
            .get('periods', {})
            .get('1m', {})
        )

        x = v.get('delta', {}).get('1m')

        return x if (
            rs is not None
            and p is not None
            and finite(x)
            and abs(x) <= 98
            and abs(rs-p-x) < 1e-8
        ) else None

    d5, d21 = delta('5'), delta('21')

    t = g.get('turnover', {})

    ratio = t.get('ratio_5_20')
    share = t.get('share_delta_pp')

    flow_ok = all(
        finite(
            t.get(k, {}).get('coverage_pct')
        )
        and t[k]['coverage_pct'] >= 80
        for k in ('recent5', 'prior20')
    )

    if (
        not flow_ok
        or not finite(ratio)
        or ratio < 0
        or not finite(share)
    ):

        ratio = share = None

    b = (
        g.get('breadth', {})
        .get('metrics', {})
        .get('rs80', {})
    )

    v = (
        g.get('breadth_changes', {})
        .get('5', {})
    )

    old = (
        v.get('prior', {})
        .get('metrics', {})
        .get('rs80', {})
    )

    bp = b.get('pct') if (
        covered(b, 'valid')
        and finite(b.get('pct'))
    ) else None

    bd = v.get('delta_pp', {}).get('rs80')

    if (
        bp is None
        or not covered(old, 'valid')
        or not finite(bd)
    ):

        bd = None

    return dict(
        rs=rs,
        d5=d5,
        d21=d21,
        ratio=ratio,
        share=share,
        rs80=bp,
        breadth5=bd
    )


def conditions(m):

    r, a, b, t, s, w, c = (
        m[k]
        for k in (
            'rs','d5','d21','ratio',
            'share','rs80','breadth5'
        )
    )

    lead = (
        r >= 80 and a > 0
        if r is not None and a is not None
        else None
    )

    surge = (
        True
        if (
            a is not None and a >= 15
        ) or (
            b is not None and b >= 25
        )
        else (
            False
            if a is not None and b is not None
            else None
        )
    )

    flow = (
        t >= 1.5 and s >= .2
        if (
            r is not None
            and t is not None
            and s is not None
        )
        else None
    )

    combined = (
        lead and flow and w >= 50 and c >= 10
        if (
            lead is not None
            and flow is not None
            and w is not None
            and c is not None
        )
        else None
    )

    return dict(
        leader=lead,
        surge=surge,
        flow=flow,
        combined=combined
    )


def groups(d):

    out = {}

    t = d['themes']

    for scope, rows in [
        ('sector', d['sectors']),
        (
            'active',
            t['scopes'].get('active', [])
            if t['status']=='ready'
            else []
        )
    ]:

        for g in rows:

            k = (
                scope,
                g['sector']
                if scope=='sector'
                else g['theme_id']
            )

            if k in out:

                raise ValueError(
                    'Duplicate group'
                )

            out[k] = g

    return out


def analyze(now, prior):

    cur = groups(now)

    prev = groups(prior) if prior else {}

    events, preview = [], []

    skipped = 0

    for (scope, key), g in cur.items():

        m = metrics(g)

        c = conditions(m)

        row = dict(
            scope=scope,
            key=key,
            name=g.get('theme_name', key),
            **m
        )

        if any(
            v is True
            for v in c.values()
        ):

            preview.append(dict(
                row,
                signals=[
                    k for k in RULES
                    if c[k] is True
                ]
            ))

        old = prev.get((scope,key))

        if old is None or (
            scope=='active'
            and set(g['member_keys'])
                != set(old['member_keys'])
        ):

            skipped += 1
            continue

        before = conditions(
            metrics(old)
        )

        new = [
            k for k in RULES
            if before[k] is False
            and c[k] is True
        ]

        if (
            before['leader'] is True
            and c['leader'] is False
        ):

            new.append('exit')

        if new:

            events.append(dict(
                row,
                signals=new
            ))

    def order(x):

        return (
            'combined' not in x['signals'],
            -len(x['signals']),
            -(x['rs'] or 0),
            x['scope'],
            x['key']
        )

    return (
        sorted(events, key=order),
        sorted(preview, key=order),
        skipped
    )

def message(report, test=False):
    from html import escape

    rows = report['preview'] if test else report['events']
    labels = {
        'combined': '⭐ 복합 강세',
        'exit': '🔴 주도권 이탈',
        'leader': '🔥 주도권 충족' if test else '🔥 주도권 진입',
        'surge': '🚀 RS 급상승',
        'flow': '💰 거래대금 집중'
    }

    def fmt(x, unit='', signed=False):
        if x is None:
            return '—'
        s = f'{x:+.2f}' if signed and x != 0 else f'{x:.2f}'
        return s.rstrip('0').rstrip('.') + unit

    def dated(x):
        return f'{x[:4]}.{x[4:6]}.{x[6:8]}' if x else '없음'

    counts = ' · '.join(
        f'{label} {sum(k in r["signals"] for r in rows)}개'
        for k, label in labels.items()
        if any(k in r['signals'] for r in rows)
    )
    head = '\n'.join([
        '<b>📊 주도 업종·테마 브리핑</b>',
        f"📅 {dated(report['day'])} | 종가 기준",
        f"직전 관측: {dated(report['prior'])}",
        '',
        '🧪 테스트 · 신규 신호 아님' if test else '🔔 전일 대비 신규 신호',
        f'<b>총 {len(rows)}개 그룹</b>',
        counts or ('현재 조건 충족 없음' if test else '신규 신호 없음')
    ])
    repo = os.getenv('GITHUB_REPOSITORY', 'lim1380/korea-market-oscillator')
    run_id = os.getenv('GITHUB_RUN_ID', '')
    url = escape(f'https://github.com/{repo}/actions/runs/{run_id}', quote=True)

    def footer(n):
        extra = f'외 {len(rows)-n}개 그룹 · 전체 보고서 참조\n' if len(rows)>n else ''
        return ('\n\n──────────────\n' + extra
                + 'ℹ️ 거래대금은 순매수 아님 · 연구용 신호\n'
                + f'<a href="{url}">📎 전체 실행 보고서</a>')

    def render(blocks):
        return head + ('\n\n' + '\n\n'.join(blocks) if blocks else '') + footer(len(blocks))

    blocks = []
    for i, r in enumerate(rows[:12], 1):
        signals = ' · '.join(labels[k] for k in labels if k in r['signals'])
        scope = '업종' if r['scope']=='sector' else '테마 ACTIVE'
        d5 = r['d5']
        icon = '⚪' if d5 is None or d5 == 0 else ('🟢' if d5 > 0 else '🔴')
        block = '\n'.join([
            '──────────────',
            f"<b>{i:02d}. {escape(str(r['name']))}</b> [{scope}]",
            f'<b>{signals}</b>',
            f"{icon} RS 1M <b>{fmt(r['rs'])}</b> | 5일 <b>{fmt(d5,'p',True)}</b> · 21일 {fmt(r['d21'],'p',True)}",
            f"💰 거래대금 <b>{fmt(r['ratio'],'배')}</b> | 비중 {fmt(r['share'],'%p',True)}",
            f"📈 RS80 <b>{fmt(r['rs80'],'%')}</b> | 5일 {fmt(r['breadth5'],'%p',True)}"
        ])
        if len(render(blocks + [block]).encode('utf-16-le')) // 2 > 3800:
            break
        blocks.append(block)

    return render(blocks)
    
def send(text):

    token = os.environ[
        'TELEGRAM_BOT_TOKEN'
    ].strip()

    chat = os.environ[
        'TELEGRAM_CHAT_ID'
    ].strip()

    if not token or not chat:

        raise ValueError(
            'Telegram secrets missing'
        )

    req = urllib.request.Request(

        f'https://api.telegram.org/bot{token}/sendMessage',

        data=canonical(dict(
            chat_id=chat,
            text=text,
            parse_mode="HTML"
        )),

        headers={
            'Content-Type':'application/json'
        }
    )

    try:

        with urllib.request.urlopen(
            req,
            timeout=30
        ) as res:

            x = json.load(res)

    except urllib.error.HTTPError as e:

        raise RuntimeError(
            f'Telegram HTTP {e.code}; review pending'
        ) from None

    except Exception:

        raise RuntimeError(
            'Telegram delivery uncertain; review pending'
        ) from None

    if not x.get('ok'):

        raise RuntimeError(
            'Telegram rejected request; review pending'
        )

    return x['result']['message_id']


def commit(state, p, record):

    p.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    p.write_bytes(
        canonical(record)
    )

    def git(*args):

        subprocess.run(
            ['git','-C',str(state),*args],
            check=True,
            timeout=120
        )

    git(
        'add',
        '--',
        str(p.relative_to(state))
    )

    git(
        'commit',
        '-m',
        f"Group alert {record['day']} {record['status']}"
    )

    git(
        'push',
        'origin',
        f'HEAD:refs/heads/{BRANCH}'
    )


def run(a):

    today, previous = latest_pair(
        a.data
    )

    now,h = read_observed(
        a.observed,
        today
    )

    prior,ph = (
        read_observed(
            a.observed,
            previous
        )
        if previous
        else (None,None)
    )

    events,preview,skipped = analyze(
        now,
        prior
    )

    report = dict(
        day=today,
        prior=previous,
        source_hash=h,
        prior_hash=ph,
        events=events,
        preview=preview,
        skipped_groups=skipped,
        mode=a.mode
    )

    a.report.write_bytes(
        canonical(report)
    )

    print(
        f'Group alert audit: PASS {today} prior={previous} events={len(events)} preview={len(preview)} skipped={skipped}',
        flush=True
    )

    if a.mode=='preview':

        return

    if a.mode=='test':

        send(message(report,True))

        print(
            'Group alert Telegram test: PASS'
        )

        return

    p = (
        a.state/'days'/(today+'.json')
    )

    if p.exists():

        old = json.loads(
            p.read_bytes()
        )

        if (
            old['day']!=today
            or old['status'] not in (
                'pending',
                'sent',
                'no_signal'
            )
        ):

            raise ValueError(
                'Invalid alert state'
            )

        if old['status']=='pending':

            raise RuntimeError(
                'Pending delivery: manually review Telegram before retry'
            )

        print(
            'Group alert duplicate protection: PASS'
        )

        return

    record = dict(
        day=today,
        source_hash=h,
        prior_hash=ph,
        event_count=len(events),
        run_id=os.getenv('GITHUB_RUN_ID')
    )

    if not events:

        commit(
            a.state,
            p,
            dict(record,status='no_signal')
        )

        print(
            'Group alert: no new signals'
        )

        return

    if (
        not os.getenv(
            'TELEGRAM_BOT_TOKEN',''
        ).strip()

        or not os.getenv(
            'TELEGRAM_CHAT_ID',''
        ).strip()
    ):

        raise ValueError(
            'Telegram secrets missing'
        )

    commit(
        a.state,
        p,
        dict(record,status='pending')
    )

    mid = send(
        message(report)
    )

    commit(
        a.state,
        p,
        dict(
            record,
            status='sent',
            message_id=mid
        )
    )

    print(
        'Group alert Telegram live: PASS'
    )


if __name__=='__main__':

    p=argparse.ArgumentParser()

    for k in (
        'data',
        'observed',
        'state',
        'report'
    ):

        p.add_argument(
            '--'+k,
            type=Path,
            required=True
        )

    p.add_argument(
        '--mode',
        choices=(
            'preview',
            'test',
            'live'
        ),
        default='preview'
    )

    run(p.parse_args())
