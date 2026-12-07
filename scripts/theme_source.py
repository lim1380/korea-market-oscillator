import csv
import gzip
import io
import json
import os
import re
import time
import zipfile
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from theme_mapping import load_theme_mapping


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/v2'

BASE = 'https://opendart.fss.or.kr/api/'
VIEWER = 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo='

MAX_REQUESTS = 1200
MAX_BYTES = 96 * 1024 * 1024

PILOT_KEYS = (
    'KOSPI:005930',
    'KOSPI:000660',
    'KOSPI:034020',
    'KOSDAQ:192250',
    'KOSDAQ:141080'
)


class DartError(RuntimeError):
    pass


class DartClient:

    def __init__(self, key):
        self.key = key.strip()
        self.calls = 0

        if not self.key:
            raise DartError(
                'DART_API_KEY is missing'
            )
    def fetch(self, endpoint, **params):
        import http.client

        query = urllib.parse.urlencode({
            'crtfc_key': self.key,
            **params
        })

        url = BASE + endpoint + '?' + query

        receipt = str(
            params.get('rcept_no', '-')
        )

        if not re.fullmatch(
            r'\d{14}', receipt
        ):
            receipt = '-'

        last = 'unknown'

        for attempt, timeout in enumerate(
            (30, 45, 60), 1
        ):

            if self.calls >= MAX_REQUESTS:
                raise DartError(
                    'DART request budget exceeded'
                )

            self.calls += 1

            time.sleep(0.2)
            start = time.monotonic()

            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        'User-Agent':
                            'MarketThemeResearch/1.0',
                        'Accept': '*/*'
                    }
                )

                with urllib.request.urlopen(
                    request,
                    timeout=timeout
                ) as response:

                    raw = response.read(
                        MAX_BYTES + 1
                    )

                if len(raw) > MAX_BYTES:
                    raise DartError(
                        'DART response too large'
                    )

                return raw

            except urllib.error.HTTPError as e:

                last = f'HTTP_{e.code}'

                retry = (
                    e.code in (408, 429)
                    or e.code >= 500
                )

                e.close()

                if not retry:
                    raise DartError(
                        f'DART HTTP {e.code}'
                    ) from None

            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                http.client.HTTPException
            ) as e:

                reason = getattr(
                    e, 'reason', e
                )

                last = type(reason).__name__

                errno = getattr(
                    reason, 'errno', None
                )

                if isinstance(errno, int):
                    last += f'_{errno}'

            print(
                'DART retry:',
                endpoint,
                receipt,
                f'attempt={attempt}/3',
                f'elapsed={time.monotonic()-start:.1f}s',
                f'cause={last}',
                flush=True
            )

            if attempt < 3:
                time.sleep(2 ** attempt)

        raise DartError(
            f'DART transport exhausted: {last}'
        ) from None
    def json(self, endpoint, **params):
        raw = self.fetch(endpoint, **params)

        try:
            data = json.loads(raw)

        except (ValueError, UnicodeError):
            raise DartError(
                'Invalid DART JSON response'
            ) from None

        status = str(data.get('status', ''))

        if status not in ('000', '013'):
            raise DartError(
                f'DART API status {status}'
            )

        return data

    def archive(self, endpoint, **params):
        raw = self.fetch(endpoint, **params)

        if not zipfile.is_zipfile(io.BytesIO(raw)):

            try:
                status = ET.fromstring(raw).findtext(
                    'status'
                ) or 'unknown'

            except ET.ParseError:
                status = 'unknown'

            raise DartError(
                f'DART ZIP response status {status}'
            )

        return raw


