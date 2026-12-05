from collections import Counter
import math


def audit_classification(d, rows, meta_info, classify):
    errors, warnings = [], []

    def check(ok, message):
        if not ok:
            errors.append(message)

    market_date = d['date']
    stocks = d['stocks']

    raw = {r['key']: r for r in rows}
    shown = {s['key']: s for s in stocks}

    check(
        len(raw) == len(rows),
        'Duplicate raw stock keys'
    )

    check(
        len(shown) == len(stocks),
        'Duplicate dashboard stock keys'
    )

    check(
        set(raw) == set(shown),
        'Raw/dashboard stock universe mismatch'
    )

    if meta_info.get('date') == market_date:
        meta = meta_info.get('items', {})

        if not isinstance(meta, dict):
            raise ValueError('Invalid instrument metadata')

        for key, item in meta.items():
            if (
                not isinstance(item, dict)
                or not isinstance(item.get('kind', ''), str)
                or not isinstance(item.get('group', ''), str)
            ):
                raise ValueError(
                    f'Invalid instrument metadata: {key}'
                )
    else:
        meta = {}
        warnings.append(
            'Current-date KRX metadata unavailable'
        )

    counts = Counter(s['market'] for s in stocks)

    check(
        d.get('markets') == dict(counts),
        'Dashboard market count mismatch'
    )

    check(
        set(counts) <= {'KOSPI', 'KOSDAQ'},
        'Unknown market'
    )

    stats = {
        m: Counter()
        for m in ('KOSPI', 'KOSDAQ')
    }

    for key, s in shown.items():
        if key not in raw or s['market'] not in stats:
            continue

        r = raw[key]
        m = stats[s['market']]

        m['total'] += 1

        check(
            all(
                s.get(f) == r[f]
                for f in ('key', 'market', 'code', 'name')
            ),
            f'Stock identity mismatch: {key}'
        )

        kind, source = classify(r, meta)

        check(
            (s.get('kind'), s.get('class_source'))
            == (kind, source),
            f'Classification mismatch: {key}'
        )

        active = float(r['volume']) > 0

        check(
            s.get('active') is active,
            f'Active status mismatch: {key}'
        )

        eligible = active and kind.startswith('보통주')

        m['matched'] += int(key in meta)

        m['direct'] += int(
            source == 'KRX 종목기본정보'
        )

        m['rule_excluded'] += int(
            source == '종목명/증권구분'
        )

        m['estimated'] += int(
            source == '코드/종목명 추정'
        )

        m['ordinary'] += int(
            kind.startswith('보통주')
        )

        m['active_ordinary'] += int(eligible)

        m['ranked'] += int(
            s.get('rs') is not None
        )

        if (
            source == 'KRX 종목기본정보'
            and kind.startswith('보통주')
        ):
            check(
                meta[key]['kind'] == '보통주',
                f'Unexpected ordinary instrument type: {key}'
            )

        if s.get('rs') is not None:
            check(
                eligible,
                f'Ineligible RS stock: {key}'
            )

            rs_market = s.get('rs_market')

            check(
                isinstance(rs_market, (int, float))
                and not isinstance(rs_market, bool)
                and math.isfinite(rs_market)
                and 1 <= rs_market <= 99,
                f'Invalid market RS: {key}'
            )
        else:
            check(
                s.get('rs_market') is None,
                f'Market RS without overall RS: {key}'
            )

        if s.get('passed') or s.get('vcp') is not None:
            check(
                eligible
                and s.get('rs') is not None
                and s.get('passed') is True,
                f'Ineligible screener result: {key}'
            )

    check(
        d.get('verified_classification')
        == sum(m['direct'] for m in stats.values()),
        'Verified classification count mismatch'
    )

    for market, m in stats.items():

        check(
            m['direct'] + m['rule_excluded']
            + m['estimated'] == m['total'],
            f'{market}: classification totals mismatch'
        )

        if m['matched'] < m['total']:
            warnings.append(
                f'{market}: metadata unmatched '
                f'{m["total"] - m["matched"]}'
            )

        if m['estimated']:
            warnings.append(
                f'{market}: estimated classifications '
                f'{m["estimated"]}'
            )

    extra = len(set(meta) - set(raw))

    if extra:
        warnings.append(
            f'Metadata-only instruments: {extra}'
        )

    return stats, errors, warnings
