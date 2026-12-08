"""Integrate a pinned theme snapshot into the daily dashboard."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / 'theme-store'

FILES = (
    'state.json.gz',
    'theme_memberships.csv',
    'summary.json'
)


def snapshot_signature(store=STORE):

    paths = [
        store / name
        for name in FILES
    ]

    present = [
        p.is_file()
        for p in paths
    ]

    if not any(present):
        return None

    if not all(present):
        raise ValueError(
            'Incomplete theme snapshot'
        )

    h = hashlib.sha256()

    for p in paths:

        h.update(
            p.name.encode() + b'\0'
        )

        h.update(
            hashlib.sha256(
                p.read_bytes()
            ).digest()
        )

    return h.hexdigest()


def source(store, market_date):

    signature = snapshot_signature(store)

    info = dict(
        schema_version=1,
        market_date=market_date,
        snapshot_sha256=signature,
        theme_date=None,
        status='unavailable',
        scopes={}
    )

    if signature is None:
        return info, [], {}

    from theme_auto import RULES
    from theme_metrics import read_snapshot

    names = {
        t:x[0]
        for t,x in RULES.items()
    }

    day, rows = read_snapshot(
        store, names
    )

    info.update(
        theme_date=day,
        input_memberships=len(rows),

        status=(
            'ahead'
            if day > market_date
            else 'ready'
        )
    )

    return info, rows, names


def build_dashboard_themes(
    stocks, adj, unknown,
    volume, value,
    benchmark, scale,
    known, high, low,
    store=STORE
):

    info, rows, names = source(
        store,
        str(adj.index[-1])
    )

    if info['status'] != 'ready':

        print(
            '::warning::Theme snapshot:',
            info['status'],
            flush=True
        )

        return info

    from theme_metrics import (
        build_theme_metrics, audit
    )

    from theme_breadth import (
        build, verify
    )

    # Reuse the daily build's matrices.
    # Do not read KRX files again.

    (
        adj, unknown,
        volume, value,
        scale, known,
        high, low
    ) = (
        x.iloc[-275:]

        for x in (
            adj, unknown,
            volume, value,
            scale, known,
            high, low
        )
    )

    dates = list(adj.index)

    scopes, dropped = build_theme_metrics(
        stocks,
        adj,
        unknown,
        volume,
        value,
        rows,
        names
    )

    audit(scopes, dates)

    build(
        stocks,
        adj,
        unknown,
        volume,
        value,
        scopes,
        benchmark.reindex(adj.index),

        dict(
            scale=scale,
            known=known,
            high=high,
            low=low
        )
    )

    verify(scopes)

    info.update(
        dates=dates,
        sessions=len(dates),
        scopes=scopes,
        dropped=dropped,
        default_scope='active',

        membership_basis=(
            'current_snapshot_not_point_in_time'
        ),

        vcp_basis=(
            'trend_template_and_vcp_v2_ready; '
            'invalid_data_excluded'
        )
    )

    print(
        'Dashboard theme integration: PASS',
        len(names),
        'themes',
        flush=True
    )

    return info


def validate_dashboard_themes(
    d, store=STORE
):

    expected, rows, names = source(
        store, d['date']
    )

    t = d.get('themes')

    if not isinstance(t, dict):

        raise ValueError(
            'Dashboard themes missing'
        )

    for k, v in expected.items():

        if (
            k != 'scopes'
            and t.get(k) != v
        ):

            raise ValueError(
                'Theme metadata mismatch: ' + k
            )

    if expected['status'] != 'ready':

        if t != expected:

            raise ValueError(
                'Unexpected unavailable theme payload'
            )

        return

    from theme_metrics import (
        SCOPES, audit
    )

    from theme_breadth import verify

    dates = [
        r['date']
        for r in d['history']
    ][-275:]

    if (
        t['dates'] != dates
        or t['sessions'] != len(dates)
    ):

        raise ValueError(
            'Theme trading dates mismatch'
        )

    if (
        t.get('default_scope') != 'active'

        or t.get('membership_basis')
        != 'current_snapshot_not_point_in_time'
    ):

        raise ValueError(
            'Theme scope metadata mismatch'
        )

    by = {
        s['key']:s
        for s in d['stocks']
    }

    scopes = t['scopes']

    if set(scopes) != set(SCOPES):

        raise ValueError(
            'Theme scope set mismatch'
        )

    from collections import Counter

    dropped = Counter()

    for r in rows:

        s = by.get(r['key'])

        if s is None:

            dropped['missing_market_key'] += 1

        elif not s['kind'].startswith('보통주'):

            dropped['not_ordinary'] += 1

    if t['dropped'] != dict(dropped):

        raise ValueError(
            'Theme dropped membership mismatch'
        )

    for scope, roles in SCOPES.items():

        groups = scopes[scope]

        if (
            len(groups) != len(names)

            or {
                g['theme_id']
                for g in groups

            } != set(names)
        ):

            raise ValueError(
                'Theme group set mismatch'
            )

        for g in groups:

            tid = g['theme_id']

            keys = sorted({

                r['key']

                for r in rows

                if r['theme_id'] == tid
                and r['category'] in roles
                and r['key'] in by

                and by[r['key']]['kind']
                .startswith('보통주')
            })

            if (
                g['theme_name'] != names[tid]

                or g['member_keys'] != keys

                or g['member_count'] != len(keys)

                or g['active_count'] != sum(
                    bool(by[k]['active'])
                    for k in keys
                )
            ):

                raise ValueError(
                    'Theme membership mismatch: '
                    + tid
                )

    audit(scopes, dates)

    verify(scopes)

    print(
        'Dashboard theme validation: PASS',
        flush=True
    )
