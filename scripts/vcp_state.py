import json
import math
from collections import Counter
from vcp_v2 import WINDOW

VOLUME_DAYS = 20
VOLUME_MULTIPLE = 1.5
NEAR_PIVOT = 5.0
FAIL_PCT = 5.0


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def classify_vcp_state(pattern, points):
    if pattern is None:
        return None

    rows = points[-WINDOW:]
    dates = [r[0] for r in rows]

    if (len(rows) != WINDOW or len(set(dates)) != WINDOW
            or dates != sorted(dates)
            or dates[0] != pattern['window_start']
            or dates[-1] != pattern['as_of']):
        raise ValueError('VCP state chart dates mismatch')

    close = [r[4] for r in rows]
    vol = [r[5] for r in rows]

    if (not all(number(x) and x > 0 for x in close)
            or not all(number(x) and x >= 0 for x in vol)):
        raise ValueError('VCP state invalid chart values')

    last = pattern['legs'][-1]
    pivot, support = last['high'], last['low']
    start = dates.index(last['confirmed_at'])

    if not (0 < start < WINDOW and pivot > support > 0):
        raise ValueError('VCP state invalid anchor')

    event = None
    origin = None
    ratio = None
    failure = None
    reason = None

    for i in range(start, WINDOW):
        c = close[i]

        if c < support:
            failure, reason = i, 'below_final_low'
            break

        if event is None and c > pivot:

            if close[i-1] <= pivot:
                event, origin = i, 'cross'

                if i >= VOLUME_DAYS:
                    base = sum(
                        vol[i-VOLUME_DAYS:i]
                    )/VOLUME_DAYS

                    if base > 0:
                        ratio = vol[i]/base

            elif i == start:
                event, origin = i, 'already_above'

        if event is not None and c <= pivot*(1-FAIL_PCT/100):
            failure, reason = i, 'below_pivot_5pct'
            break

    gap = 100*(close[-1]/pivot-1)

    confirmed = (
        None if ratio is None
        else ratio >= VOLUME_MULTIPLE
    )

    if failure is not None:

        status = (
            'FAILED_BREAKOUT'
            if event is not None
            else 'BROKEN_BASE'
        )

    elif event is not None:

        if close[-1] > pivot*(1+NEAR_PIVOT/100):
            status = 'EXTENDED'

        elif close[-1] <= pivot:
            status = 'RETEST'

        elif event != WINDOW-1:
            status = 'HOLDING'

        elif origin == 'already_above':
            status = 'ABOVE_AT_CONFIRMATION'

        else:
            status = (
                'BREAKOUT_CONFIRMED'
                if confirmed is True
                else 'BREAKOUT_UNCONFIRMED'
            )

    elif pattern['last_low_age'] > 20:
        status = 'STALE'

    elif (
        pattern['quality_pass']
        and close[-1] >= pivot*(1-NEAR_PIVOT/100)
    ):
        status = 'READY'

    elif pattern['quality_flags']['tight']:
        status = 'TIGHT'

    else:
        status = 'FORMING'

    return {
        'status': status,
        'as_of': dates[-1],
        'pivot': pivot,
        'support': support,
        'tracking_start': dates[start],
        'distance_pct': gap,
        'event_type': origin,
        'event_date': dates[event] if event is not None else None,
        'event_age': WINDOW-1-event if event is not None else None,
        'event_volume_ratio': ratio,
        'volume_confirmed': confirmed,
        'failure_date': dates[failure] if failure is not None else None,
        'failure_reason': reason
    }


def audit_vcp_state(d, chart_dir):
    errors = []
    dates = [
        r['date'] for r in d['history']
    ][-WINDOW:]

    for s in d['stocks']:
        key = s['key']

        try:
            pattern = s['vcp_v2']
            actual = s['vcp_state']

            if pattern is None:
                if actual is not None:
                    raise ValueError('unexpected state')

                continue

            p = chart_dir / (
                key.replace(':', '_')+'.json'
            )

            points = json.loads(
                p.read_text(encoding='utf-8')
            )

            if [r[0] for r in points[-WINDOW:]] != dates:
                raise ValueError('chart/history dates')

            if points[-1][4] != s['close']:
                raise ValueError('latest close mismatch')

            expected = classify_vcp_state(
                pattern, points
            )

            if actual != expected:
                raise ValueError('state replay mismatch')

        except (
            OSError, KeyError, TypeError,
            ValueError, IndexError, OverflowError
        ) as e:
            errors.append(
                f'VCP state invalid: {key}: {e}'
            )

    return errors


def print_vcp_states(stocks):
    counts = Counter(
        s['vcp_state']['status']
        for s in stocks
        if s['vcp_state'] is not None
    )

    print(
        'VCP V2 states:',
        dict(sorted(counts.items())),
        flush=True
    )
