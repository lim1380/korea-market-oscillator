import argparse, csv, hashlib, html, io, json
import os, re, zipfile
from collections import Counter
from pathlib import Path

# Theme ID | Name | Product / service expressions
RULE_TEXT = r'''
HBM|HBM|\bHBM[234]?E?\b|고대역폭\s*메모리|TC\s*본더|Cube\s*Prober
POWER_GRID|전력기기|초고압\s*변압기|전력용\s*변압기|배전반|가스절연\s*개폐장치
NUCLEAR|원전|원자력\s*발전소|원전\s*(설계|정비|주기기|건설)|원자로|증기발생기
SEMICON_FRONTEND|반도체 전공정 장비|반도체.{0,20}(증착|식각|세정)\s*장비|\b(ALD|PECVD|LPCVD)\b|고압\s*수소\s*어닐링
ROBOTICS|로봇|협동\s*로봇|산업용\s*로봇|자율\s*이동\s*로봇|로봇용\s*액추에이터
NETWORK_SECURITY|네트워크 보안|네트워크\s*보안|침입\s*방지\s*시스템|방화벽|네트워크\s*접근\s*제어|보안\s*스위치
PQC|양자내성암호(PQC)|양자\s*내성\s*암호|\bPQC\b|\bML-KEM\b|\bML-DSA\b
DEFENSE|방산|방위\s*산업|방산\s*(제품|사업|부문)|군용\s*항공기|함정\s*건조|방산\s*전자
SHIPBUILDING|조선·기자재|선박\s*(건조|엔진|기자재)|선박용\s*엔진|LNG\s*운반선|조선\s*사업
SEMICON_BACKEND|반도체 후공정|반도체.{0,20}(패키징|패키지|테스트|조립)|TC\s*본더|웨이퍼\s*테스트|\bOSAT\b
SEMICON_MATERIALS|반도체 소재·부품|포토\s*레지스트|블랭크\s*마스크|반도체.{0,20}(식각액|세정액|전구체)|\bSiC\s*(링|부품)
PCB_SUBSTRATE|PCB·반도체 기판|고다층\s*PCB|\bFC[- ]?BGA\b|\bFC[- ]?CSP\b|반도체\s*(패키지\s*)?기판
AI_DATACENTER|AI 데이터센터|AI\s*데이터\s*센터|데이터\s*센터.{0,25}(냉각|전력|구축)|AI\s*가속기.{0,15}(PCB|기판)|AI\s*서버.{0,15}(PCB|기판)
ESS|ESS|에너지\s*저장\s*(장치|시스템)|\bESS\b|\bBESS\b
ADC|ADC 항암제|항체\s*[-·]?\s*약물\s*접합체|ADC\s*(항암|신약|플랫폼|후보|파이프라인)|\bConjuAll\b|\bNexMab\b
K_BEAUTY|K뷰티|화장품.{0,20}(제조|브랜드|ODM|OEM)|기초\s*화장품|색조\s*화장품|화장품\s*사업
TEST_SOCKET|테스트소켓|테스트\s*소켓|반도체\s*검사\s*소켓|프로브\s*카드
GLASS_SUBSTRATE|유리기판|유리\s*기판|글라스\s*기판|\bglass\s*substrate\b
CXL|CXL|\bCXL\b|Compute\s*Express\s*Link
FOUNDRY|파운드리|반도체\s*위탁\s*생산|파운드리\s*(사업|서비스)|\bfoundry\b
OPTICAL_COMM|광통신|광\s*트랜시버|광\s*모듈|광\s*통신\s*부품|광\s*케이블
DC_COOLING|데이터센터 냉각|데이터\s*센터.{0,25}(냉각|칠러)|액침\s*냉각|액체\s*냉각|냉각\s*분배\s*장치
POWER_SEMICON|전력반도체|전력\s*반도체|SiC\s*(MOSFET|전력\s*소자)|GaN\s*(전력|소자)|\bIGBT\b
CABLE|전선|초고압\s*케이블|전력\s*케이블|해저\s*케이블|전력용\s*전선
SMR|SMR|소형\s*모듈\s*원자로|\bSMR\b
SOLAR|태양광|태양광\s*(모듈|셀|발전|인버터)|태양전지|태양광용\s*폴리실리콘
WIND|풍력|풍력\s*(발전|터빈|타워|블레이드)|해상\s*풍력
CATHODE|양극재|양극\s*활물질|양극재|NCM\s*양극|LFP\s*양극
ANODE|음극재|음극\s*활물질|음극재|실리콘\s*음극
ELECTROLYTE|전해액·전해질|배터리\s*전해액|전해액|리튬\s*전해질|\bLiPF6\b
BIOSIMILAR|바이오시밀러|바이오\s*시밀러|바이오\s*동등\s*의약품|\bbiosimilar\b
OBESITY|비만치료제|비만\s*치료제|비만.{0,15}GLP[- ]?1|GLP[- ]?1.{0,15}비만
GENETIC_DIAG|유전자진단|유전자\s*진단|유전체\s*분석\s*서비스|유전자\s*검사|암\s*유전자\s*검사
MEDICAL_AESTHETIC|의료미용|보툴리눔\s*톡신|스킨\s*부스터|미용\s*의료\s*기기|히알루론산\s*필러
HUMANOID|휴머노이드|휴머노이드\s*로봇|이족\s*보행\s*로봇|\bhumanoid\b
ROBOT_REDUCER|로봇 감속기|로봇용\s*감속기|정밀\s*감속기|하모닉\s*감속기
SPACE_COMM|우주통신|위성\s*통신|위성용\s*안테나|저궤도\s*위성\s*통신
CASINO|카지노|카지노\s*(운영|사업|영업)|카지노\s*매출
FOOD_EXPORT|음식료 수출|(?:식품|라면|음료|김치|소스).{0,25}수출|수출.{0,25}(?:식품|라면|음료|김치|소스)
STO|토큰증권(STO)|토큰\s*증권|증권형\s*토큰|\bSTO\b
'''