def read_universe(data=DATA):

    meta = json.loads(
        (data / 'metadata.json').read_text(
            encoding='utf-8'
        )
    )

    day = meta['date']

    if not re.fullmatch(r'\d{8}', day):
        raise ValueError(
            'Invalid metadata date'
        )

    path = data / 'days' / f'{day}.csv.gz'

    with gzip.open(
        path,
        'rt',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        rows = list(csv.DictReader(f))

    if not rows:
        raise ValueError(
            'Empty KRX universe'
        )

    seen = set()

    for r in rows:
        key = r['key']

        if key in seen:
            raise ValueError(
                f'Duplicate KRX key: {key}'
            )

        seen.add(key)

        if key != f"{r['market']}:{r['code']}":
            raise ValueError(
                f'KRX key mismatch: {key}'
            )

        info = meta['items'].get(key, {})

        name = r['name']
        kind = info.get('kind', '')
        group = info.get('group', '').upper()

        excluded = (
            '스팩' in name
            or '기업인수목적' in name
            or 'SPAC' in name.upper()
            or '리츠' in name
            or any(
                x in group
                for x in ('ETF', 'ETN', 'REIT')
            )
        )

        if excluded or (
            kind and '보통' not in kind
        ):
            scope = 'excluded'

        elif not kind:
            scope = 'metadata_missing'

        else:
            scope = 'ordinary'

        r['scope'] = scope

    return day, rows


def parse_corp_codes(raw):
    by_stock = defaultdict(set)

    with zipfile.ZipFile(
        io.BytesIO(raw)
    ) as z:

        candidates = [
            x for x in z.infolist()

            if x.filename.upper().endswith(
                'CORPCODE.XML'
            )
        ]

        if len(candidates) != 1:
            raise ValueError(
                'CORPCODE.XML missing or ambiguous'
            )

        item = candidates[0]

        if item.file_size > MAX_BYTES:
            raise ValueError(
                'Corporate XML too large'
            )

        root = ET.fromstring(
            z.read(item)
        )

        for node in root.findall('list'):

            stock = (
                node.findtext('stock_code')
                or ''
            ).strip()

            corp = (
                node.findtext('corp_code')
                or ''
            ).strip()

            if (
                re.fullmatch(
                    r'[0-9A-Z]{6}', stock
                )
                and re.fullmatch(
                    r'\d{8}', corp
                )
            ):
                by_stock[stock].add(corp)

    if not by_stock:
        raise ValueError(
            'No listed corporate codes'
        )

    return by_stock


def date_windows(day, days=550):

    end = datetime.strptime(
        day, '%Y%m%d'
    ).date()

    start = end - timedelta(
        days=days-1
    )

    while start <= end:

        stop = min(
            start + timedelta(days=59),
            end
        )

        yield (
            start.strftime('%Y%m%d'),
            stop.strftime('%Y%m%d')
        )

        start = stop + timedelta(days=1)


def report_rank(r, day):

    name = r.get('report_nm', '')
    receipt = r.get('rcept_no', '')
    filed = r.get('rcept_dt', '')

    if not re.fullmatch(
        r'\d{14}', receipt
    ):
        return None

    if (
        not re.fullmatch(r'\d{8}', filed)
        or filed > day
    ):
        return None

    if (
        '첨부정정' in name
        or '첨부추가' in name
        or '철회' in name
        or '철' in (r.get('rm') or '')
    ):
        return None

    match = re.search(
        r'(사업|반기|분기)보고서\s*'
        r'\(\s*(\d{4})\.(\d{2})',
        name
    )

    if not match:
        return None

    year = int(match.group(2))
    month = int(match.group(3))

    if not 1 <= month <= 12:
        return None

    if year * 100 + month > int(day[:6]):
        return None

    return (
        year,
        month,
        filed,
        receipt
    )


def collect_reports(client, wanted, day):

    best = {}
    ranks = {}

    for start, end in date_windows(day):

        page = 1
        seen_pages = set()

        while True:

            data = client.json(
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

            if data['status'] == '013':

                if page != 1:
                    raise DartError(
                        'Unexpected empty DART page'
                    )

                break

            reports = data.get('list', [])

            signature = tuple(
                r.get('rcept_no', '')
                for r in reports
            )

            if (
                not reports
                or signature in seen_pages
            ):
                raise DartError(
                    'Invalid DART pagination'
                )

            seen_pages.add(signature)

            for r in reports:

                corp = r.get('corp_code')

                if corp not in wanted:
                    continue

                rank = report_rank(r, day)

                if rank is None:
                    continue

                if (
                    corp not in ranks
                    or rank > ranks[corp]
                ):
                    ranks[corp] = rank
                    best[corp] = r

            total = int(data['total_page'])

            if total < page:
                raise DartError(
                    'Invalid DART total pages'
                )

            if page >= total:
                break

            page += 1

        print(
            'DART report window:',
            start,
            end,
            'matched reports=',
            len(best),
            'requests=',
            client.calls,
            flush=True
        )

    return best


def build_manifest(
    rows, corp_codes, reports
):
    result = []

    for r in rows:

        code = r['code']
        candidates = corp_codes.get(
            code, set()
        )

        corp = (
            next(iter(candidates))
            if len(candidates) == 1
            else ''
        )

        status = r['scope']
        report = {}

        if status == 'ordinary':

            if len(candidates) > 1:
                status = 'ambiguous_corp'

            elif not corp:
                status = 'no_corp_code'

            elif corp not in reports:
                status = 'no_periodic_report'

            else:
                status = 'ready'
                report = reports[corp]

        receipt = report.get(
            'rcept_no', ''
        )

        result.append({
            'key': r['key'],
            'code': code,
            'market': r['market'],
            'name': r['name'],
            'corp_code': corp,
            'status': status,
            'report_name': report.get(
                'report_nm', ''
            ),
            'report_date': report.get(
                'rcept_dt', ''
            ),
            'rcept_no': receipt,
            'source_url': (
                VIEWER + receipt
                if receipt else ''
            )
        })

    return result
def probe_document(raw):
    from html.parser import HTMLParser

    def is_business(text):
        # Normalize nested markup inside DART titles.
        text = re.sub(
            r'</?[A-Za-z][^<>]*>',
            '',
            text
        )

        clean = re.sub(
            r'[\s\u200b\ufeff]+',
            '',
            text
        )

        return clean.rstrip(
            '.:：'
        ).endswith('사업의내용')

    class TitleParser(HTMLParser):

        def __init__(self):
            super().__init__(
                convert_charrefs=True
            )

            self.tag = None
            self.parts = []
            self.titles = []

        def handle_starttag(self, tag, attrs):
            if tag in ('title', 'subtitle'):
                self.finish_title()
                self.tag = tag

        def handle_data(self, data):
            if self.tag is not None:
                self.parts.append(data)

        def handle_endtag(self, tag):
            if tag == self.tag:
                self.finish_title()

        def finish_title(self):
            if self.tag is not None:
                self.titles.append(
                    ''.join(self.parts)
                )

            self.tag = None
            self.parts = []

    def decode_document(blob):

        encodings = (
            ('utf-16', 'utf-8-sig', 'cp949')

            if blob.startswith(
                (b'\xff\xfe', b'\xfe\xff')
            )

            else (
                'utf-8-sig',
                'cp949',
                'euc-kr'
            )
        )

        for encoding in encodings:

            try:
                return (
                    blob.decode(encoding),
                    encoding
                )

            except UnicodeError:
                continue

        raise UnicodeError(
            'Unsupported document encoding'
        )

    parsed = 0
    strict = 0
    fallback = 0
    business = False
    diagnostics = []

    with zipfile.ZipFile(
        io.BytesIO(raw)
    ) as z:

        members = z.infolist()

        files = [
            x for x in members

            if not x.is_dir()

            and x.filename.lower().endswith(
                ('.xml', '.html', '.htm')
            )
        ]

        for item in files:

            info = {
                'file': item.filename,
                'bytes': item.file_size
            }

            diagnostics.append(info)

            if item.file_size > MAX_BYTES:

                info['status'] = 'too_large'
                continue

            try:

                text, encoding = decode_document(
                    z.read(item)
                )

            except UnicodeError:

                info['status'] = 'decode_failed'
                continue

            info['encoding'] = encoding

            # Remove conflicting XML declarations.
            text = re.sub(
                r'^\s*<\?xml\b[^?]*\?>',
                '',
                text,
                count=1,
                flags=re.I
            )

            try:

                root = ET.fromstring(text)

                titles = [
                    ''.join(node.itertext())

                    for node in root.iter()

                    if node.tag.split(
                        '}'
                    )[-1].upper()

                    in ('TITLE', 'SUBTITLE')
                ]

                strict += 1
                parsed += 1

                info['status'] = 'strict_xml'

            except (ET.ParseError, ValueError) as e:

                info['strict_error'] = str(e)[:150]

                parser = TitleParser()

                try:

                    parser.feed(text)
                    parser.close()

                except (
                    ValueError,
                    AssertionError
                ) as err:

                    info['status'] = 'fallback_failed'

                    info['fallback_error'] = (
                        type(err).__name__
                    )

                    continue

                titles = parser.titles

                if not titles:

                    info['status'] = 'no_title_tags'
                    continue

                fallback += 1
                parsed += 1

                info['status'] = (
                    'html_title_fallback'
                )

            found = any(
                is_business(t)
                for t in titles
            )

            info['title_count'] = len(titles)

            info['business_heading'] = found

            business = business or found

    return {
        'parsed_xml_files': parsed,
        'strict_xml_files': strict,
        'fallback_files': fallback,
        'business_heading': business,

        'archive_members': [
            x.filename
            for x in members[:20]
        ],

        'diagnostics': diagnostics[:20]
    }
def run_pilot(client, manifest):

    by_key = {
        r['key']: r
        for r in manifest
    }

    result = []

    for key in PILOT_KEYS:

        row = by_key.get(key, {})

        if row.get('status') != 'ready':
            continue

        try:
            raw = client.archive(
                'document.xml',
                rcept_no=row['rcept_no']
            )

            probe = probe_document(raw)

            result.append({
                'key': key,
                'rcept_no': row['rcept_no'],
                **probe
            })

        except Exception as e:

            result.append({
                'key': key,
                'error_type': type(e).__name__
            })

    return result


def main():

    client = DartClient(
        os.environ.get(
            'DART_API_KEY', ''
        )
    )

    day, rows = read_universe()

    print(
        'KRX universe:',
        day,
        len(rows),
        flush=True
    )
    reuse_run = os.environ.get(
        'THEME_REUSE_RUN_ID', ''
    ).strip()

    if reuse_run:

        cached = ROOT / 'theme_source_output'

        previous = json.loads(
            (cached / 'summary.json').read_text(
                encoding='utf-8'
            )
        )

        with (cached / 'report_manifest.csv').open(
            encoding='utf-8-sig',
            newline=''
        ) as f:

            manifest = list(csv.DictReader(f))

        expected = {
            r['key']: r
            for r in rows
        }

        actual = {
            r['key']: r
            for r in manifest
        }

        if previous.get('market_date') != day:

            raise DartError(
                'Cached manifest date mismatch. '
                'Run without reuse_run_id.'
            )

        if (
            len(manifest) != len(rows)
            or len(actual) != len(manifest)
            or set(actual) != set(expected)
        ):

            raise DartError(
                'Cached manifest universe mismatch'
            )

        if dict(Counter(
            r['status'] for r in manifest
        )) != previous.get('statuses'):

            raise DartError(
                'Cached manifest status mismatch'
            )

        for k, r in actual.items():

            if any(
                r[f] != expected[k][f]

                for f in (
                    'code',
                    'market',
                    'name'
                )
            ):

                raise DartError(
                    f'Cached stock mismatch: {k}'
                )

            if r['status'] == 'ready':

                if (
                    not re.fullmatch(
                        r'\d{8}',
                        r['corp_code']
                    )

                    or not re.fullmatch(
                        r'\d{14}',
                        r['rcept_no']
                    )

                    or not re.fullmatch(
                        r'\d{8}',
                        r['report_date']
                    )

                    or r['report_date'] > day

                    or r['source_url'] != (
                        VIEWER + r['rcept_no']
                    )
                ):

                    raise DartError(
                        f'Invalid cached report: {k}'
                    )

        print(
            'DART manifest reused:',
            reuse_run,
            len(manifest),
            flush=True
        )

    else:

        corp_codes = parse_corp_codes(
            client.archive('corpCode.xml')
        )

        wanted = set()

        for r in rows:

            if r['scope'] != 'ordinary':
                continue

            codes = corp_codes.get(
                r['code'], set()
            )

            if len(codes) == 1:
                wanted.update(codes)

        if not wanted:
            raise DartError(
                'No matched ordinary stocks'
            )

        reports = collect_reports(
            client,
            wanted,
            day
        )

        manifest = build_manifest(
            rows,
            corp_codes,
            reports
        )
    seed = load_theme_mapping(
        DATA / 'themes.csv'
    )

    by_key = {
        r['key']: r
        for r in manifest
    }

    seed_ready = sum(
        by_key.get(k, {}).get('status')
        == 'ready'

        for k in seed['by_stock']
    )

    pilot = run_pilot(
        client, manifest
    )

    counts = Counter(
        r['status']
        for r in manifest
    )

    summary = {
        'market_date': day,
        'universe': len(manifest),
        'statuses': dict(counts),
        'seed_themes': len(seed['themes']),
        'seed_unique_stocks': len(seed['by_stock']),
        'seed_ready': seed_ready,
        'requests': client.calls,
        'pilot': pilot
    }

    out = ROOT / 'theme_source_output'
    out.mkdir(exist_ok=True)

    with (out / 'report_manifest.csv').open(
        'w',
        encoding='utf-8-sig',
        newline=''
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=list(
                manifest[0].keys()
            )
        )

        writer.writeheader()
        writer.writerows(manifest)

    (out / 'summary.json').write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )

    print(
        'Theme source summary:',
        json.dumps(
            summary,
            ensure_ascii=False
        ),
        flush=True
    )

    if not counts.get('ready', 0):
        raise DartError(
            'No usable periodic reports'
        )

    if not any(
        x.get('business_heading')
        for x in pilot
    ):
        raise DartError(
            'Business section pilot not verified'
        )

    print(
        'Theme source discovery: PASS',
        flush=True
    )


if __name__ == '__main__':
    main()
