import math

MARKETS = ('KOSPI', 'KOSDAQ')
COMPONENTS = {
    '52주 종가 신고가·신저가 강도',
    '시장 확산도(20·60일)',
    '상승 거래대금 비율',
    '20일 상승·하락 확산',
    '20일 실현변동성(동일가중 수익률)',
}


def valid_score(x):
    return (isinstance(x, (int, float))
            and not isinstance(x, bool)
            and math.isfinite(x) and 0 <= x <= 100)


def audit_market_sentiment(d):
    errors = []
    dates = [r['date'] for r in d['history']]
    markets = d.get('market_sentiment')
    if not isinstance(markets, dict) or set(markets) != set(MARKETS):
        return ['Market sentiment: expected KOSPI and KOSDAQ']

    for market in MARKETS:
        def check(ok, message):
            if not ok:
                errors.append(f'{market}: {message}')

        m = markets[market]
        history = m['history']
        check([r['date'] for r in history] == dates,
              'sentiment history date mismatch')
        scores = [r['score'] for r in history]
        check(all(x is None or valid_score(x) for x in scores),
              'invalid historical score')
        components = m['components']
        check(len(components) == 5 and
              {c['name'] for c in components} == COMPONENTS,
              'unexpected components')
        ready = all(valid_score(c['score']) and
                    c['observations'] == 252 for c in components)
        check(ready, 'component score or observations invalid')
        check(valid_score(m['score']), 'invalid latest score')
        if ready and len(components) == 5 and valid_score(m['score']):
            check(abs(m['score'] - sum(c['score'] for c in components) / 5) <= 0.11,
                  'component mean mismatch')
        for field, offset in [('score', 1), ('week', 6), ('month', 22)]:
            check(len(scores) >= offset and valid_score(m[field])
                  and m[field] == scores[-offset],
                  f'{field} history mismatch')
        if len(dates) >= 755:
            recent = scores[-252:]
            check(len(recent) == 252 and all(valid_score(x) for x in recent),
                  'incomplete one-year history')
            avg = m['year_avg']
            check(valid_score(avg), 'invalid one-year average')
            if len(recent) == 252 and all(valid_score(x) for x in recent) and valid_score(avg):
                check(abs(avg - sum(recent) / 252) <= 0.11,
                      'one-year mean mismatch')
        print(f"Market sentiment audit: {market} score={m['score']} "
              f"week={m['week']} month={m['month']} year_avg={m['year_avg']}",
              flush=True)
    return errors
