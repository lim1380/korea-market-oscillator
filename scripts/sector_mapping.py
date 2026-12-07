import csv
import datetime as dt
import re

from collect_sectors import SECTORS


def load_sector_mapping(path, stocks):
    if not path.exists():
        return {}

    current = {
        str(s['code']): s for s in stocks
    }

    seen = set()
    out = {}

    required = {
        'code', 'sector', 'industry_code',
        'market', 'name', 'source',
        'observed_date'
    }

    with path.open(
        encoding='utf-8-sig', newline=''
    ) as f:

        reader = csv.DictReader(f)

        if not required.issubset(
            reader.fieldnames or []
        ):
            raise ValueError(
                'Sector CSV missing columns'
            )

        for r in reader:
            code = r['code']
            industry = r['industry_code']

            if (
                not re.fullmatch(
                    r'[0-9A-Z]{6}', code or ''
                )
                or code in seen
                or not re.fullmatch(
                    r'[0-9]{2,5}', industry or ''
                )
                or not r['sector']
                or SECTORS.get(industry[:2]) != r['sector']
                or r['market'] not in ('KOSPI','KOSDAQ')
                or not r['name']
                or r['source'] != 'OpenDART 기업개황'
            ):
                raise ValueError(
                    f'Invalid sector row: {code}'
                )

            if not re.fullmatch(
                r'[0-9]{8}', r['observed_date'] or ''
            ):
                raise ValueError(
                    f'Invalid sector date: {code}'
                )

            dt.datetime.strptime(
                r['observed_date'], '%Y%m%d'
            )

            seen.add(code)
            s = current.get(code)

            if (
                s
                and s['name'] == r['name']
                and s['market'] == r['market']
                and s['kind'].startswith('보통주')
            ):
                out[code] = r['sector']

    if not seen:
        raise ValueError('Empty sector CSV')

    return out
