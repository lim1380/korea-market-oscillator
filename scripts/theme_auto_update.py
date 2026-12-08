import csv, gzip, hashlib, io, json, os, re, sys, time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from theme_auto_v3 import score

STORE = Path(os.environ.get('THEME_STORE_DIR', 'theme-store'))
BOOT = Path('theme_bootstrap')
STATE = STORE / 'state.json.gz'
PENDING = STORE / 'pending.json.gz'
EXPECTED_VERSION = 'eb7bfdce55bbdf6eae02a14990d2b8f975658c41dead158578f054fa7fa0bd9b'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_csv(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig'))))


def save(path, value):
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':')
    ).encode()

    tmp = path.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(raw, mtime=0))
    tmp.replace(path)


def load(path):
    return json.loads(
        gzip.decompress(path.read_bytes())
    )


def validate(state, version, complete=True):

    if state['feature_version'] != version:
        raise ValueError(
            'Feature version mismatch; migration required'
        )

    rows = state['manifest']
    by = {r['key']: r for r in rows}

    ready = {
        k:r for k,r in by.items()
        if r['status']=='ready'
    }

    records = state['records']

    if (
        len(by)!=len(rows)
        or not set(records)<=set(ready)
    ):
        raise ValueError('Manifest/feature keys mismatch')

    if complete and set(records)!=set(ready):
        raise ValueError('Incomplete feature snapshot')

    for k,x in records.items():

        if (
            x['rcept_no']!=ready[k]['rcept_no']
            or x['body_chars']<200
        ):
            raise ValueError('Invalid feature: '+k)

    refs = state['references']

    if (
        len(refs)!=84
        or len({
            (r['theme_id'],r['corp_code'])
            for r in refs
        })!=84
    ):
        raise ValueError('Reference mapping mismatch')

    return ready


def bootstrap(version):

    if STATE.exists():
        raise ValueError(
            'Store already initialized; use refresh'
        )

    raw = (
        BOOT/'inputs/theme_source_output/report_manifest.csv'
    ).read_bytes()

    rows = read_csv(
        BOOT/'inputs/theme_source_output/report_manifest.csv'
    )

    summary = json.loads(
        (BOOT/'results/summary.json').read_text()
    )

    meta = summary['meta']

    if (
        meta['feature_version']!=version
        or meta['manifest_sha256']!=sha(raw)
        or len(rows)!=2772
    ):
        raise ValueError('Bootstrap source mismatch')

    records = {}

    for n in range(8):

        x = json.loads(
            (
                BOOT/f'shards/theme-features-{n}/shard-{n}.json'
            ).read_text()
        )

        expected = {
            r['key']
            for r in sorted(
                rows,key=lambda r:r['key']
            )[n::8]
            if r['status']=='ready'
        }

        if (
            x['meta']!={**meta,'shard':n}
            or set(x['records'])!=expected
        ):
            raise ValueError('Shard mismatch')

        records.update(x['records'])

    path = BOOT/'results/theme_memberships_v3.csv'
    memberships = read_csv(path)

    by = {r['key']:r for r in rows}

    pairs = {
        (r['theme_id'],r['key']):r
        for r in memberships
    }

    found = {
        (t,k):f
        for k,x in records.items()
        for t,f in x['features'].items()
    }

    refs = [
        {
            **r,
            'corp_code':by[r['key']]['corp_code']
        }

        for r in memberships
        if r['status']=='reference'
    ]

    ref_pairs = {
        (r['theme_id'],r['key'])
        for r in refs
    }

    if (
        len(records)!=2566
        or len(pairs)!=len(memberships)
        or len(memberships)!=3943
        or set(pairs)!=set(found)|ref_pairs
        or Counter(
            r['category'] for r in memberships
        )!=summary['categories']
    ):
        raise ValueError('Bootstrap result mismatch')

    for p,r in pairs.items():

        if (
            r['rcept_no']!=by[p[1]]['rcept_no']
            or (
                p not in ref_pairs
                and r['category']!=score(found.get(p))[0]
            )
        ):
            raise ValueError('Bootstrap membership mismatch')

    state = dict(
        feature_version=version,
        market_date=meta['market_date'],
        last_full_scan=meta['market_date'],
        manifest=rows,
        records=records,
        references=refs
    )

    validate(state,version)

    STORE.mkdir(
        parents=True,
        exist_ok=True
    )

    save(STATE,state)

    (STORE/'theme_memberships.csv').write_bytes(
        path.read_bytes()
    )

    (STORE/'summary.json').write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )

    print(
        'Bootstrap: PASS; 2566 reused; API requests=0'
    )


