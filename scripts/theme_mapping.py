import csv
import re

from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlparse


FIELDS = (
    'theme_id',
    'theme_name',
    'code',
    'market',
    'name',
    'role',
    'source_type',
    'source_url',
    'evidence',
    'reviewed_on'
)

MARKETS = {'KOSPI', 'KOSDAQ'}

ROLES = {
    'product',
    'equipment',
    'material',
    'component',
    'service',
    'software',
    'infrastructure'
}

SOURCE_TYPES = {
    'official',
    'filing',
    'news',
    'research'
}


def load_theme_mapping(path):
    path = Path(path)

    themes = {}
    by_stock = defaultdict(list)
    names = {}
    seen = set()

    with path.open(
        encoding='utf-8-sig',
        newline=''
    ) as f:

        reader = csv.DictReader(f)

        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError(
                'Invalid themes.csv header'
            )

        for line, raw in enumerate(
            reader,
            start=2
        ):
            if (
                set(raw) != set(FIELDS)
                or any(
                    raw[k] is None
                    for k in FIELDS
                )
            ):
                raise ValueError(
                    f'Invalid CSV row: {line}'
                )

            r = {
                k: raw[k].strip()
                for k in FIELDS
            }

            if not all(r.values()):
                raise ValueError(
                    f'Empty theme field: {line}'
                )

            tid = r['theme_id']
            name = r['theme_name']
            code = r['code']
            market = r['market']

            if not re.fullmatch(
                r'[A-Z][A-Z0-9_]{0,39}',
                tid
            ):
                raise ValueError(
                    f'Invalid theme ID: {line}'
                )

            if not re.fullmatch(
                r'[0-9A-Z]{6}',
                code
            ):
                raise ValueError(
                    f'Invalid stock code: {line}'
                )

            if market not in MARKETS:
                raise ValueError(
                    f'Invalid market: {line}'
                )

            if r['role'] not in ROLES:
                raise ValueError(
                    f'Invalid theme role: {line}'
                )

            if (
                r['source_type']
                not in SOURCE_TYPES
            ):
                raise ValueError(
                    f'Invalid source type: {line}'
                )

            url = urlparse(r['source_url'])

            if (
                url.scheme != 'https'
                or not url.hostname
                or url.username
                or url.password
            ):
                raise ValueError(
                    f'Invalid source URL: {line}'
                )

            try:
                reviewed = date.fromisoformat(
                    r['reviewed_on']
                )

                if (
                    reviewed.isoformat()
                    != r['reviewed_on']
                ):
                    raise ValueError()

            except ValueError:
                raise ValueError(
                    f'Invalid review date: {line}'
                ) from None

            key = f'{market}:{code}'
            pair = (tid, key)

            if pair in seen:
                raise ValueError(
                    f'Duplicate theme member: {pair}'
                )

            seen.add(pair)

            if (
                tid in themes
                and themes[tid]['name'] != name
            ):
                raise ValueError(
                    f'Inconsistent theme name: {tid}'
                )

            if (
                name in names
                and names[name] != tid
            ):
                raise ValueError(
                    f'Duplicate theme name: {name}'
                )

            names[name] = tid

            group = themes.setdefault(
                tid,
                {
                    'theme_id': tid,
                    'name': name,
                    'members': []
                }
            )

            group['members'].append({
                **r,
                'key': key
            })

            by_stock[key].append(tid)

    if not themes:
        raise ValueError(
            'No theme mapping records'
        )

    for group in themes.values():
        group['members'].sort(
            key=lambda x: x['key']
        )

    return {
        'themes': dict(sorted(themes.items())),

        'by_stock': {
            k: sorted(v)
            for k,v in sorted(
                by_stock.items()
            )
        }
    }


def audit_theme_universe(
    mapping, stock_keys
):
    known = set(stock_keys)
    mapped = set(mapping['by_stock'])

    return {
        'theme_count': len(
            mapping['themes']
        ),

        'membership_count': sum(
            len(g['members'])

            for g in mapping[
                'themes'
            ].values()
        ),

        'unique_stocks': len(mapped),

        'matched': len(mapped & known),

        'unmatched': sorted(
            mapped - known
        ),

        'multiple_themes': sum(
            len(v) > 1

            for v in mapping[
                'by_stock'
            ].values()
        )
    }


def read_sector_universe(path):
    with Path(path).open(
        encoding='utf-8-sig',
        newline=''
    ) as f:

        return {
            f"{r['market']}:{r['code']}"

            for r in csv.DictReader(f)
        }


if __name__ == '__main__':
    root = Path(
        __file__
    ).resolve().parents[1]

    data = root / 'data/v2'

    mapping = load_theme_mapping(
        data / 'themes.csv'
    )

    report = audit_theme_universe(
        mapping,
        read_sector_universe(
            data / 'sectors.csv'
        )
    )

    print('Theme mapping:', report)

    for tid, group in mapping[
        'themes'
    ].items():

        print(
            'Theme:',
            tid,
            group['name'],
            len(group['members'])
        )