RULES = {}

for row in RULE_TEXT.strip().splitlines():
    tid, name, expr = row.split('|', 2)
    RULES[tid] = (
        name,
        re.compile(expr, re.I)
    )

TITLE = re.compile(
    r'<(TITLE|SUBTITLE)\b[^>]*>'
    r'(.{0,2000}?)</\1\s*>',
    re.I | re.S
)

HEAD = re.compile(
    r'<(TITLE|SUBTITLE|P|H[1-3])\b[^>]*>'
    r'(.{0,400}?)</\1\s*>',
    re.I | re.S
)

TAG = re.compile(r'<[^<>]*>')

CORE = re.compile(
    r'^(?:\d+[.)]\s*)?'
    r'(?:사업의\s*개요|'
    r'주요\s*제품\s*(?:및|과|·)?\s*서비스|'
    r'주요\s*제품|'
    r'매출\s*및\s*수주\s*상황)$'
)

SUB = re.compile(r'^\d+[.)]\s*\S')

DIRECT = re.compile(
    r'당사|회사|주요\s*제품|매출|생산|'
    r'제조|판매|공급|개발|서비스|수주|'
    r'사업|상용화|운영'
)

NEG = re.compile(
    r'시장\s*전망|시장\s*규모|산업\s*동향|'
    r'경쟁사|고객사|타사|진출\s*검토|'
    r'사업\s*미영위|해당\s*사항\s*없'
)


def clean(s):
    return re.sub(
        r'\s+',
        ' ',
        html.unescape(TAG.sub(' ', s))
    ).strip()


def extract(text):
    choices = []

    for m in TITLE.finditer(text):
        title = re.sub(
            r'\s+', '', clean(m.group(2))
        )

        if not re.fullmatch(
            r'(?:(?:II|Ⅱ|2)[.．:：]?)?'
            r'사업의내용[.．:：]?',
            title,
            re.I
        ):
            continue

        tail = text[m.end():]
        ends = []

        closing = re.search(
            r'</SECTION-1\s*>',
            tail,
            re.I
        )

        if closing:
            ends.append(closing.start())

        for h in TITLE.finditer(tail):
            label = clean(h.group(2))

            if re.match(
                r'^(?:III|Ⅲ|IV|Ⅳ|V|Ⅴ|'
                r'VI|Ⅵ|VII|Ⅶ|VIII|Ⅷ|'
                r'IX|Ⅸ|X|Ⅹ)[.．:：]\s*',
                label,
                re.I
            ):
                ends.append(h.start())
                break

        if not ends:
            continue

        body = tail[:min(ends)]
        full = clean(body)

        if len(full) < 200:
            continue

        parts = []
        active = None

        for h in HEAD.finditer(body):
            label = clean(h.group(2))

            if (
                not CORE.fullmatch(label)
                and not SUB.match(label)
            ):
                continue

            if len(label) > 65:
                continue

            if active is not None:
                parts.append(
                    clean(body[active:h.start()])
                )

            active = (
                h.end()
                if CORE.fullmatch(label)
                else None
            )

        if active is not None:
            parts.append(clean(body[active:]))

        core = '\n'.join(
            p for p in parts if p
        )

        choices.append((full, core))

    return max(
        choices,
        key=lambda x: len(x[0]),
        default=('', '')
    )


