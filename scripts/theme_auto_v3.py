import argparse, csv, hashlib, inspect, io, json, os, re, time
from collections import Counter, defaultdict
from pathlib import Path

ENGINE = '41ec555ee4d67a316267d1f035933cfccf3c032f'
V2_SHA = '09976cace7b8755fad687072c5097a550457ed7f1b840747a48b1c92e0787368'
EXTRA = {
    'HBM': r'(?<![A-Za-z0-9])HBM[2-9]?(?:E)?(?![A-Za-z0-9])|High\s*Bandwidth\s*Memory|고대역폭\s*메모리',
    'PQC': r'Post[- ]?Quantum\s*Cryptograph(?:y|ic)|양자\s*내성\s*(?:전자서명|보안|암호)|ML[- ]?KEM|ML[- ]?DSA|SLH[- ]?DSA',
    'SEMICON_BACKEND': r'레이저\s*(?:마킹|다이싱|절단)|Laser\s*(?:Marking|Dicing)|웨이퍼\s*레벨\s*패키징|다이\s*본딩',
    'SEMICON_MATERIALS': r'식각액|세정액|전구체|Solid\s*SiC|실리콘\s*카바이드|SiC\s*(?:Ring|링|부품)',
    'SEMICON_FRONTEND': r'원자층\s*증착|플라즈마\s*식각\s*장비|웨이퍼\s*세정\s*장비',
    'POWER_GRID': r'초고압\s*개폐기|전력\s*배전\s*기기|배전용\s*변압기',
    'AI_DATACENTER': r'인공지능\s*데이터\s*센터|AI\s*서버용\s*기판|데이터\s*센터용\s*(?:전력|냉각|변압기)',
    'DC_COOLING': r'데이터\s*센터용\s*칠러|Direct\s*Liquid\s*Cooling|냉각수\s*분배\s*장치',
    'ESS': r'Energy\s*Storage\s*System|ESS용\s*배터리|계통연계\s*저장장치',
    'TEST_SOCKET': r'반도체\s*테스트\s*소켓|Test\s*Socket',
    'GLASS_SUBSTRATE': r'유리\s*코어\s*기판|Glass\s*Core\s*Substrate',
    'OPTICAL_COMM': r'Optical\s*Transceiver|광\s*송수신\s*모듈',
    'ROBOT_REDUCER': r'로봇용\s*정밀\s*감속기|Harmonic\s*Drive',
    'ADC': r'Antibody[- ]Drug\s*Conjugate|항체\s*약물\s*결합체',
    'OBESITY': r'비만\s*신약|비만\s*적응증',
    'BIOSIMILAR': r'바이오\s*복제\s*의약품',
    'NETWORK_SECURITY': r'침입\s*방지\s*장비|차세대\s*방화벽|네트워크\s*접근제어',
    'SPACE_COMM': r'위성\s*통신용\s*단말|저궤도\s*위성용\s*안테나',
}

SEMICON = re.compile(r'반도체|웨이퍼|패키징|패키지|식각|증착|에칭|공정', re.I)

ACTOR = re.compile(r'당사(?:는|가)|자사(?:는|가)|우리\s*회사(?:는|가)|동사(?:는|가)|(?:연결|종속)회사(?:는|가)')

OP = re.compile(r'생산|제조|판매|공급|납품|상용화|출시|운영|제공|수주|영위|양산|기술이전')

ACTIVE = re.compile(r'(?:생산|제조|판매|공급|납품|운영|제공|양산)(?:을|를)?\s*(?:하고\s*있|합니다|한다|중이)|(?:출시|상용화|수주|납품|공급)\s*(?:완료|하였|했)')

DEV = re.compile(r'개발|연구|임상|실증|시제품|후보물질')

FUTURE = re.compile(r'예정|계획|검토|목표|추진|가능성|전망|개발\s*중|연구\s*중')

NEG = re.compile(r'하지\s*않|미영위|미생산|미판매|해당\s*사항\s*없|판매\s*중인\s*제품.{0,20}없')

INDIRECT = re.compile(r'고객사|경쟁사|타사|시장\s*(?:규모|전망|성장|동향)|산업\s*동향')

SUPPLY = re.compile(r'부품|소재|장비|기판|액추에이터|감속기|모듈|ODM|OEM|PCS|배터리|전력\s*인프라|칠러|냉각|검사|본더', re.I)

BROAD = set('HBM AI_DATACENTER ESS ROBOTICS NUCLEAR DEFENSE SHIPBUILDING SOLAR WIND SMR HUMANOID SPACE_COMM K_BEAUTY'.split())

BOUNDARY = re.compile(r'[.!?。]\s+|\n+')

