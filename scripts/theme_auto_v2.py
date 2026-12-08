import csv, hashlib, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path('base_results')
AUDIT = Path('audit_results')
SOURCE = Path('theme_source_output')
OUT = Path('theme_v2_output')

NARROW = set(
    'SEMICON_FRONTEND SEMICON_BACKEND '
    'SEMICON_MATERIALS PCB_SUBSTRATE '
    'TEST_SOCKET GLASS_SUBSTRATE CXL '
    'FOUNDRY OPTICAL_COMM DC_COOLING '
    'POWER_SEMICON CABLE CATHODE ANODE '
    'ELECTROLYTE ROBOT_REDUCER PQC'
    .split()
)

OWN = re.compile(
    r'당사|자사|우리\s*회사|'
    r'종속회사|연결회사'
)

OP = re.compile(
    r'생산|제조|판매|공급|납품|'
    r'상용화|출시|운영|제공|수주|영위'
)

DEV = re.compile(
    r'개발|연구|임상|실증|시제품'
)

BLOCK = re.compile(
    r'고객사|경쟁사|타사|'
    r'시장\s*(규모|전망|성장)|'
    r'산업\s*동향|하지\s*않|'
    r'미영위|해당\s*사항\s*없'
)

FUTURE = re.compile(
    r'예정|계획|검토|목표|추진|'
    r'개발\s*중|연구\s*중'
)

SUPPLY = re.compile(
    r'부품|소재|장비|기판|'
    r'액추에이터|감속기|모듈|'
    r'ODM|OEM|PCS|배터리|'
    r'전력\s*인프라',
    re.I
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def seed_role(r):

    t, role = r['theme_id'], r['role']

    if t == 'ADC':
        return 'R&D'

    if t in NARROW:
        return 'CORE'

    if (
        role in (
            'equipment',
            'material',
            'component'
        )

        or (
            t == 'K_BEAUTY'
            and role == 'service'
        )

        or (
            t == 'ESS'
            and role == 'product'
        )

        or (
            t == 'AI_DATACENTER'
            and '전력 인프라' in r['evidence']
        )
    ):

        return 'SUPPLY'

    return 'CORE'


def proposal(t, e):

    if not e:
        return 'WATCH', 'not_audited'

    x, term = e['excerpt'], e['term']

    pos = (
        x.casefold().find(term.casefold())
        if term else -1
    )

    if pos < 0:
        return (
            'WATCH',
            'keyword_outside_excerpt'
        )

    if BLOCK.search(x):
        return (
            'WATCH',
            'ambiguous_context'
        )

    before = x[max(0,pos-55):pos]

    after = x[
        pos+len(term):
        pos+len(term)+45
    ]

    if not OWN.search(before):
        return (
            'WATCH',
            'actor_uncertain'
        )

    if (
        e['signal'] == 'development_signal'
        and DEV.search(after)
    ):

        if (
            not OP.search(after)
            or FUTURE.search(after)
        ):

            return (
                'R&D',
                'development_proposal'
            )

    if (
        e['signal'] == 'own_operation_signal'
        and e['section'] == 'core'
        and OP.search(after)
        and not FUTURE.search(x)
        and not DEV.search(after)
    ):

        role = (
            'SUPPLY'

            if (
                t not in NARROW
                and SUPPLY.search(term+after)
            )

            else 'CORE'
        )

        return (
            role,
            'operation_proposal'
        )

    return (
        'WATCH',
        'insufficient_role_evidence'
    )


def run():

    from theme_mapping import load_theme_mapping
    from theme_auto import RULES

    raw = (
        BASE/'stock_results.json'
    ).read_bytes()

    source_raw = (
        SOURCE/'report_manifest.csv'
    ).read_bytes()

    stocks = json.loads(raw)

    cp = json.loads(
        (AUDIT/'checkpoint.json').read_text(
            encoding='utf-8'
        )
    )

    plan = json.loads(
        (AUDIT/'audit_plan.json').read_text(
            encoding='utf-8'
        )
    )

    meta = cp['meta']

    if (
        meta['results_sha256'] != sha(raw)

        or meta['manifest_sha256']
        != sha(source_raw)

        or meta['engine_sha']
        != '41ec555ee4d67a316267d1f035933cfccf3c032f'
    ):

        raise ValueError(
            'Artifact version mismatch'
        )

    by_key = {
        r['key']:r for r in stocks
    }

    source = list(csv.DictReader(
        source_raw.decode(
            'utf-8-sig'
        ).splitlines()
    ))

    source_by = {
        r['key']:r for r in source
    }

    if (
        len(stocks)!=2772
        or len(by_key)!=2772
        or len(source)!=2772
        or len(source_by)!=2772
        or set(source_by)!=set(by_key)
    ):

        raise ValueError(
            'Universe mismatch'
        )

    pairs = {}

    for k,r in by_key.items():

        s=source_by[k]

        if (
            r['manifest_sha256']
            !=meta['manifest_sha256']

            or any(
                r[f]!=s[f]

                for f in (
                    'code','market','name',
                    'rcept_no','source_url'
                )
            )

            or r['status']!=(
                'analyzed'
                if s['status']=='ready'
                else s['status']
            )
        ):

            raise ValueError(
                'Stock record mismatch: '+k
            )

        for c in r['candidates']:

            p=(c['theme_id'],k)

            if (
                p in pairs
                or p[0] not in RULES
            ):

                raise ValueError(
                    'Duplicate/unknown candidate'
                )

            pairs[p]=c

    evidence={}

    for k,r in cp['results'].items():

        if (
            k not in by_key

            or r['rcept_no']
            !=by_key[k]['rcept_no']

            or r['source_url']
            !=by_key[k]['source_url']
        ):

            raise ValueError(
                'Audit identity mismatch'
            )

        for e in r['evidence']:

            p=(e['theme_id'],k)

            if (
                p in evidence
                or p[0] not in RULES
            ):

                raise ValueError(
                    'Duplicate/unknown audit pair'
                )

            evidence[p]=e

    planned={
        (e['theme_id'],k)

        for k,es in plan.items()
        for e in es
    }

    seed_map=load_theme_mapping(
        Path('data/v2/themes.csv')
    )

    seed={
        (tid,r['key']):r

        for tid,g in seed_map['themes'].items()
        for r in g['members']
    }

    if (
        len(pairs)!=3869
        or len(seed)!=84
        or len(evidence)!=244
        or len(cp['results'])!=213
        or set(evidence)!=planned

        or {
            p for p,e in evidence.items()
            if e['sample_group']=='seed'
        }!=set(seed)
    ):

        raise ValueError(
            'Audit or reference counts mismatch'
        )

    for p,e in evidence.items():

        c=pairs.get(p,{})

        if (
            e['old_tier']
            !=c.get('tier','not_found')

            or e['old_hits']
            !=c.get('hits',0)

            or e['old_direct_blocks']
            !=c.get('direct_blocks',0)
        ):

            raise ValueError(
                'Audit baseline mismatch'
            )

    output=[]

    for t,k in sorted(
        set(pairs)|set(seed)
    ):

        p=(t,k)
        r=by_key[k]
        c=pairs.get(p,{})
        e=evidence.get(p,{})
        ref=seed.get(p)

        if ref:

            category=seed_role(ref)
            status='reference'

            reason=(
                'existing_source_based_mapping'
            )

        else:

            category,reason=proposal(t,e)

            status=(
                'provisional'
                if category!='WATCH'
                else 'watch'
            )

        output.append(dict(

            theme_id=t,
            theme_name=RULES[t][0],

            key=k,
            code=r['code'],
            market=r['market'],
            name=r['name'],

            category=category,
            status=status,
            reason=reason,

            old_tier=c.get(
                'tier','not_found'
            ),

            old_hits=c.get('hits',0),

            old_direct_blocks=c.get(
                'direct_blocks',0
            ),

            audited=bool(e),

            audit_signal=e.get(
                'signal',''
            ),

            audit_term=e.get(
                'term',''
            ),

            rcept_no=r['rcept_no'],
            filing_url=r['source_url'],

            reference_url=(
                ref['source_url']
                if ref else ''
            ),

            reference_role=(
                ref['role']
                if ref else ''
            ),

            reference_evidence=(
                ref['evidence']
                if ref else ''
            )
        ))

    assert len(output)==3873

    OUT.mkdir(exist_ok=True)

    with (
        OUT/'theme_memberships_v2.csv'
    ).open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        w=csv.DictWriter(
            f,
            fieldnames=list(output[0])
        )

        w.writeheader()
        w.writerows(output)

    counts=defaultdict(Counter)

    for r in output:

        counts[r['theme_id']][
            r['category']
        ]+=1

    summary=dict(

        market_date=meta['market_date'],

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

        audited=sum(
            r['audited'] for r in output
        ),

        references=len(seed),

        seed_original_found=len(
            set(seed)&set(pairs)
        ),

        seed_misses_preserved=len(
            set(seed)-set(pairs)
        ),

        theme_counts={
            k:dict(v)
            for k,v in sorted(counts.items())
        },

        new_api_calls=0
    )

    (OUT/'summary.json').write_text(

        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2
        ),

        encoding='utf-8'
    )

    print(
        json.dumps(
            summary,
            ensure_ascii=False
        ),
        flush=True
    )

    print(
        'Theme V2 provisional classification: PASS'
    )