def scan_recent(client, day, start_day, wanted, previous):

    from theme_source import date_windows, report_rank

    days = (
        datetime.strptime(day,'%Y%m%d')
        - datetime.strptime(start_day,'%Y%m%d')
    ).days+1

    best = dict(previous)

    receipts = {
        r['rcept_no']
        for r in previous.values()
    }

    withdrawn = False

    for start,end in date_windows(day,days=days):

        page=1
        seen=set()

        while True:

            data=client.json(
                'list.json',
                bgn_de=start,
                end_de=end,
                pblntf_ty='A',
                last_reprt_at='N',
                sort='date',
                sort_mth='desc',
                page_no=page,
                page_count=100
            )

            if data['status']=='013' and page==1:
                break

            items=data.get('list',[])

            sig=tuple(
                r.get('rcept_no')
                for r in items
            )

            if (
                not items
                or sig in seen
                or int(data['total_page'])<page
            ):
                raise ValueError('Invalid pagination')

            seen.add(sig)

            for r in items:

                c=r.get('corp_code')

                if c not in wanted:
                    continue

                if (
                    r.get('rcept_no') in receipts
                    and (
                        '철' in (r.get('rm') or '')
                        or '철회' in r.get('report_nm','')
                    )
                ):
                    withdrawn=True

                rank=report_rank(r,day)

                old=report_rank(
                    best.get(c,{}),
                    day
                )

                if rank and (
                    old is None or rank>old
                ):
                    best[c]=r

            if page>=int(data['total_page']):
                break

            page+=1

    return best,withdrawn


def current_manifest(client, day, rows, old):

    from theme_source import (
        parse_corp_codes,
        collect_reports,
        build_manifest
    )

    corp=parse_corp_codes(
        client.archive('corpCode.xml')
    )

    wanted={
        next(iter(corp[r['code']]))

        for r in rows

        if r['scope']=='ordinary'
        and len(corp.get(r['code'],set()))==1
    }

    if not wanted:
        raise ValueError('No eligible corporations')

    previous={
        r['corp_code']:dict(
            corp_code=r['corp_code'],
            report_nm=r['report_name'],
            rcept_dt=r['report_date'],
            rcept_no=r['rcept_no'],
            rm=''
        )

        for r in old['manifest']

        if r['status']=='ready'
        and r['corp_code'] in wanted
    }

    known={
        r['corp_code']

        for r in old['manifest']

        if r['corp_code']
        and r['status'] in (
            'ready',
            'no_periodic_report'
        )
    }

    age=(
        datetime.strptime(day,'%Y%m%d')
        - datetime.strptime(
            old['last_full_scan'],'%Y%m%d'
        )
    ).days

    full=age>=7 or bool(wanted-known)

    if not full:

        start=(
            datetime.strptime(
                old['market_date'],'%Y%m%d'
            )
            - timedelta(days=6)
        ).strftime('%Y%m%d')

        reports,full=scan_recent(
            client,
            day,
            start,
            wanted,
            previous
        )

    if full:
        reports=collect_reports(
            client,wanted,day
        )

    result=build_manifest(
        rows,corp,reports
    )

    ready={
        r['corp_code']

        for r in result

        if r['status']=='ready'
    }

    if len(ready & set(previous)) < .95*len(previous):

        raise ValueError(
            'Unexpected report coverage drop'
        )

    return (
        result,
        day if full else old['last_full_scan']
    )


def reusable(old, pending, rows):

    cache={}

    for state in (old,pending):

        if not state:
            continue

        by={
            r['key']:r
            for r in state['manifest']
        }

        for k,x in state['records'].items():

            cache[
                (
                    by[k]['corp_code'],
                    x['rcept_no']
                )
            ]=x

    return {
        r['key']:cache[
            (
                r['corp_code'],
                r['rcept_no']
            )
        ]

        for r in rows

        if r['status']=='ready'
        and (
            r['corp_code'],
            r['rcept_no']
        ) in cache
    }