OUT = Path('theme_feature_output')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def context(text, start, end):
    left, right = max(0, start-65), min(len(text), end+75)

    cuts = list(BOUNDARY.finditer(text[left:start]))

    if cuts:
        left += cuts[-1].end()

    cut = BOUNDARY.search(text[end:right])

    if cut:
        right = end + cut.start()

    return text[left:start], text[start:end], text[end:right]


def signal(tid, before, term, after, section):
    ctx = before + term + after

    if NEG.search(ctx):
        return 'negative'

    if INDIRECT.search(ctx):
        return 'indirect'

    if not ACTOR.search(before):
        return 'mention'

    if DEV.search(after) and (FUTURE.search(ctx) or not OP.search(after)):
        return 'rd'

    if OP.search(after) and not FUTURE.search(ctx) and not DEV.search(after):

        role = 'supply' if tid in BROAD and SUPPLY.search(term+after[:35]) else 'core'

        return section + '_' + role + ('_active' if ACTIVE.search(after) else '_op')

    return 'mention'


def features(full, core, rules):
    result = {}

    for tid, (_, original) in rules.items():

        patterns = [('base', original)]

        if tid in EXTRA:
            patterns.append(('extra', re.compile(EXTRA[tid], re.I)))

        counts, evidence, hits = Counter(), {}, Counter()
        seen, seen_text = set(), set()

        for section, text in (('core', core), ('body', full)):

            for origin, pat in patterns:

                for m in pat.finditer(text):

                    before, term, after = context(
                        text, m.start(), m.end()
                    )

                    ctx = before + term + after

                    if origin == 'extra' and tid in ('SEMICON_BACKEND','SEMICON_MATERIALS') and not SEMICON.search(ctx):
                        continue

                    hits[section+'_'+origin] += 1

                    label = signal(
                        tid, before, term, after, section
                    )

                    h = sha(
                        re.sub(r'\s+', ' ', ctx).strip().encode()
                    )

                    identity = (section, m.start()//160, label)

                    if identity in seen or (section,label,h) in seen_text:
                        continue

                    seen.add(identity)
                    seen_text.add((section,label,h))

                    counts[label] += 1

                    if label not in evidence:

                        evidence[label] = dict(
                            section=section,
                            offset=m.start(),
                            term=term[:60],
                            rule=origin,
                            context_sha256=h
                        )

        if hits:

            result[tid] = dict(
                hits=dict(hits),
                signals=dict(counts),
                evidence=evidence
            )

    return result


def feature_version():
    import theme_auto

    regexes = [
        SEMICON, ACTOR, OP, ACTIVE, DEV,
        FUTURE, NEG, INDIRECT, SUPPLY, BOUNDARY
    ]

    payload = [
        ENGINE,
        sha(Path(theme_auto.__file__).read_bytes()),
        EXTRA,
        sorted(BROAD),
        [(p.pattern,p.flags) for p in regexes],
        *[inspect.getsource(f) for f in (
            context, signal, features
        )]
    ]

    return sha(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True
        ).encode()
    )


def score(f):

    if not f:
        return 'WATCH', 'not_found_v3'

    s = f['signals']

    core = s.get('core_core_op',0)+s.get('core_core_active',0)

    supply = s.get('core_supply_op',0)+s.get('core_supply_active',0)

    if core and supply:
        return 'WATCH', 'mixed_role_evidence'

    if core>=2 or s.get('core_core_active',0):
        return 'CORE', 'own_operation_evidence'

    if supply>=2 or s.get('core_supply_active',0):
        return 'SUPPLY', 'own_supply_evidence'

    if not (
        core or supply or any(
            k.startswith('body_') and
            k.endswith(('_active','_op'))
            for k in s
        )
    ) and s.get('rd',0):

        return 'R&D', 'own_development_evidence'

    return 'WATCH', 'insufficient_operation_evidence'


def atomic(path, obj):

    path.parent.mkdir(parents=True,exist_ok=True)

    tmp = path.with_suffix('.tmp')

    tmp.write_text(
        json.dumps(
            obj,
            ensure_ascii=False,
            separators=(',',':')
        ),
        encoding='utf-8'
    )

    tmp.replace(path)