def selftest():

    e=dict(
        excerpt='당사는 HBM을 생산합니다.',
        term='HBM',
        signal='own_operation_signal',
        section='core'
    )

    assert proposal(
        'HBM',e
    )[0]=='CORE'

    assert proposal(
        'HBM',{
            **e,
            'excerpt':
            '당사는 HBM 검사장비를 공급합니다.'
        }
    )[0]=='SUPPLY'

    assert proposal(
        'HBM',{
            **e,
            'excerpt':
            '당사는 HBM 장비를 개발 중입니다.',
            'signal':'development_signal'
        }
    )[0]=='R&D'

    assert proposal(
        'HBM',{
            **e,
            'excerpt':'고객사의 HBM 시장 전망'
        }
    )[0]=='WATCH'

    assert proposal(
        'HBM',{
            **e,
            'excerpt':'당사는 장비를 공급합니다.'
        }
    )[0]=='WATCH'

    assert proposal(
        'HBM',None
    )[0]=='WATCH'

    assert seed_role(dict(
        theme_id='PQC',
        role='component',
        evidence='보안칩'
    ))=='CORE'

    assert seed_role(dict(
        theme_id='HBM',
        role='equipment',
        evidence='본더'
    ))=='SUPPLY'

    assert seed_role(dict(
        theme_id='ADC',
        role='product',
        evidence='후보물질'
    ))=='R&D'

    print(
        'Theme V2 selftest: PASS (9 tests)'
    )


if __name__=='__main__':

    if (
        len(sys.argv)>1
        and sys.argv[1]=='selftest'
    ):

        selftest()

    else:

        run()
