"""Audit immutable history and recover missing observations from real artifacts."""
import argparse
import gzip
import json
import os
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from group_history import archive, canonical, date, digest
from group_history_rebuild import read_record, BASIS

START = '20261209'
DATASET = 'cbb4a538ec4978d363100420'
OBSERVED = 'observed_dashboard_not_historical_point_in_time'
MAX_RUNS = 40


def load(path):
    return json.loads(
        path.read_text(encoding='utf-8')
    )


def check_rebuilt(store, dataset=DATASET, count=802):

    root = store / 'datasets' / dataset
    m = load(root / 'manifest.json')
    dates = m['dates']

    if (
        digest(canonical(m))[:24] != dataset
        or m['basis'] != BASIS
        or len(dates) != count
        or dates != sorted(set(dates))
    ):
        raise ValueError('Rebuilt manifest mismatch')

    for d in dates:
        date(d)

    files = {
        p.name: p
        for p in (root/'days').glob('*.json.gz')
    }

    if set(files) != {
        d+'.json.gz' for d in dates
    }:
        raise ValueError(
            'Rebuilt archive missing or extra files'
        )

    for p in files.values():
        read_record(p, dataset)

    return len(files)


def market_calendar(data):

    days = sorted(
        date(p.name[:-7])
        for p in (data/'days').glob('*.csv.gz')
    )

    if not days or START not in days:
        raise ValueError(
            'Observation baseline missing from market data'
        )

    holidays = set(load(data/'holidays.json'))

    expected = []

    d = datetime.strptime(
        START, '%Y%m%d'
    ).date()

    end = datetime.strptime(
        days[-1], '%Y%m%d'
    ).date()

    while d <= end:

        s = d.strftime('%Y%m%d')

        if d.weekday() < 5 and s not in holidays:
            expected.append(s)

        d += timedelta(days=1)

    raw = {d for d in days if d >= START}

    if raw - set(expected):
        raise ValueError('Unexpected market dates')

    return set(expected), raw, set(days)


def check_observed(store, raw_days):

    observed = set()

    for p in sorted(
        (store/'days').glob('*.json.gz')
    ):

        d = date(p.name[:-8])

        check_record(p, d)

        if d not in raw_days:
            raise ValueError(
                'Observation not in market data: '+d
            )

        observed.add(d)

    for p in sorted(
        (store/'revisions').glob('*/*.json.gz')
    ):

        d = date(p.parent.name)

        if d not in observed:
            raise ValueError(
                'Revision without first observation: '+d
            )

        if check_record(p, d)+'.json.gz' != p.name:
            raise ValueError(
                'Revision filename hash mismatch'
            )

    return observed


def check_record(path, day):

    x = json.loads(
        gzip.decompress(path.read_bytes())
    )

    data, source = x['data'], x['source']

    h = digest(canonical(data))

    if (
        data['market_date'] != day
        or data['basis'] != OBSERVED
        or h != x['content_sha256']
        or not source['run_id']
    ):
        raise ValueError(
            'Observation integrity error: '+str(path)
        )

    return h


def gh(*args):

    return subprocess.check_output(
        ['gh', *args],
        text=True,
        timeout=120
    )


def valid_source(run, repo):

    return (
        run['repository']['full_name'] == repo
        and run['head_repository']['full_name'] == repo
        and run['head_branch'] == 'main'
        and run['path'] == '.github/workflows/refresh.yml'
        and run['status'] == 'completed'
        and run['conclusion'] == 'success'
    )


def validated_state(state):

    manifest = {}

    for line in (
        state/'dashboard.sha256'
    ).read_text().splitlines():

        h, name = line.split(maxsplit=1)

        if name in manifest:
            raise ValueError(
                'Duplicate artifact checksum'
            )

        manifest[name] = h

    if set(manifest) != {
        'dashboard.json',
        'charts.tar.gz'
    }:
        raise ValueError(
            'Invalid artifact checksum manifest'
        )

    for name, h in manifest.items():

        if digest((state/name).read_bytes()) != h:
            raise ValueError(
                'Artifact checksum mismatch: '+name
            )

    b = (state/'dashboard.json').read_bytes()

    return (
        b,
        date(json.loads(b)['date']),
        (state/'fingerprint.txt').read_text().strip()
    )


