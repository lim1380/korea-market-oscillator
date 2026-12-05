import math

INVALID = {'STALE', 'BROKEN_BASE', 'FAILED_BREAKOUT'}


def clip(x):
    return max(0.0, min(1.0, x))


def volume_score(ratio, weight):
    return (
        0.0 if ratio is None
        else weight * clip((1.2-ratio)/0.8)
    )


def build_vcp_score(pattern, state, rs):
    if pattern is None:
        return None

    if (
        state is None
        or type(rs) not in (int,float)
        or not math.isfinite(rs)
        or not 1 <= rs <= 99
    ):
        raise ValueError('VCP score missing state or RS')

    legs = pattern['legs']

    reductions = [
        1-b['depth']/a['depth']
        for a,b in zip(legs,legs[1:])
    ]

    shrink = sum(reductions)/len(reductions)

    structure = (
        20*clip(shrink/0.5)
        + 10*clip((len(legs)-1)/3)
    )

    tight = 20*clip((20-legs[-1]['depth'])/17)

    volume = (
        volume_score(pattern['dry_ratio'],12)
        + volume_score(pattern['leg_volume_ratio'],8)
    )

    proximity = (
        0.0 if state['status'] in INVALID
        else 15*clip(1-abs(state['distance_pct'])/10)
    )

    strength = 10*rs/99

    liquidity = (
        0.0 if pattern['zero_volume20']
        else 5*clip(pattern['avg_value20_eok']/10)
    )

    parts = {
        k:round(v,1)
        for k,v in {
            'structure':structure,
            'tight':tight,
            'volume':volume,
            'proximity':proximity,
            'strength':strength,
            'liquidity':liquidity
        }.items()
    }

    return {
        'version':1,
        'total':round(sum(parts.values()),1),
        'parts':parts
    }


def audit_vcp_score(d):
    errors = []

    for s in d['stocks']:
        try:
            actual = s['vcp_score']

            expected = build_vcp_score(
                s['vcp_v2'],
                s['vcp_state'],
                s['rs']
            )

            if actual != expected:
                raise ValueError('score replay mismatch')

        except (
            KeyError,TypeError,ValueError,
            ZeroDivisionError,IndexError,OverflowError
        ) as e:
            errors.append(
                f'VCP score invalid: {s["key"]}: {e}'
            )

    return errors