def read_business(raw):
    best = ('', '')
    total = 0

    with zipfile.ZipFile(io.BytesIO(raw)) as z:

        for item in z.infolist():

            if (
                item.is_dir()
                or not item.filename.lower()
                .endswith(('.xml','.html','.htm'))
            ):
                continue

            total += item.file_size

            if total > 96 * 1024 * 1024:
                raise ValueError(
                    'archive size limit'
                )

            blob = z.read(item)

            encodings = (
                ('utf-16','utf-8-sig','cp949')
                if blob.startswith(
                    (b'\xff\xfe',b'\xfe\xff')
                )
                else ('utf-8-sig','cp949')
            )

            for enc in encodings:
                try:
                    text = blob.decode(enc)
                    break
                except UnicodeError:
                    continue
            else:
                continue

            found = extract(text)

            if len(found[0]) > len(best[0]):
                best = found

    return best


def classify(full, core):
    out = []

    for tid, (name, pattern) in RULES.items():
        matches = list(pattern.finditer(full))

        if not matches:
            continue

        direct = set()

        for m in pattern.finditer(core):
            context = core[
                max(0,m.start()-65):m.end()+65
            ]

            if (
                DIRECT.search(context)
                and not NEG.search(context)
            ):
                direct.add(m.start() // 100)

        out.append({
            'theme_id':tid,
            'theme_name':name,
            'tier':(
                'strong_candidate'
                if len(direct)>=2
                else 'review'
            ),
            'hits':len(matches),
            'direct_blocks':len(direct)
        })

    return out


def manifest():
    from theme_source import read_universe, VIEWER

    p = Path('theme_source_output')

    raw = (
        p/'report_manifest.csv'
    ).read_bytes()

    rows = list(csv.DictReader(
        io.StringIO(raw.decode('utf-8-sig'))
    ))

    summary = json.loads(
        (p/'summary.json').read_text(
            encoding='utf-8'
        )
    )

    day, universe = read_universe()

    expected = {
        r['key']:r for r in universe
    }

    allowed = {
        'ready',
        'excluded',
        'no_corp_code',
        'ambiguous_corp',
        'no_periodic_report',
        'metadata_missing'
    }

    if (
        day != summary['market_date']
        or len(rows)!=len(expected)
        or len({r['key'] for r in rows})!=len(rows)
        or {r['key'] for r in rows}!=set(expected)
        or dict(Counter(
            r['status'] for r in rows
        ))!=summary['statuses']
    ):
        raise ValueError(
            'Manifest mismatch; refresh source '
            'discovery if market date changed'
        )

    for r in rows:

        if (
            r['status'] not in allowed
            or any(
                r[f]!=expected[r['key']][f]
                for f in ('code','market','name')
            )
        ):
            raise ValueError(
                'Invalid manifest row: '+r['key']
            )

        if r['status']=='ready' and (
            not re.fullmatch(
                r'\d{14}',r['rcept_no']
            )
            or r['source_url']!=VIEWER+r['rcept_no']
            or not re.fullmatch(
                r'\d{8}',r['report_date']
            )
            or r['report_date']>day
        ):
            raise ValueError(
                'Invalid receipt: '+r['key']
            )

    if not any(
        r['status']=='ready' for r in rows
    ):
        raise ValueError('No ready reports')

    return (
        day,
        sorted(rows,key=lambda r:r['key']),
        hashlib.sha256(raw).hexdigest()
    )


def analyze(client,r):
    record = {
        k:r[k] for k in (
            'key','code','market','name',
            'rcept_no','source_url'
        )
    }

    record.update(
        status=r['status'],
        candidates=[],
        core_chars=0,
        body_chars=0
    )

    if r['status']!='ready':
        return record

    try:
        raw=client.archive(
            'document.xml',
            rcept_no=r['rcept_no']
        )

        full,core=read_business(raw)

        if not full:
            record['status']='parse_failed'
        else:
            record.update(
                status='analyzed',
                body_chars=len(full),
                core_chars=len(core),
                candidates=classify(full,core)
            )
    except Exception as e:
        from theme_source import DartError

        record.update(
            status='document_error',
            error_type=type(e).__name__
        )

        if isinstance(e, DartError):
            message = str(e)

            if re.fullmatch(
                r'DART [A-Za-z0-9_ :.-]+',
                message
            ):
                record['error_code'] = message

        print(
            'Document analysis error:',
            r['key'],
            record.get('error_code'),
            record['error_type'],
            flush=True
        )
    return record


def write_json(path,obj):
    path.write_text(
        json.dumps(
            obj,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )


def run(mode,shard=0):
    from theme_source import DartClient, PILOT_KEYS

    day,rows,digest=manifest()

    client=DartClient(
        os.environ.get('DART_API_KEY','')
    )
    if mode=='pilot':

        selected = [
            r for r in rows
            if r['key'] in PILOT_KEYS
        ]

        if len(selected) != 5:
            raise RuntimeError(
                'Pilot manifest incomplete'
            )

        # Check basic OpenDART connectivity
        # before downloading large documents.

        check = selected[0]

        print(
            'DART connectivity preflight:',
            check['key'],
            flush=True
        )

        response = client.json(
            'list.json',
            corp_code=check['corp_code'],
            bgn_de=check['report_date'],
            end_de=check['report_date'],
            page_count=10
        )

        print(
            'DART connectivity:',
            response.get('status'),
            flush=True
        )

        results = []
        consecutive_transport_errors = 0

        for r in selected:

            print(
                'Pilot starting:',
                r['key'],
                r['name'],
                r['rcept_no'],
                flush=True
            )

            result = analyze(client, r)
            results.append(result)

            print(
                'Pilot result:',
                json.dumps(
                    result,
                    ensure_ascii=False
                ),
                flush=True
            )

            error = result.get(
                'error_code', ''
            )

            if error.startswith(
                'DART transport exhausted:'
            ):
                consecutive_transport_errors += 1
            else:
                consecutive_transport_errors = 0

            if consecutive_transport_errors >= 2:
                raise RuntimeError(
                    'Pilot stopped: repeated DART '
                    'transport failures. '
                    'Inspect retry diagnostics.'
                )

        if (
            len(results) != 5
            or any(
                r['status'] != 'analyzed'
                or r['core_chars'] < 100

                for r in results
            )
        ):
            raise RuntimeError(
                'Pilot business body/core '
                'extraction not verified'
            )

        print(
            'Theme classification pilot: PASS',
            flush=True
        )

        return

    out=Path('theme_shard')
    out.mkdir(exist_ok=True)

    with (out/f'shard-{shard}.jsonl').open(
        'w',encoding='utf-8'
    ) as f:

        selected=rows[shard::8]
        counts=Counter()

        for i,r in enumerate(selected,1):

            result=analyze(client,r)
            result['manifest_sha256']=digest

            f.write(
                json.dumps(
                    result,
                    ensure_ascii=False
                )+'\n'
            )

            f.flush()
            counts[result['status']]+=1

            if i%25==0 or i==len(selected):
                print(
                    'Shard',shard,
                    i,'/',len(selected),
                    dict(counts),
                    'requests=',client.calls,
                    flush=True
                )


def merge():
    from theme_mapping import load_theme_mapping

    day,rows,digest=manifest()

    expected={
        r['key']:r for r in rows
    }

    records={}

    for p in sorted(
        Path('theme_shards').rglob('shard-*.jsonl')
    ):

        for line in p.read_text(
            encoding='utf-8'
        ).splitlines():

            r=json.loads(line)
            k=r['key']

            if (
                k in records
                or k not in expected
                or r['manifest_sha256']!=digest
                or any(
                    r[f]!=expected[k][f]
                    for f in (
                        'code','market','name',
                        'rcept_no','source_url'
                    )
                )
            ):
                raise ValueError(
                    'Shard record mismatch: '+k
                )

            records[k]=r

    counts=Counter(
        r['status'] for r in records.values()
    )

    candidates=[]

    for k,r in sorted(records.items()):

        for c in r['candidates']:

            candidates.append({
                **{
                    f:r[f] for f in (
                        'key','code','market','name',
                        'rcept_no','source_url'
                    )
                },
                **c
            })

    seed=load_theme_mapping(
        Path('data/v2/themes.csv')
    )

    gold={
        (tid,k)

        for k,tids in seed['by_stock'].items()
        for tid in tids
    }

    predicted={
        (r['theme_id'],r['key'])
        for r in candidates
    }

    strong={
        (r['theme_id'],r['key'])

        for r in candidates

        if r['tier']=='strong_candidate'
    }

    ready=sum(
        r['status']=='ready' for r in rows
    )

    out=Path('theme_auto_output')
    out.mkdir(exist_ok=True)

    fields=[
        'theme_id','theme_name',
        'key','code','market','name',
        'tier','hits','direct_blocks',
        'rcept_no','source_url'
    ]

    with (out/'theme_candidates.csv').open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        w=csv.DictWriter(
            f,fieldnames=fields
        )

        w.writeheader()
        w.writerows(candidates)

    write_json(
        out/'stock_results.json',
        list(records.values())
    )

    write_json(
        out/'seed_missed.json',
        sorted(gold-predicted)
    )

    write_json(
        out/'theme_counts.json',
        {
            tid:dict(Counter(
                r['tier']
                for r in candidates
                if r['theme_id']==tid
            ))

            for tid in RULES
        }
    )

    summary={
        'market_date':day,
        'universe':len(rows),
        'processed':len(records),
        'ready':ready,
        'statuses':dict(counts),

        'body_coverage_pct':round(
            100*counts['analyzed']/ready,2
        ),

        'core_extracted':sum(
            r['core_chars']>=100
            for r in records.values()
        ),

        'no_candidate_stocks':sum(
            r['status']=='analyzed'
            and not r['candidates']
            for r in records.values()
        ),

        'defined_themes':len(RULES),

        'candidate_themes':len({
            r['theme_id'] for r in candidates
        }),

        'memberships':len(candidates),

        'unique_candidate_stocks':len({
            r['key'] for r in candidates
        }),

        'strong_memberships':len(strong),
        'seed_pairs':len(gold),
        'seed_found':len(gold&predicted),
        'seed_strong':len(gold&strong),

        'missing_keys':sorted(
            set(expected)-set(records)
        )
    }

    write_json(
        out/'summary.json',summary
    )

    print(
        json.dumps(
            summary,
            ensure_ascii=False
        ),
        flush=True
    )

    if (
        len(records)!=len(rows)
        or counts['analyzed']/ready<0.95
    ):
        raise RuntimeError(
            'Incomplete document processing; '
            'inspect output'
        )

    print(
        'Theme auto classification: PASS '
        '(candidate generation only)',
        flush=True
    )


def selftest():
    import unittest

    class Tests(unittest.TestCase):

        def test_rules(self):
            self.assertEqual(len(RULES),40)

        def test_extract(self):
            body='당사 HBM 제품을 생산합니다. '*40

            text=(
                '<SECTION-1>'
                '<TITLE>II. <SPAN>사업의 내용'
                '</SPAN></TITLE>'
                '<TITLE>1. 사업의 개요</TITLE>'
                '<P>'+body+'</P>'
                '<TITLE>2. 연구개발</TITLE>'
                '<P>원자로</P>'
                '</SECTION-1>'
                '<TITLE>III. 재무에 관한 사항</TITLE>'
                '<P>CASINO</P>'
            )

            full,core=extract(text)

            self.assertIn('HBM',core)
            self.assertNotIn('원자로',core)
            self.assertNotIn('CASINO',full)

            self.assertEqual(
                next(
                    r for r in classify(full,core)
                    if r['theme_id']=='HBM'
                )['tier'],
                'strong_candidate'
            )

        def test_unbounded(self):
            self.assertEqual(
                extract(
                    '<TITLE>II. 사업의 내용</TITLE>'
                    +'HBM '*200
                ),
                ('','')
            )

        def test_review(self):
            r=classify(
                '고객사 HBM 시장 전망',
                '고객사 HBM 시장 전망'
            )[0]

            self.assertEqual(
                r['tier'],'review'
            )

        def test_adc(self):
            self.assertNotIn(
                'ADC',
                {
                    r['theme_id']

                    for r in classify(
                        'ADC 변환기','ADC 변환기'
                    )
                }
            )

        def test_zip(self):
            b=io.BytesIO()

            with zipfile.ZipFile(b,'w') as z:
                z.writestr(
                    'report.xml',
                    (
                        '<SECTION-1>'
                        '<TITLE>II. 사업의 내용</TITLE>'
                        '<TITLE>1. 사업의 개요</TITLE>'
                        '<P>'
                        +('당사 ESS 제조 A & B '*40)
                        +'</P></SECTION-1>'
                    ).encode('cp949')
                )

            self.assertIn(
                'ESS',
                read_business(b.getvalue())[1]
            )

    result=unittest.TextTestRunner(
        verbosity=2
    ).run(
        unittest.defaultTestLoader
        .loadTestsFromTestCase(Tests)
    )

    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__=='__main__':
    p=argparse.ArgumentParser()

    p.add_argument(
        'mode',
        choices=[
            'selftest','pilot','shard','merge'
        ]
    )

    p.add_argument(
        '--shard',
        type=int,
        choices=range(8),
        default=0
    )

    a=p.parse_args()

    if a.mode=='selftest':
        selftest()

    elif a.mode=='merge':
        merge()

    else:
        run(a.mode,a.shard)