def recover(store, missing, repo):

    restored = []
    inspected = 0
    unavailable = 0

    if not missing:
        return restored, inspected, unavailable

    runs = json.loads(gh(
        'api',
        '--method','GET',
        f'repos/{repo}/actions/workflows/refresh.yml/runs',
        '-f','branch=main',
        '-f','status=success',
        '-F','per_page=100'
    ))['workflow_runs']

    runs = sorted(
        runs[:MAX_RUNS],
        key=lambda r:r['updated_at']
    )

    for r in runs:

        if not missing:
            break

        if not valid_source(r, repo):
            continue

        inspected += 1

        name = f"dashboard-state-{r['run_attempt']}"

        try:

            arts = json.loads(gh(
                'api',
                f"repos/{repo}/actions/runs/{r['id']}/artifacts?per_page=100"
            ))['artifacts']

            if not any(
                x['name']==name and not x['expired']
                for x in arts
            ):
                unavailable += 1
                continue

            with tempfile.TemporaryDirectory() as tmp:

                gh(
                    'run','download',str(r['id']),
                    '--repo',repo,
                    '--name',name,
                    '--dir',tmp
                )

                b,d,fingerprint = validated_state(
                    Path(tmp)
                )

                if d not in missing:
                    continue

                status,path = archive(
                    b,r,fingerprint,store
                )

                if status != 'NEW':
                    raise ValueError(
                        'Recovery attempted to modify existing date'
                    )

                check_record(path,d)

                missing.remove(d)
                restored.append(d)

                print(
                    'Recovered observation:',
                    d,'run',r['id'],
                    flush=True
                )

        except (
            subprocess.SubprocessError,
            OSError,
            ValueError,
            KeyError
        ) as e:

            unavailable += 1

            print(
                'Source unavailable or invalid:',
                r['id'],
                type(e).__name__,
                flush=True
            )

    return restored, inspected, unavailable


def main():

    p = argparse.ArgumentParser()

    for arg in (
        'data',
        'observed',
        'rebuilt',
        'report'
    ):
        p.add_argument(
            '--'+arg,
            type=Path,
            required=True
        )

    p.add_argument(
        '--repair',
        action='store_true'
    )

    a = p.parse_args()

    n = check_rebuilt(a.rebuilt)

    print(
        'Rebuilt integrity: PASS',
        n,
        flush=True
    )

    expected,raw,all_days = market_calendar(
        a.data
    )

    observed = check_observed(
        a.observed,
        all_days
    )

    missing = raw-observed

    before = sorted(missing)

    restored = []
    inspected = 0
    unavailable = 0

    if a.repair and missing:

        restored,inspected,unavailable = recover(
            a.observed,
            set(missing),
            os.environ['GITHUB_REPOSITORY']
        )

    observed = check_observed(
        a.observed,
        all_days
    )

    report = dict(
        rebuilt_verified=n,

        latest_market=max(raw),

        expected_observations=len(expected),

        observed=len(expected & observed),

        missing_before=before,

        restored=restored,

        missing_observations=sorted(
            raw-observed
        ),

        missing_market=sorted(
            expected-raw
        ),

        inspected_runs=inspected,

        unavailable_sources=unavailable
    )

    report['ok'] = not (
        report['missing_observations']
        or report['missing_market']
    )

    a.report.write_bytes(
        canonical(report)
    )

    print(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2
        ),
        flush=True
    )

    print(
        'Group history audit:',
        'PASS' if report['ok'] else 'GAPS REMAIN',
        flush=True
    )


if __name__=='__main__':
    main()
