import csv
import hashlib
import json
import os
import re
import time

from collections import Counter, defaultdict
from pathlib import Path

from theme_auto import (
    RULES,
    manifest,
    read_business
)

from theme_mapping import load_theme_mapping
from theme_source import DartClient


OUT = Path('theme_audit_output')
STATE = OUT / 'checkpoint.json'

ENGINE = '41ec555ee4d67a316267d1f035933cfccf3c032f'

OWN = re.compile(
    r'당사|우리\s*회사|동사|'
    r'연결회사|종속회사|자사'
)

OPERATION = re.compile(
    r'생산|제조|판매|공급|수주|'
    r'상용화|출시|운영|제공|납품|매출'
)

DEVELOPMENT = re.compile(
    r'개발|연구|임상|실증|시제품'
)

FUTURE = re.compile(
    r'예정|계획|검토|목표|추진|'
    r'개발\s*중|연구\s*중'
)

NEGATION = re.compile(
    r'미영위|미생산|미판매|'
    r'영위하지\s*않|'
    r'생산하지\s*않|'
    r'해당\s*사항\s*없'
)

INDIRECT = re.compile(
    r'고객사|경쟁사|타사|'
    r'시장\s*규모|시장\s*전망|'
    r'산업\s*동향|시장\s*성장'
)

# Additional terms to investigate known misses.
# These do not automatically establish membership.

EXTRA = {
    'PQC': (
        r'post[- ]?quantum\s*'
        r'(?:cryptography|cryptographic)|'
        r'양자\s*내성\s*(?:전자서명|보안)'
    ),

    'SEMICON_BACKEND': (
        r'레이저\s*(?:마킹|다이싱|절단)|'
        r'\bLaser\s*(?:Marking|Dicing)\b'
    ),

    'SEMICON_MATERIALS': (
        r'식각액|세정액|전구체|'
        r'\bSolid\s*SiC\b|'
        r'실리콘\s*카바이드|'
        r'SiC\s*(?:Ring|링|부품)'
    )
}

SEMICON_CONTEXT = re.compile(
    r'반도체|웨이퍼|패키징|패키지|'
    r'식각|증착|에칭|공정',
    re.I
)

SIGNALS = {
    'own_operation_signal': 5,
    'development_signal': 4,
    'indirect_mention': 2,
    'mention_only': 1,
    'negative_context': 1,
    'no_match': 0
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, data):
    tmp = path.with_suffix('.tmp')

    tmp.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )

    tmp.replace(path)


def context_window(text, start, end):
    left = max(0, start - 100)
    right = min(len(text), end + 100)

    before = text[left:start]
    after = text[end:right]

    cuts = list(re.finditer(
        r'[.!?。]\s+|\n+',
        before
    ))

    if cuts:
        left += cuts[-1].end()

    cut = re.search(
        r'[.!?。]\s+|\n+',
        after
    )

    if cut:
        right = end + cut.start() + 1

    return text[left:right].strip()


def signal(text, section):

    if NEGATION.search(text):
        return 'negative_context'

    if INDIRECT.search(text):
        return 'indirect_mention'

    own = bool(OWN.search(text))

    if own and DEVELOPMENT.search(text):
        if (
            FUTURE.search(text)
            or not OPERATION.search(text)
        ):
            return 'development_signal'

    if (
        section == 'core'
        and own
        and OPERATION.search(text)
        and not FUTURE.search(text)
    ):
        return 'own_operation_signal'

    if own and DEVELOPMENT.search(text):
        return 'development_signal'

    return 'mention_only'


def inspect_theme(tid, full, core):

    base_pattern = RULES[tid][1]

    extra_pattern = (
        re.compile(EXTRA[tid], re.I)
        if tid in EXTRA else None
    )

    counts = Counter()
    best = None
    seen = set()

    base_hits = len(
        list(base_pattern.finditer(full))
    )

    extra_hits = 0

    for section, text in (
        ('core', core),
        ('business', full)
    ):

        patterns = [
            ('original', base_pattern)
        ]

        if extra_pattern is not None:
            patterns.append(
                ('expanded', extra_pattern)
            )

        for origin, pattern in patterns:

            for m in pattern.finditer(text):

                ctx = context_window(
                    text, m.start(), m.end()
                )

                if (
                    origin == 'expanded'
                    and tid.startswith('SEMICON_')
                    and not SEMICON_CONTEXT.search(ctx)
                ):
                    continue

                if origin == 'expanded':
                    if section == 'business':
                        extra_hits += 1

                normalized = re.sub(
                    r'\s+', ' ', ctx
                ).strip()

                if normalized in seen:
                    continue

                seen.add(normalized)

                label = signal(
                    normalized,
                    section
                )

                counts[label] += 1

                # Store only a short evidence excerpt.
                excerpt = normalized[:100]

                item = {
                    'signal': label,
                    'section': section,
                    'rule': origin,
                    'term': m.group(0)[:50],
                    'excerpt': excerpt
                }

                if (
                    best is None
                    or SIGNALS[label]
                    > SIGNALS[best['signal']]
                ):
                    best = item

    if best is None:
        best = {
            'signal': 'no_match',
            'section': '',
            'rule': '',
            'term': '',
            'excerpt': ''
        }

    return {
        **best,
        'base_hits': base_hits,
        'extra_hits': extra_hits,
        'signal_counts': dict(counts)
    }


