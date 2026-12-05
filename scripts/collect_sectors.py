import csv
import datetime as dt
import gzip
import io
import json
import os
import re
import time
import zipfile
import xml.etree.ElementTree as ET

from collections import defaultdict
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/v2'
OUT = ROOT / 'sector-output'

KST = dt.timezone(dt.timedelta(hours=9))
BASE = 'https://opendart.fss.or.kr/api/'

# Industry division display labels.
SECTORS = {
    '01':'농업',
    '02':'임업',
    '03':'어업',
    '05':'석탄·원유·천연가스',
    '06':'금속광업',
    '07':'비금속광업',
    '08':'광업지원',
    '10':'식료품',
    '11':'음료',
    '12':'담배',
    '13':'섬유',
    '14':'의류',
    '15':'가죽·신발',
    '16':'목재',
    '17':'펄프·종이',
    '18':'인쇄·기록매체',
    '19':'석유정제',
    '20':'화학',
    '21':'의약품',
    '22':'고무·플라스틱',
    '23':'비금속광물',
    '24':'1차금속',
    '25':'금속가공',
    '26':'전자·통신장비',
    '27':'의료·정밀기기',
    '28':'전기장비',
    '29':'기계·장비',
    '30':'자동차',
    '31':'기타 운송장비',
    '32':'가구',
    '33':'기타 제조',
    '34':'산업장비 수리',
    '35':'전기·가스',
    '36':'수도',
    '37':'하수·폐수',
    '38':'폐기물·재활용',
    '39':'환경복원',
    '41':'종합건설',
    '42':'전문건설',
    '45':'자동차 판매',
    '46':'도매·상품중개',
    '47':'소매',
    '49':'육상운송',
    '50':'수상운송',
    '51':'항공운송',
    '52':'창고·운송지원',
    '55':'숙박',
    '56':'음식점',
    '58':'출판·소프트웨어',
    '59':'영상·오디오',
    '60':'방송',
    '61':'통신',
    '62':'프로그래밍·시스템통합',
    '63':'정보서비스',
    '64':'금융',
    '65':'보험·연금',
    '66':'금융지원',
    '68':'부동산',
    '70':'연구개발',
    '71':'전문서비스',
    '72':'엔지니어링',
    '73':'기타 과학기술',
    '74':'사업시설관리',
    '75':'사업지원',
    '76':'임대',
    '84':'공공행정',
    '85':'교육',
    '86':'보건',
    '87':'사회복지',
    '90':'창작·예술',
    '91':'스포츠·오락',
    '94':'협회·단체',
    '95':'수리서비스',
    '96':'개인서비스',
    '97':'가구 내 고용',
    '98':'가구 자가소비 생산',
    '99':'국제기관'
}


def sector_name(code):
    code = str(code or '').strip()

    if not re.fullmatch(r'[0-9]{2,5}', code):
        return None

    return SECTORS.get(code[:2])


def normalize_name(name):
    s = str(name or '').upper()

    s = re.sub(
        r'\(주\)|주식회사|\(REG\.S\)',
        '',
        s
    )

    return re.sub(
        r'[^0-9A-Z가-힣]', '', s
    )


def request(endpoint, params):
    key = os.environ.get('DART_API_KEY', '').strip()

    if not key:
        raise RuntimeError(
            'DART_API_KEY secret is missing'
        )

    url = BASE + endpoint + '?' + urlencode({
        'crtfc_key':key,
        **params
    })

    for attempt in range(3):
        try:
            with urlopen(url, timeout=40) as response:
                return response.read()

        except HTTPError as e:
            if e.code not in (429,500,502,503,504):
                raise RuntimeError(
                    f'DART HTTP status {e.code}'
                ) from None

        except (URLError, TimeoutError):
            pass

        time.sleep(2**attempt)

    raise RuntimeError(
        'DART request failed after retries'
    ) from None


def corp_codes():
    body = request('corpCode.xml', {})

    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            files = [
                p for p in z.namelist()
                if p.lower().endswith('corpcode.xml')
            ]

            if len(files) != 1:
                raise RuntimeError('Invalid corpCode archive')

            root = ET.fromstring(z.read(files[0]))

    except (zipfile.BadZipFile, ET.ParseError):
        raise RuntimeError(
            'DART corpCode response is not a valid archive'
        ) from None

    out = defaultdict(set)

    for row in root.findall('list'):
        code = (row.findtext('stock_code') or '').strip().upper()
        corp = (row.findtext('corp_code') or '').strip()

        if (
            re.fullmatch(r'[0-9A-Z]{6}',code)
            and re.fullmatch(r'[0-9]{8}',corp)
        ):
            out[code].add(corp)

    if not out:
        raise RuntimeError('Empty DART stock code mapping')

    return out


def company(corp):
    time.sleep(.15)

    data = json.loads(
        request(
            'company.json',
            {'corp_code':corp}
        ).decode('utf-8')
    )

    status = str(data.get('status',''))

    if status == '013':
        return None

    if status != '000':
        raise RuntimeError(
            f'DART company API status {status}'
        )

    return data


