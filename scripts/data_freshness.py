import math

AUX_FIELDS = ('kospi', 'vkospi', 'bond')
CREDIT_MAX_LAG = 3


def valid(value, positive=False):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and (not positive or value > 0))


def describe(dates, values, max_lag, positive=False):
    for day in dates:
        value = values.get(day)

        if value is not None and not valid(value, positive):
            raise ValueError(
                f'Invalid source observation: {day}'
            )

    for lag, day in enumerate(reversed(dates)):
        value = values.get(day)

        if valid(value, positive):
            status = (
                'fresh' if lag == 0 else
                'carried' if lag <= max_lag else
                'expired'
            )

            return {
                'observed_date': day,
                'lag_sessions': lag,
                'value': value,
                'status': status
            }

    return {
        'observed_date': None,
        'lag_sessions': None,
        'value': None,
        'status': 'missing'
    }


def build_freshness(dates, aux, credit):
    if not dates or dates != sorted(set(dates)):
        raise ValueError(
            'Invalid freshness trading dates'
        )

    result = {'market_date': dates[-1]}

    for field in AUX_FIELDS:
        values = {
            d: aux.get(d, {}).get(field)
            for d in dates
        }

        result[field] = describe(
            dates, values, 0, positive=True
        )

    result['credit'] = describe(
        dates, credit, CREDIT_MAX_LAG
    )

    return result
