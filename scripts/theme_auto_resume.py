import json
import os
import time

from pathlib import Path
from theme_auto import manifest, analyze
from theme_source import DartClient


ENGINE = '41ec555ee4d67a316267d1f035933cfccf3c032f'
BASE_RUN = '47869903737'

IDENTITY = (
    'key',
    'code',
    'market',
    'name',
    'rcept_no',
    'source_url'
)


def recover():

    day, rows, digest = manifest()

    expected = {
        r['key']: r
        for r in rows
    }

    records = {}

    state = Path('theme_recovery_state')
    state.mkdir(exist_ok=True)

    meta = {
        'engine_sha': ENGINE,
        'base_run': BASE_RUN,
        'market_date': day,
        'manifest_sha256': digest
    }

    def complete(r):

        x = records.get(r['key'], {})

        return x.get('status') == (
            'analyzed'
            if r['status'] == 'ready'
            else r['status']
        )

    def load(path):

        seen = set()

        for x in json.loads(
            path.read_text(encoding='utf-8')
        ):

            k = x['key']
            r = expected.get(k)

            if (
                k in seen
                or r is None
                or x.get('manifest_sha256') != digest
                or any(
                    x.get(f) != r[f]
                    for f in IDENTITY
                )
                or not isinstance(
                    x.get('candidates'), list
                )
            ):
                raise ValueError(
                    'Invalid saved record: ' + k
                )

            seen.add(k)

            if r['status'] == 'ready':

                if x['status'] not in (
                    'analyzed',
                    'document_error',
                    'parse_failed'
                ):
                    raise ValueError(
                        'Invalid ready status: ' + k
                    )

                if (
                    x['status'] == 'analyzed'
                    and x.get('body_chars', 0) < 200
                ):
                    raise ValueError(
                        'Invalid analyzed record: ' + k
                    )

            elif x['status'] != r['status']:

                raise ValueError(
                    'Invalid excluded status: ' + k
                )

            if complete(r):

                if (
                    x['status'] == records[k]['status']
                    and x != records[k]
                ):
                    raise ValueError(
                        'Conflicting saved result: ' + k
                    )

                continue

            records[k] = x

    def save():

        tmp = state / 'stock_results.tmp'

        tmp.write_text(
            json.dumps(
                list(records.values()),
                ensure_ascii=False
            ),
            encoding='utf-8'
        )

        tmp.replace(
            state / 'stock_results.json'
        )

        (state / 'state.json').write_text(
            json.dumps(meta),
            encoding='utf-8'
        )

    # Restore the original successful results.

    load(
        Path('base_results/stock_results.json')
    )

    # Restore a previous recovery checkpoint.

    previous = Path('previous_recovery')

    if previous.exists():

        if json.loads(
            (previous/'state.json').read_text(
                encoding='utf-8'
            )
        ) != meta:

            raise ValueError(
                'Previous recovery version mismatch'
            )

        load(
            previous/'stock_results.json'
        )

    # Fill excluded rows without requesting DART.

    for r in rows:

        if (
            r['status'] != 'ready'
            and not complete(r)
        ):

            x = analyze(None, r)

            x['manifest_sha256'] = digest

            records[r['key']] = x

    save()

    todo = [
        r for r in rows
        if not complete(r)
    ]

    print(
        'Reused or excluded:',
        len(rows)-len(todo),
        'DART remaining:',
        len(todo),
        flush=True
    )

    if todo:

        client = DartClient(
            os.environ.get('DART_API_KEY','')
        )

        started = time.monotonic()
        errors = 0

        for i,r in enumerate(todo,1):

            # Save state before the job time limit.

            if time.monotonic()-started > 100*60:

                print(
                    'Soft time limit; checkpoint saved',
                    flush=True
                )

                break

            x = analyze(client,r)

            x['manifest_sha256'] = digest

            records[r['key']] = x

            save()

            errors = (
                errors+1
                if x['status']=='document_error'
                else 0
            )

            if (
                i%10==0
                or x['status']!='analyzed'
                or i==len(todo)
            ):

                print(
                    'Recovery:',
                    i,
                    '/',
                    len(todo),
                    r['key'],
                    x['status'],
                    flush=True
                )

            # Avoid wasting requests during outages.

            if errors >= 2:

                print(
                    'Circuit breaker: two consecutive '
                    'document errors',
                    flush=True
                )

                break

    pending = [
        r['key']
        for r in rows
        if not complete(r)
    ]

    print(
        'Recovery remaining:',
        len(pending),
        flush=True
    )

    if pending:

        raise RuntimeError(
            'Recovery incomplete; '
            'reuse checkpoint on next run'
        )

    out = Path('theme_shards')
    out.mkdir(exist_ok=True)

    with (
        out/'shard-recovered.jsonl'
    ).open(
        'w',
        encoding='utf-8'
    ) as f:

        for r in rows:

            f.write(
                json.dumps(
                    records[r['key']],
                    ensure_ascii=False
                )+'\n'
            )

    print(
        'Recovery complete:',
        len(records),
        flush=True
    )


if __name__ == '__main__':
    recover()