def match_company(row, info):
    if not info:
        return None, 'company_not_found'

    if str(info.get('stock_code','')).strip().upper() != row['code']:
        return None, 'stock_code_mismatch'

    markets = {
        'KOSPI':'Y',
        'KOSDAQ':'K'
    }

    if info.get('corp_cls') != markets.get(row['market']):
        return None, 'market_mismatch'

    if (
        not normalize_name(row['name'])
        or normalize_name(info.get('stock_name'))
            != normalize_name(row['name'])
    ):
        return None, 'name_mismatch'

    industry = str(
        info.get('induty_code') or ''
    ).strip()

    sector = sector_name(industry)

    if not sector:
        return None, 'unknown_industry_code'

    return {
        'code':row['code'],
        'sector':sector,
        'industry_code':industry,
        'market':row['market'],
        'name':row['name'],
        'source':'OpenDART 기업개황',
        'observed_date':dt.datetime.now(KST).strftime('%Y%m%d')
    }, None


def latest_stocks():
    from dashboard_v2 import classify

    paths = sorted(
        (DATA/'days').glob('*.csv.gz')
    )

    if not paths:
        raise RuntimeError('No KRX snapshots')

    day = paths[-1].name[:8]

    with gzip.open(
        paths[-1],'rt',encoding='utf-8-sig'
    ) as f:
        rows = list(csv.DictReader(f))

    meta_info = json.loads(
        (DATA/'metadata.json').read_text(
            encoding='utf-8'
        )
    )

    meta = (
        meta_info.get('items',{})
        if meta_info.get('date') == day
        else {}
    )

    seen = set()

    for row in rows:
        code = row['code'].strip().upper()

        if (
            not re.fullmatch(r'[0-9A-Z]{6}',code)
            or code in seen
        ):
            raise RuntimeError(
                'Invalid or duplicate stock code'
            )

        seen.add(code)
        row['code'] = code

        kind, _ = classify(row,meta)

        row['ordinary'] = kind.startswith('보통주')
        row['active'] = float(row['volume'] or 0)>0

    return day, rows


def write_csv(path, rows, fields):
    with path.open(
        'w',encoding='utf-8-sig',newline=''
    ) as f:
        writer = csv.DictWriter(
            f,fieldnames=fields
        )

        writer.writeheader()
        writer.writerows(rows)


def main():
    day, rows = latest_stocks()
    lookup = corp_codes()

    mapped = []
    unmapped = []

    for i,row in enumerate(rows,1):
        code = row['code']
        corps = lookup.get(code,set())

        result = None

        if not row['ordinary']:
            reason = 'excluded_instrument'

        elif not corps:
            reason = 'no_dart_code'

        elif len(corps)!=1:
            reason = 'duplicate_dart_code'

        else:
            result,reason = match_company(
                row,company(next(iter(corps)))
            )

        if result:
            mapped.append(result)

        else:
            unmapped.append({
                'code':code,
                'name':row['name'],
                'market':row['market'],
                'ordinary':row['ordinary'],
                'active':row['active'],
                'reason':reason
            })

        if i%100==0:
            print(
                'Sector collection:',
                i,'/',len(rows),
                'mapped=',len(mapped),
                flush=True
            )

    if not mapped:
        raise RuntimeError('No valid sector mappings')

    keys = {r['code'] for r in mapped}

    if len(keys)!=len(mapped):
        raise RuntimeError('Duplicate sector mapping')

    summary = {
        'snapshot_date':day,
        'source':'OpenDART 기업개황',
        'source_url':'https://opendart.fss.or.kr/',
        'taxonomy':'DART 업종코드 앞 두 자리 자체 약칭',
        'classification_effective_date':None,
        'markets':{}
    }

    for market in ('ALL','KOSPI','KOSDAQ'):
        rr = [
            r for r in rows
            if market=='ALL' or r['market']==market
        ]

        ordinary = [
            r for r in rr
            if r['ordinary']
        ]

        active = [
            r for r in ordinary
            if r['active']
        ]

        n = sum(r['code'] in keys for r in active)

        summary['markets'][market] = {
            'total':len(rr),
            'mapped':sum(r['code'] in keys for r in rr),
            'ordinary':len(ordinary),
            'active_ordinary':len(active),
            'active_mapped':n,
            'active_coverage_pct':round(
                n/len(active)*100,2
            ) if active else None
        }

    summary['unmapped_reasons'] = {
        reason:sum(r['reason']==reason for r in unmapped)
        for reason in sorted({
            r['reason'] for r in unmapped
        })
    }

    OUT.mkdir(parents=True,exist_ok=True)

    write_csv(
        OUT/'sectors.csv',
        sorted(mapped,key=lambda r:r['code']),
        [
            'code','sector','industry_code',
            'market','name','source','observed_date'
        ]
    )

    write_csv(
        OUT/'unmapped.csv',
        unmapped,
        [
            'code','name','market',
            'ordinary','active','reason'
        ]
    )

    (OUT/'coverage.json').write_text(
        json.dumps(
            summary,ensure_ascii=False,indent=2
        ),
        encoding='utf-8'
    )

    print(
        json.dumps(
            summary,ensure_ascii=False,indent=2
        ),
        flush=True
    )

    print('Sector collection: COMPLETE',flush=True)


if __name__=='__main__':
    main()
