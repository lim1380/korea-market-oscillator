import math
import numpy as np

WINDOW = 90
CONFIRM = 3
MAX_LEGS = 4
SHRINK = 0.85


def pivots(h, l):
    out = []

    for i in range(CONFIRM, len(h)-CONFIRM):
        hi = (
            h[i] > max(h[i-3:i])
            and h[i] >= max(h[i+1:i+4])
        )

        lo = (
            l[i] < min(l[i-3:i])
            and l[i] <= min(l[i+1:i+4])
        )

        if hi == lo:
            continue

        typ, p = (
            ('H', h[i]) if hi else ('L', l[i])
        )

        if out and out[-1][0] == typ:
            prev = out[-1][2]

            if (
                (typ == 'H' and p > prev)
                or (typ == 'L' and p < prev)
            ):
                out[-1] = (typ, i, float(p))

        else:
            out.append((typ, i, float(p)))

    return out


def valid_leg(leg, pos):
    span = (
        pos[leg['low_date']]
        - pos[leg['high_date']]
    )

    depth = 100 * (
        1-leg['low']/leg['high']
    )

    return 3 <= span <= 30 and 2 <= depth <= 50


def contracts(a, b):
    return (
        b['depth'] <= SHRINK*a['depth']
        and b['low'] > a['low']
    )


def quality(legs, age, recent, prior, value20, zero20):
    dry = recent/prior if prior > 0 else None

    first = legs[0]['avg_volume']
    last = legs[-1]['avg_volume']

    leg_ratio = last/first if first > 0 else None

    flags = {
        'tight': legs[-1]['depth'] <= 10,
        'fresh': age <= 20,
        'dry': dry is not None and dry <= 0.8,
        'leg_volume': (
            leg_ratio is not None
            and leg_ratio <= 1
        ),
        'liquidity': value20 >= 1 and zero20 == 0
    }

    return {
        'dry_ratio': dry,
        'leg_volume_ratio': leg_ratio,
        'quality_flags': flags,
        'quality_pass': all(flags.values())
    }


def detect_vcp_v2(
    dates, high, low, volume, traded_value
):
    if len(dates) < WINDOW or any(
        len(x) != len(dates)
        for x in (high, low, volume, traded_value)
    ):
        return None

    dates = list(dates[-WINDOW:])
    pos = {d:i for i,d in enumerate(dates)}

    if len(pos) != WINDOW or dates != sorted(dates):
        return None

    h,l,v,t = (
        np.asarray(x[-WINDOW:], dtype=float)
        for x in (high, low, volume, traded_value)
    )

    if not all(
        np.isfinite(x).all()
        for x in (h,l,v,t[-20:])
    ):
        return None

    if (
        (l<=0).any()
        or (h<l).any()
        or (v<0).any()
        or (t[-20:]<0).any()
    ):
        return None

    extrema = pivots(h,l)
    legs = []

    for a,b in zip(extrema, extrema[1:]):
        if a[0] != 'H' or b[0] != 'L':
            continue

        i,j = a[1],b[1]

        legs.append({
            'high_date': dates[i],
            'low_date': dates[j],
            'confirmed_at': dates[j+CONFIRM],
            'high': a[2],
            'low': b[2],
            'depth': 100*(1-b[2]/a[2]),
            'avg_volume': float(v[i:j+1].mean())
        })

    if not legs or not valid_leg(legs[-1], pos):
        return None

    seq = [legs[-1]]

    for leg in reversed(legs[:-1]):
        if len(seq) >= MAX_LEGS:
            break

        if (
            not valid_leg(leg,pos)
            or not contracts(leg,seq[0])
        ):
            break

        seq.insert(0,leg)

    if len(seq)<2:
        return None

    age = WINDOW-1-pos[seq[-1]['low_date']]

    recent = float(v[-10:].mean())
    prior = float(v[-50:-10].mean())

    value20 = float(t[-20:].mean()/1e8)
    zero20 = int((v[-20:]==0).sum())

    return {
        'version': 2,
        'as_of': dates[-1],
        'window_start': dates[0],
        'count': len(seq),
        'legs': seq,
        'last_low_age': age,
        'recent_volume10': recent,
        'prior_volume40': prior,
        'avg_value20_eok': value20,
        'zero_volume20': zero20,
        **quality(
            seq,age,recent,prior,value20,zero20
        )
    }


def num(x):
    return (
        type(x) in (int,float)
        and math.isfinite(x)
    )


def audit_vcp_v2(d):
    errors = []

    dates = [
        r['date'] for r in d['history']
    ][-WINDOW:]

    pos = {
        day:i for i,day in enumerate(dates)
    }

    for s in d['stocks']:
        key = s['key']

        try:
            x = s['vcp_v2']

            if x is None:
                continue

            if not s['passed'] or len(dates)!=WINDOW:
                raise ValueError('ineligible')

            if (
                x['version']!=2
                or x['as_of']!=dates[-1]
                or x['window_start']!=dates[0]
            ):
                raise ValueError('version/date')

            legs = x['legs']

            if (
                not 2<=len(legs)<=MAX_LEGS
                or x['count']!=len(legs)
            ):
                raise ValueError('count')

            for i,leg in enumerate(legs):

                h,l,depth,vol = (
                    leg[k] for k in
                    ('high','low','depth','avg_volume')
                )

                if (
                    not all(
                        num(z) for z in (h,l,depth,vol)
                    )
                    or not h>l>0
                    or vol<0
                ):
                    raise ValueError('leg numbers')

                a = pos[leg['high_date']]
                b = pos[leg['low_date']]

                if (
                    a<CONFIRM
                    or b+CONFIRM>=WINDOW
                    or leg['confirmed_at']!=dates[b+CONFIRM]
                    or not valid_leg(leg,pos)
                    or not math.isclose(
                        depth,100*(1-l/h),abs_tol=1e-9
                    )
                ):
                    raise ValueError('leg dates/depth')

                if i and (
                    pos[legs[i-1]['low_date']]>=a
                    or not contracts(legs[i-1],leg)
                ):
                    raise ValueError('contraction order')

            age = (
                WINDOW-1-pos[legs[-1]['low_date']]
            )

            recent,prior,value20,zero20 = (
                x[k] for k in (
                    'recent_volume10',
                    'prior_volume40',
                    'avg_value20_eok',
                    'zero_volume20'
                )
            )

            if (
                x['last_low_age']!=age
                or not all(
                    num(z) and z>=0
                    for z in (recent,prior,value20)
                )
                or type(zero20) is not int
                or not 0<=zero20<=20
            ):
                raise ValueError('quality inputs')

            expected = quality(
                legs,age,recent,prior,value20,zero20
            )

            if (
                any(
                    x[k]!=v
                    for k,v in expected.items()
                )
                or type(x['quality_pass']) is not bool
                or any(
                    type(v) is not bool
                    for v in x['quality_flags'].values()
                )
            ):
                raise ValueError('quality result')

        except (
            KeyError,TypeError,ValueError,
            IndexError,OverflowError
        ) as e:
            errors.append(
                f'VCP V2 invalid: {key}: {e}'
            )

    return errors
