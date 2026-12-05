def build_listing_history(df, dates, latest, eligible):
    first = df.groupby('code')['date'].min().to_dict()
    positions = {d: i for i, d in enumerate(dates)}
    out = {}

    for k, row in latest.iterrows():
        day = first[row['code']]
        age = len(dates) - positions[day]
        censored = day == dates[0]

        out[k] = {
            'first_seen': day,
            'observed_age': age,
            'first_seen_censored': censored,
            'new_listing_candidate': bool(
                eligible[k] and not censored and age <= 252
            )
        }

    return out


def audit_listing_history(d):
    dates = [r['date'] for r in d['history']]
    positions = {day: i for i, day in enumerate(dates)}
    errors = []

    for s in d['stocks']:
        key = s['key']
        day = s.get('first_seen')

        if day not in positions:
            errors.append(f'First seen date invalid: {key}')
            continue

        age = len(dates) - positions[day]
        censored = day == dates[0]

        candidate = bool(
            s['active']
            and s['kind'].startswith('보통주')
            and not censored
            and age <= 252
        )

        if (
            type(s.get('observed_age')) is not int
            or s['observed_age'] != age
            or s.get('first_seen_censored') is not censored
            or s.get('new_listing_candidate') is not candidate
        ):
            errors.append(
                f'Listing history mismatch: {key}'
            )

    return errors