def publish(state, rules, stats):

    ready=validate(
        state,state['feature_version']
    )

    refs={
        (r['theme_id'],r['corp_code']):r
        for r in state['references']
    }

    output=[]

    for k,r in sorted(ready.items()):

        x=state['records'][k]['features']

        related={
            t for t,c in refs
            if c==r['corp_code']
        }

        for t in sorted(set(x)|related):

            ref=refs.get(
                (t,r['corp_code']),{}
            )

            cat,reason=(
                (
                    ref['category'],
                    'preserved_reference'
                )
                if ref
                else score(x.get(t))
            )

            output.append(dict(
                theme_id=t,
                theme_name=rules[t][0],
                key=k,
                code=r['code'],
                market=r['market'],
                name=r['name'],
                category=cat,
                status=(
                    'reference' if ref
                    else 'watch' if cat=='WATCH'
                    else 'provisional'
                ),
                reason=reason,
                rcept_no=r['rcept_no'],
                filing_url=r['source_url'],
                reference_url=ref.get(
                    'reference_url',''
                ),
                reference_role=ref.get(
                    'reference_role',''
                ),
                reference_evidence=ref.get(
                    'reference_evidence',''
                ),
                reference_review_due=bool(
                    ref and (
                        ref['rcept_no']!=r['rcept_no']
                        or t not in x
                    )
                ),
                v3_found=t in x,
                signals=json.dumps(
                    x.get(t,{}).get('signals',{}),
                    ensure_ascii=False
                ),
                feature_version=state['feature_version']
            ))

    if (
        not output
        or len({
            (r['theme_id'],r['key'])
            for r in output
        })!=len(output)
    ):
        raise ValueError('Invalid memberships')

    with (STORE/'theme_memberships.csv').open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        w=csv.DictWriter(
            f,fieldnames=list(output[0])
        )

        w.writeheader()
        w.writerows(output)

    summary=dict(
        market_date=state['market_date'],

        features_complete=len(ready),

        memberships=len(output),

        categories=dict(Counter(
            r['category'] for r in output
        )),

        source_statuses=dict(Counter(
            r['status']
            for r in state['manifest']
        )),

        reference_archive=len(refs),

        references_active=sum(
            r['status']=='reference'
            for r in output
        ),

        reference_review_due=sum(
            r['reference_review_due']
            for r in output
        ),

        **stats
    )

    (STORE/'summary.json').write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )

    save(STATE,state)

    PENDING.unlink(missing_ok=True)

    print(
        json.dumps(
            summary,
            ensure_ascii=False
        )
    )

    print('Theme update: PASS')


def refresh(version):

    from theme_source import DartClient,read_universe
    from theme_auto import RULES,read_business
    from theme_auto_v3 import features

    old=load(STATE)
    validate(old,version)

    pending=(
        load(PENDING)
        if PENDING.exists()
        else None
    )

    if pending:
        validate(
            pending,
            version,
            complete=False
        )

    day,rows=read_universe()

    if (
        day<old['market_date']
        or (
            pending
            and day<pending['market_date']
        )
    ):
        raise ValueError('Market date moved backwards')

    if (
        day==old['market_date']
        and not pending
        and os.environ.get('THEME_SCHEDULED')=='true'
    ):

        print('No new market date; skip')
        return 0

    client=DartClient(
        os.environ.get('DART_API_KEY','')
    )

    if pending and pending['market_date']==day:

        manifest=pending['manifest']
        last_full=pending['last_full_scan']

        if (
            {r['key'] for r in rows}
            !={r['key'] for r in manifest}
        ):
            raise ValueError(
                'Pending universe changed on same date'
            )

    else:

        manifest,last_full=current_manifest(
            client,day,rows,old
        )

    records=reusable(
        old,pending,manifest
    )

    reused=len(records)

    state=dict(
        feature_version=version,
        market_date=day,
        last_full_scan=last_full,
        manifest=manifest,
        records=records,
        references=old['references']
    )

    todo=[
        r for r in manifest

        if r['status']=='ready'
        and r['key'] not in records
    ]

    print(
        'Reused:',reused,
        'new/changed:',len(todo),
        flush=True
    )

    started=time.monotonic()
    errors=0

    save(PENDING,state)

    for r in todo[:250]:

        if (
            time.monotonic()-started>75*60
            or client.calls>1100
        ):
            break

        try:

            full,core=read_business(
                client.archive(
                    'document.xml',
                    rcept_no=r['rcept_no']
                )
            )

            if len(full)<200:
                raise ValueError('Missing business body')

            records[r['key']]=dict(
                rcept_no=r['rcept_no'],
                body_chars=len(full),
                core_chars=len(core),
                features=features(full,core,RULES)
            )

            errors=0
            save(PENDING,state)

        except Exception as e:

            print(
                'Feature error:',
                r['key'],
                type(e).__name__,
                flush=True
            )

            errors+=1

            if errors>=2:
                break

    left=sum(
        r['status']=='ready'
        for r in manifest
    )-len(records)

    print(
        'Remaining:',left,
        'API calls:',client.calls,
        flush=True
    )

    if left:

        print(
            'Checkpoint saved; '
            'previous published snapshot unchanged'
        )

        return 2

    publish(
        state,
        RULES,
        dict(
            reused=reused,
            new_success=len(records)-reused,
            api_calls=client.calls
        )
    )

    return 0


if __name__=='__main__':

    from theme_auto_v3 import feature_version

    version=feature_version()

    if version!=EXPECTED_VERSION:
        raise ValueError(
            'Unexpected feature engine version'
        )

    mode=sys.argv[1]

    if mode=='bootstrap':
        bootstrap(version)

    elif mode=='refresh':
        sys.exit(refresh(version))

    else:
        raise ValueError('Invalid mode')
