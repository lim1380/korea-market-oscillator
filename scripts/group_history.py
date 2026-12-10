"""Archive validated daily group observations without changing dashboard data."""
import argparse
import gzip
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

SCOPES = ('active', 'core', 'supply', 'rd', 'all')
PERIODS = {'1m', '3m', '6m', '12m'}


def canonical(x):
    return json.dumps(
        x,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
        allow_nan=False
    ).encode('utf-8')


def digest(b):
    return hashlib.sha256(b).hexdigest()


def date(s):
    if (
        not isinstance(s, str)
        or not re.fullmatch(r'\d{8}', s)
    ):
        raise ValueError('Invalid market date')

    datetime.strptime(s, '%Y%m%d')

    return s


def groups(rows, key):

    if not isinstance(rows, list) or not rows:
        raise ValueError('Group list missing')

    ids = [g[key] for g in rows]

    if (
        any(
            not isinstance(k, str) or not k
            for k in ids
        )
        or len(ids) != len(set(ids))
    ):
        raise ValueError(
            'Invalid or duplicate group ID'
        )

    for g in rows:

        if set(g['periods']) != PERIODS:
            raise ValueError('Invalid RS periods')

        for k in (
            'rotation',
            'turnover',
            'breadth',
            'breadth_changes'
        ):
            if not isinstance(g[k], dict):
                raise ValueError(
                    'Missing group metrics: ' + k
                )

    return sorted(rows, key=lambda g: g[key])


def payload(d):

    day = date(d['date'])

    sectors = groups(
        d['sectors'],
        'sector'
    )

    t = d['themes']

    if (
        t['market_date'] != day
        or t['schema_version'] != 1
    ):
        raise ValueError(
            'Theme schema or market date mismatch'
        )

    status = t['status']

    if status not in (
        'ready',
        'unavailable',
        'ahead'
    ):
        raise ValueError('Unknown theme status')

    scopes = t['scopes']

    if status == 'ready':

        if (
            date(t['theme_date']) > day
            or set(scopes) != set(SCOPES)
        ):
            raise ValueError(
                'Theme dates/scopes mismatch'
            )

        stock_keys = {
            s['key'] for s in d['stocks']
        }

        scopes = {
            s: groups(scopes[s], 'theme_id')
            for s in SCOPES
        }

        ids = {
            g['theme_id']
            for g in scopes['all']
        }

        for rows in scopes.values():

            if {
                g['theme_id'] for g in rows
            } != ids:
                raise ValueError(
                    'Theme ID mismatch'
                )

            for g in rows:

                keys = g['member_keys']

                if (
                    len(keys) != len(set(keys))
                    or not set(keys) <= stock_keys
                ):
                    raise ValueError(
                        'Invalid theme member keys'
                    )

    elif scopes:

        raise ValueError(
            'Unexpected unavailable theme groups'
        )

    return {
        'schema_version': 1,

        'market_date': day,

        'sectors': sectors,

        'themes': {
            k: v for k, v in t.items()
            if k != 'scopes'
        } | {
            'scopes': scopes
        },

        'basis': (
            'observed_dashboard_not_historical_point_in_time'
        )
    }


def checked_hash(path):

    with gzip.open(
        path,
        'rt',
        encoding='utf-8'
    ) as f:
        old = json.load(f)

    h = digest(canonical(old['data']))

    if h != old['content_sha256']:
        raise ValueError(
            'Archive content hash mismatch: '
            + str(path)
        )

    return h


def archive(
    dashboard_bytes,
    source,
    fingerprint,
    store
):

    d = json.loads(dashboard_bytes)

    data = payload(d)

    day = data['market_date']

    h = digest(canonical(data))

    if not re.fullmatch(
        r'[0-9a-f]{64}',
        fingerprint
    ):
        raise ValueError('Invalid fingerprint')

    first = (
        store
        / 'days'
        / (day + '.json.gz')
    )

    if first.exists():

        if checked_hash(first) == h:
            return 'DUPLICATE', first

        path = (
            store
            / 'revisions'
            / day
            / (h + '.json.gz')
        )

        if path.exists():

            if checked_hash(path) != h:
                raise ValueError(
                    'Revision hash mismatch'
                )

            return 'DUPLICATE', path

        status = 'REVISION'

    else:

        path = first
        status = 'NEW'

    doc = {
        'data': data,

        'content_sha256': h,

        'source': {
            'run_id': source['id'],

            'run_attempt': source['run_attempt'],

            'head_sha': source['head_sha'],

            'run_updated_at': source['updated_at'],

            'dashboard_updated': d['updated'],

            'dashboard_sha256': digest(
                dashboard_bytes
            ),

            'build_fingerprint': fingerprint,

            'archived_at': datetime.now(
                timezone.utc
            ).isoformat()
        }
    }

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Exclusive creation:
    # Never overwrite an observation.

    with path.open('xb') as f:

        f.write(
            gzip.compress(
                canonical(doc),
                compresslevel=6,
                mtime=0
            )
        )

    if checked_hash(path) != h:
        raise ValueError(
            'New archive verification failed'
        )

    return status, path


def main():

    p = argparse.ArgumentParser()

    p.add_argument(
        '--state',
        type=Path,
        required=True
    )

    p.add_argument(
        '--source',
        type=Path,
        required=True
    )

    p.add_argument(
        '--store',
        type=Path,
        required=True
    )

    a = p.parse_args()

    source = json.loads(
        a.source.read_text()
    )

    status, path = archive(
        (a.state / 'dashboard.json').read_bytes(),

        source,

        (a.state / 'fingerprint.txt')
        .read_text()
        .strip(),

        a.store
    )

    print(
        'Group history:',
        status,
        path.relative_to(a.store)
    )

    print('Group history validation: PASS')


if __name__ == '__main__':
    main()