def sample_rank(tid, key):
    return digest(
        f'audit-v1|{tid}|{key}'.encode()
    )


def build_plan():

    day, rows, manifest_sha = manifest()

    expected = {
        r['key']: r for r in rows
    }

    raw = Path(
        'base_results/stock_results.json'
    ).read_bytes()

    records = json.loads(raw)

    by_key = {
        r['key']: r for r in records
    }

    if (
        len(records) != len(expected)
        or len(by_key) != len(records)
        or set(by_key) != set(expected)
    ):
        raise ValueError(
            'Incomplete classification artifact'
        )

    pairs = {}

    for r in records:

        source = expected[r['key']]

        if (
            r['manifest_sha256'] != manifest_sha
            or any(
                r[f] != source[f]
                for f in (
                    'code', 'market', 'name',
                    'rcept_no', 'source_url'
                )
            )
            or r['status'] != (
                'analyzed'
                if source['status'] == 'ready'
                else source['status']
            )
        ):
            raise ValueError(
                'Invalid source record: '
                + r['key']
            )

        for c in r['candidates']:

            pair = (
                c['theme_id'],
                r['key']
            )

            if (
                pair in pairs
                or c['theme_id'] not in RULES
            ):
                raise ValueError(
                    'Invalid candidate pair'
                )

            pairs[pair] = c

    seed = load_theme_mapping(
        Path('data/v2/themes.csv')
    )

    gold = {
        (tid, key)

        for key, tids in seed['by_stock'].items()

        for tid in tids
    }

    plan = {
        pair: 'seed'
        for pair in gold
    }

    for tid in sorted(RULES):

        for tier in (
            'strong_candidate',
            'review'
        ):

            pool = [
                pair

                for pair, c in pairs.items()

                if pair[0] == tid
                and c['tier'] == tier
                and pair not in gold
            ]

            pool.sort(
                key=lambda x:
                sample_rank(x[0], x[1])
            )

            for pair in pool[:2]:

                plan[pair] = tier

    tasks = defaultdict(list)

    for (tid, key), group in sorted(
        plan.items()
    ):

        if by_key[key]['status'] != 'analyzed':
            raise ValueError(
                'Audit source unavailable: '
                + key
            )

        c = pairs.get((tid,key), {})

        tasks[key].append({
            'theme_id': tid,
            'theme_name': RULES[tid][0],
            'sample_group': group,
            'old_tier': c.get(
                'tier', 'not_found'
            ),
            'old_hits': c.get('hits', 0),
            'old_direct_blocks': c.get(
                'direct_blocks', 0
            )
        })

    meta = {
        'engine_sha': ENGINE,
        'market_date': day,
        'manifest_sha256': manifest_sha,
        'results_sha256': digest(raw),
        'audit_sha256': digest(
            Path(__file__).read_bytes()
        )
    }

    return meta, expected, dict(tasks), pairs