def inputs():
    from theme_auto import manifest, RULES

    day, rows, digest = manifest()

    raw = Path(
        'v2_results/theme_memberships_v2.csv'
    ).read_bytes()

    if sha(raw)!=V2_SHA:
        raise ValueError('V2 artifact hash mismatch')

    old = list(csv.DictReader(
        io.StringIO(raw.decode('utf-8-sig'))
    ))

    by = {r['key']:r for r in rows}

    pairs = {
        (r['theme_id'],r['key']):r
        for r in old
    }

    if (
        len(rows)!=2772
        or len(pairs)!=len(old)
        or len(old)!=3873
        or sum(r['status']=='reference' for r in old)!=84
    ):
        raise ValueError('Baseline size mismatch')

    for (t,k),r in pairs.items():

        x=by[k]

        if (
            t not in RULES
            or x['status']!='ready'
            or r['rcept_no']!=x['rcept_no']
            or r['filing_url']!=x['source_url']
            or any(
                r[f]!=x[f]
                for f in ('code','market','name')
            )
        ):

            raise ValueError(
                'Baseline identity mismatch: '+k
            )

    meta = dict(
        engine=ENGINE,
        market_date=day,
        manifest_sha256=digest,
        feature_version=feature_version()
    )

    return rows,pairs,meta


def shard_rows(rows,n):
    return [
        r for r in rows[n::8]
        if r['status']=='ready'
    ]


def restore(path, selected, meta, n, rules):

    if not path.exists():
        return {}

    data=json.loads(
        path.read_text(encoding='utf-8')
    )

    if data['meta']!={**meta,'shard':n}:
        raise ValueError('Checkpoint version mismatch')

    by={r['key']:r for r in selected}

    for k,x in data['records'].items():

        if (
            k not in by
            or x['rcept_no']!=by[k]['rcept_no']
            or x['body_chars']<200
            or not set(x['features'])<=set(rules)
        ):

            raise ValueError(
                'Invalid checkpoint record: '+k
            )

    return data['records']


def collect(n,mode):

    from theme_auto import RULES, read_business
    from theme_source import DartClient

    rows,_,meta=inputs()

    selected=shard_rows(rows,n)

    path=Path(
        'theme_feature_shard'
    )/f'shard-{n}.json'

    records=restore(
        Path('previous_features')/f'shard-{n}.json',
        selected,meta,n,RULES
    )

    reused=len(records)
    requests=0

    def save():

        atomic(
            path,
            dict(
                meta={**meta,'shard':n},
                records=records,
                stats=dict(
                    reused=reused,
                    requests=requests,
                    new_success=len(records)-reused
                )
            )
        )

    save()

    todo=[
        r for r in selected
        if r['key'] not in records
    ]

    print(
        'Feature shard',n,
        'reused',len(records),
        'remaining',len(todo),
        flush=True
    )

    if mode=='rescore' and todo:

        raise RuntimeError(
            'Offline mode requires complete checkpoint'
        )

    if todo:

        client=DartClient(
            os.environ.get('DART_API_KEY','')
        )

        consecutive=0
        start=time.monotonic()

        for i,r in enumerate(todo,1):

            if time.monotonic()-start>95*60:
                break

            try:

                full,core=read_business(
                    client.archive(
                        'document.xml',
                        rcept_no=r['rcept_no']
                    )
                )

                if len(full)<200:
                    raise ValueError(
                        'Business body unavailable'
                    )

                record=dict(
                    rcept_no=r['rcept_no'],
                    body_chars=len(full),
                    core_chars=len(core),
                    features=features(full,core,RULES)
                )

            except Exception as e:

                print(
                    'Feature error:',
                    r['key'],
                    type(e).__name__,
                    flush=True
                )

                consecutive+=1

            else:

                records[r['key']]=record
                consecutive=0

            requests=client.calls

            save()

            if consecutive>=2:
                break

            if i%20==0 or i==len(todo):

                print(
                    'Feature progress:',
                    n,
                    len(records),'/',len(selected),
                    'requests=',client.calls,
                    flush=True
                )

    print(
        'Feature remaining:',
        n,len(selected)-len(records),
        flush=True
    )

    if len(records)!=len(selected):

        raise RuntimeError(
            'Feature shard incomplete; reuse checkpoint'
        )


