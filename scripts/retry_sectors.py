import csv
import json

from collect_sectors import (
    ROOT, DATA, latest_stocks,
    corp_codes, company, match_company,
    normalize_name, write_csv
)

from sector_mapping import load_sector_mapping

OUT = ROOT / 'sector-retry-output'


def main():
    day, rows = latest_stocks()

    path = DATA / 'sectors.csv'

    if not path.exists():
        raise RuntimeError('Existing sectors.csv required')

    with path.open(
        encoding='utf-8-sig', newline=''
    ) as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        old = list(reader)

    current = [
        dict(
            r,
            kind='보통주' if r['ordinary'] else '제외'
        )
        for r in rows
    ]

    valid = load_sector_mapping(path, current)

    missing = [
        r for r in rows
        if r['ordinary'] and r['code'] not in valid
    ]

    print(
        'Sector retry targets:', len(missing),
        flush=True
    )

    lookup = corp_codes() if missing else {}

    merged = {r['code']: r for r in old}

    review = []
    added = 0

    for r in missing:
        code = r['code']
        corps = lookup.get(code, set())

        info = {}
        corp = ''
        result = None
        basis = ''

        if not corps:
            reason = 'no_dart_code'

        elif len(corps) != 1:
            reason = 'duplicate_dart_code'

        else:
            corp = next(iter(corps))
            info = company(corp) or {}

            result, reason = match_company(r, info)

            if result:
                basis = 'stock_name_match'

            elif reason == 'name_mismatch':
                krx_name = normalize_name(r['name'])
                corp_name = normalize_name(
                    info.get('corp_name')
                )

                if krx_name and krx_name == corp_name:
                    candidate = dict(info)
                    candidate['stock_name'] = info['corp_name']

                    result, reason = match_company(
                        r, candidate
                    )

                    if result:
                        basis = 'legal_name_match'

        if result:
            merged[code] = result
            added += 1

        review.append({
            'code': code,
            'market': r['market'],
            'krx_name': r['name'],
            'corp_code': corp,
            'dart_stock_code': info.get('stock_code',''),
            'dart_stock_name': info.get('stock_name',''),
            'dart_corp_name': info.get('corp_name',''),
            'dart_market': info.get('corp_cls',''),
            'industry_code': info.get('induty_code',''),
            'result': 'accepted' if result else 'review',
            'basis': basis,
            'reason': reason or ''
        })

        print(
            'Sector retry:',
            code, r['name'],
            basis if result else reason,
            flush=True
        )

    OUT.mkdir(parents=True, exist_ok=True)

    proposed = OUT / 'sectors-proposed.csv'

    write_csv(
        proposed,
        [merged[k] for k in sorted(merged)],
        fields
    )

    write_csv(
        OUT/'review.csv',
        review,
        [
            'code','market','krx_name','corp_code',
            'dart_stock_code','dart_stock_name',
            'dart_corp_name','dart_market',
            'industry_code','result','basis','reason'
        ]
    )

    final = load_sector_mapping(proposed, current)

    summary = {
        'snapshot_date': day,
        'retry_targets': len(missing),
        'original_mapped': len(valid),
        'newly_accepted': added,
        'final_mapped': len(final),
        'remaining_review': len(missing)-added
    }

    (OUT/'summary.json').write_text(
        json.dumps(
            summary, ensure_ascii=False, indent=2
        ),
        encoding='utf-8'
    )

    print(
        json.dumps(summary,ensure_ascii=False),
        flush=True
    )


if __name__ == '__main__':
    main()