def run():

    OUT.mkdir(exist_ok=True)

    meta, expected, tasks, pairs = build_plan()

    results = {}

    previous = Path(
        'previous_audit/checkpoint.json'
    )

    if previous.exists():

        checkpoint = json.loads(
            previous.read_text(
                encoding='utf-8'
            )
        )

        if checkpoint['meta'] != meta:
            raise ValueError(
                'Audit checkpoint mismatch'
            )

        results = checkpoint['results']

        for key, result in results.items():

            if (
                key not in tasks
                or result['rcept_no']
                != expected[key]['rcept_no']
                or sorted(
                    x['theme_id']
                    for x in result['evidence']
                )
                != sorted(
                    x['theme_id']
                    for x in tasks[key]
                )
            ):
                raise ValueError(
                    'Invalid checkpoint record'
                )

    def save():
        write_json(
            STATE,
            {
                'meta': meta,
                'results': results
            }
        )

    write_json(
        OUT/'audit_plan.json',
        tasks
    )

    print(
        'Audit selected stocks:',
        len(tasks),
        'pairs:',
        sum(map(len,tasks.values())),
        'reused:',
        len(results),
        flush=True
    )

    save()

    todo = [
        k for k in sorted(tasks)
        if k not in results
    ]

    failures = []
    consecutive = 0
    started = time.monotonic()

    if todo:
        client = DartClient(
            os.environ.get(
                'DART_API_KEY',''
            )
        )

    for i, key in enumerate(todo,1):

        if time.monotonic()-started > 100*60:
            print(
                'Soft time limit: checkpoint saved',
                flush=True
            )
            break

        row = expected[key]

        try:

            raw = client.archive(
                'document.xml',
                rcept_no=row['rcept_no']
            )

            full, core = read_business(raw)

            if not full:
                raise ValueError(
                    'Business body unavailable'
                )

            evidence = []

            for task in tasks[key]:

                result = inspect_theme(
                    task['theme_id'],
                    full,
                    core
                )

                evidence.append({
                    **task,
                    **result
                })

            results[key] = {
                'key':key,
                'name':row['name'],
                'rcept_no':row['rcept_no'],
                'source_url':row['source_url'],
                'core_chars':len(core),
                'evidence':evidence
            }

            save()
            consecutive = 0

        except Exception as e:

            failures.append({
                'key':key,
                'error_type':type(e).__name__
            })

            consecutive += 1

            print(
                'Audit error:',
                key,
                type(e).__name__,
                flush=True
            )

        if i%10 == 0 or i == len(todo):

            print(
                'Audit progress:',
                len(results),
                '/',
                len(tasks),
                flush=True
            )

        if consecutive >= 2:

            print(
                'Circuit breaker: checkpoint saved',
                flush=True
            )

            break

    output = []

    for key, record in sorted(
        results.items()
    ):

        for e in record['evidence']:

            output.append({
                'key':key,
                'name':record['name'],
                'rcept_no':record['rcept_no'],
                'source_url':record['source_url'],
                'core_chars':record['core_chars'],
                **e
            })

    fields = [
        'theme_id',
        'theme_name',
        'key',
        'name',
        'sample_group',
        'old_tier',
        'old_hits',
        'old_direct_blocks',
        'signal',
        'section',
        'rule',
        'term',
        'excerpt',
        'base_hits',
        'extra_hits',
        'signal_counts',
        'core_chars',
        'rcept_no',
        'source_url'
    ]

    with (OUT/'audit_results.csv').open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        w = csv.DictWriter(
            f, fieldnames=fields
        )

        w.writeheader()
        w.writerows(output)

    missed = [
        r for r in output

        if r['sample_group']=='seed'
        and r['old_tier']=='not_found'
    ]

    write_json(
        OUT/'seed_miss_evidence.json',
        missed
    )

    groups = {}

    for group in (
        'seed',
        'strong_candidate',
        'review'
    ):

        group_rows = [
            r for r in output
            if r['sample_group']==group
        ]

        groups[group] = dict(Counter(
            r['signal']
            for r in group_rows
        ))

    summary = {
        'selected_stocks':len(tasks),
        'completed_stocks':len(results),
        'selected_pairs':sum(
            map(len,tasks.values())
        ),
        'completed_pairs':len(output),

        'baseline_candidates':len(pairs),

        'baseline_thresholds':{
            str(n):sum(
                c['direct_blocks']>=n
                for c in pairs.values()
            )
            for n in (2,3,4,5)
        },

        'sample_signal_counts':groups,

        'seed_missed_inspected':len(missed),

        'seed_missed_extra_matches':sum(
            r['extra_hits']>0
            for r in missed
        ),

        'remaining_keys':sorted(
            set(tasks)-set(results)
        ),

        'errors':failures
    }

    write_json(
        OUT/'summary.json',
        summary
    )

    print(
        json.dumps(
            summary,
            ensure_ascii=False
        ),
        flush=True
    )

    if len(results)!=len(tasks):
        raise RuntimeError(
            'Audit incomplete; reuse checkpoint'
        )

    print(
        'Theme evidence audit: PASS',
        flush=True
    )


def selftest():

    assert signal(
        '당사는 HBM 제품을 생산합니다.',
        'core'
    ) == 'own_operation_signal'

    assert signal(
        '당사는 HBM 검사장비를 개발 중입니다.',
        'core'
    ) == 'development_signal'

    assert signal(
        'HBM 시장 규모가 성장할 전망입니다.',
        'core'
    ) == 'indirect_mention'

    assert signal(
        '당사는 HBM을 생산하지 않습니다.',
        'core'
    ) == 'negative_context'

    assert signal(
        '당사는 HBM 생산을 검토하고 있습니다.',
        'core'
    ) != 'own_operation_signal'

    assert signal(
        '당사는 HBM 제품을 생산합니다.',
        'business'
    ) != 'own_operation_signal'

    assert signal(
        '고객사의 HBM 매출이 증가했습니다.',
        'core'
    ) == 'indirect_mention'

    assert inspect_theme(
        'HBM',
        '일반 식품 제조업',
        '일반 식품 제조업'
    )['signal'] == 'no_match'

    print(
        'Theme audit selftest: PASS (8 tests)',
        flush=True
    )


if __name__ == '__main__':

    import sys

    if len(sys.argv)>1 and sys.argv[1]=='selftest':
        selftest()
    else:
        run()