def merge():

    from theme_auto import RULES

    rows,old,meta=inputs()

    records={}
    stats=Counter()

    for n in range(8):

        path=Path(
            'feature_shards'
        )/f'theme-features-{n}'/f'shard-{n}.json'

        x=restore(
            path,
            shard_rows(rows,n),
            meta,n,RULES
        )

        records.update(x)

        if path.exists():

            stats.update(
                json.loads(
                    path.read_text(encoding='utf-8')
                )['stats']
            )

    ready={
        r['key']:r for r in rows
        if r['status']=='ready'
    }

    missing=sorted(set(ready)-set(records))

    atomic(
        OUT/'coverage.json',
        dict(
            meta=meta,
            universe=len(rows),
            ready=len(ready),
            completed=len(records),
            missing=missing,
            current_run_stats=dict(stats),
            source_statuses=dict(Counter(
                r['status'] for r in rows
            ))
        )
    )

    if missing:

        raise RuntimeError(
            f'Feature collection incomplete: {len(missing)}'
        )

    found={
        (t,k):f
        for k,x in records.items()
        for t,f in x['features'].items()
    }

    output=[]

    for t,k in sorted(set(old)|set(found)):

        r=ready[k]
        p=old.get((t,k),{})
        f=found.get((t,k),{})

        reference=p.get('status')=='reference'

        cat,reason=(
            (p['category'],'preserved_reference')
            if reference
            else score(f)
        )

        output.append(dict(
            theme_id=t,
            theme_name=RULES[t][0],
            key=k,
            code=r['code'],
            market=r['market'],
            name=r['name'],
            category=cat,
            status='reference' if reference else 'provisional' if cat!='WATCH' else 'watch',
            reason=reason,
            previous_category=p.get('category','NEW'),
            rcept_no=r['rcept_no'],
            filing_url=r['source_url'],
            reference_url=p.get('reference_url',''),
            reference_role=p.get('reference_role',''),
            reference_evidence=p.get('reference_evidence',''),
            v3_found=bool(f),
            signals=json.dumps(
                f.get('signals',{}),
                ensure_ascii=False
            ),
            feature_version=meta['feature_version']
        ))

    with (
        OUT/'theme_memberships_v3.csv'
    ).open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        w=csv.DictWriter(
            f,fieldnames=list(output[0])
        )

        w.writeheader()
        w.writerows(output)

    counts=defaultdict(Counter)

    for r in output:

        counts[r['theme_id']][r['category']]+=1

    gold={
        p for p,r in old.items()
        if r['status']=='reference'
    }

    summary=dict(
        meta=meta,
        memberships=len(output),
        unique_stocks=len({
            r['key'] for r in output
        }),
        categories=dict(Counter(
            r['category'] for r in output
        )),
        statuses=dict(Counter(
            r['status'] for r in output
        )),
        theme_counts={
            t:dict(counts[t]) for t in RULES
        },
        new_pairs=len(set(found)-set(old)),
        old_pairs_not_found=len(set(old)-set(found)),
        seed_found=len(gold&set(found)),
        seed_total=len(gold),
        reference_preserved=sum(
            r['status']=='reference' for r in output
        ),
        transitions=dict(Counter(
            r['previous_category']+' -> '+r['category']
            for r in output
        )),
        features_complete=len(records),
        current_run_stats=dict(stats)
    )

    atomic(OUT/'summary.json',summary)

    print(
        json.dumps(summary,ensure_ascii=False),
        flush=True
    )

    print(
        'Theme V3 provisional classification: PASS',
        flush=True
    )


def selftest():

    rules={
        'HBM':(
            'HBM',
            re.compile(r'\bHBM\b',re.I)
        ),
        'SEMICON_MATERIALS':(
            'materials',
            re.compile('블랭크마스크')
        )
    }

    def classify(t):
        return score(
            features(t,t,rules).get('HBM')
        )[0]

    assert classify(
        '당사는 HBM 제품을 생산하고 있습니다.'
    )=='CORE'

    assert classify(
        '당사는 HBM 검사장비를 공급하고 있습니다.'
    )=='SUPPLY'

    assert classify(
        '당사는 HBM 장비를 개발 중입니다.'
    )=='R&D'

    assert classify(
        '당사의 고객사는 HBM 제품을 공급하고 있습니다.'
    )=='WATCH'

    assert classify(
        '당사는 HBM 제품을 생산하지 않습니다.'
    )=='WATCH'

    assert classify(
        '당사는 HBM 생산을 검토하고 있습니다.'
    )=='WATCH'

    assert classify(
        '당사는 HBM4 제품을 양산하고 있습니다.'
    )=='CORE'

    assert 'SEMICON_MATERIALS' not in features(
        '일반 세정액 제조',
        '일반 세정액 제조',
        rules
    )

    assert 'SEMICON_MATERIALS' in features(
        '당사는 반도체 식각액을 생산하고 있습니다.',
        '당사는 반도체 식각액을 생산하고 있습니다.',
        rules
    )

    assert score(None)[0]=='WATCH'

    assert score(features(
        '당사는 HBM 제품을 생산하고 있습니다.',
        '',
        rules
    )['HBM'])[0]=='WATCH'

    print(
        'Theme V3 selftest: PASS (11 tests)'
    )


if __name__=='__main__':

    p=argparse.ArgumentParser()

    p.add_argument(
        'command',
        choices=['selftest','collect','merge']
    )

    p.add_argument(
        '--shard',
        type=int,
        choices=range(8),
        default=0
    )

    p.add_argument(
        '--mode',
        choices=['collect','rescore'],
        default='collect'
    )

    a=p.parse_args()

    if a.command=='selftest':
        selftest()

    elif a.command=='collect':
        collect(a.shard,a.mode)

    else:
        merge()
