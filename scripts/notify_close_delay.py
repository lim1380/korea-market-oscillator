import datetime as dt
import json
import os
import re
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/v2'
KST = dt.timezone(dt.timedelta(hours=9))
CUTOFF = dt.time(22, 17)


def read_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding='utf-8'))


def latest_due(now, holidays):
    day = now.date()

    if now.time() < CUTOFF:
        day -= dt.timedelta(days=1)

    while (day.weekday() >= 5
           or day.strftime('%Y%m%d') in holidays):
        day -= dt.timedelta(days=1)

    return day.strftime('%Y%m%d')


def send_telegram(message):
    token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    chat_id = os.environ.get('TELEGRAM_CHAT_ID', '').strip()

    if not token or not chat_id:
        raise SystemExit('Telegram secrets missing')

    payload = json.dumps({
        'chat_id': chat_id,
        'text': message
    }).encode('utf-8')

    req = urllib.request.Request(
        f'https://api.telegram.org/bot{token}/sendMessage',
        data=payload,
        headers={'Content-Type': 'application/json'}
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            result = json.load(res)

    except urllib.error.HTTPError as e:
        raise SystemExit(
            f'Telegram HTTP error: {e.code}'
        ) from None

    except Exception:
        raise SystemExit(
            'Telegram connection failed'
        ) from None

    if not result.get('ok'):
        raise SystemExit('Telegram close delay alert failed')


def save_state(path, state):
    tmp = path.with_suffix('.json.tmp')

    tmp.write_text(
        json.dumps(
            state,
            ensure_ascii=False,
            sort_keys=True
        ),
        encoding='utf-8'
    )

    tmp.replace(path)


def main(now=None):
    now = now or dt.datetime.now(KST)

    holidays = set(
        read_json(DATA / 'holidays.json', [])
    )

    due = latest_due(now, holidays)

    available = {
        p.name[:8]
        for p in (DATA / 'days').glob('*.csv.gz')
        if re.fullmatch(r'\d{8}\.csv\.gz', p.name)
    }

    latest = max(available, default='없음')
    path = DATA / 'close_alert_state.json'
    state = read_json(path, {})

    if not isinstance(state, dict):
        raise RuntimeError('Invalid close alert state')

    pending = read_json(DATA / 'pending_dates.json', {})

    repo = os.environ.get('GITHUB_REPOSITORY', '')
    run_id = os.environ.get('GITHUB_RUN_ID', '')
    run_url = f'https://github.com/{repo}/actions/runs/{run_id}'
    now_s = now.isoformat(timespec='seconds')

    # Check successful validation and deployment
    refresh_ok = os.environ.get('REFRESH_RESULT') == 'success'
    validated = set()

    if refresh_ok:
        dates = json.loads(
            os.environ.get('VALIDATED_DATES') or '[]'
        )

        if not isinstance(dates, list) or not all(
            isinstance(d, str) and re.fullmatch(r'\d{8}', d)
            for d in dates
        ):
            raise RuntimeError('Invalid validated dates')

        validated = set(dates)

    # Send recovery notifications for previously alerted dates
    for day, entry in sorted(state.items()):

        if isinstance(entry, str):
            alerted_at = entry

        elif isinstance(entry, dict) and entry.get('recovered_at'):
            continue

        else:
            raise RuntimeError('Invalid close alert entry')

        if day in holidays or day not in available or day in pending:
            continue

        if not refresh_ok or day not in validated:
            print(
                'Close recovery alert: DEFERRED',
                day, flush=True
            )
            continue

        message = (
            '✅ 오실레이터 종가 데이터 복구 완료\n\n'
            f'복구 거래일: {day}\n'
            f'최초 경고: {alerted_at}\n'
            f'복구 확인 시각: {now:%Y-%m-%d %H:%M:%S} KST\n\n'
            '데이터 검증 및 정상 배포 상태 확인 완료.\n\n'
            'https://lim1380.github.io/korea-market-oscillator/\n'
            f'{run_url}'
        )

        send_telegram(message)

        state[day] = {
            'alerted_at': alerted_at,
            'recovered_at': now_s
        }

        save_state(path, state)

        print('Close recovery alert: SENT', day, flush=True)

    # Existing close delay monitoring
    print(
        'Close delay check:', due,
        'latest saved:', latest,
        flush=True
    )

    if due in available:
        print('Close delay alert: NOT NEEDED', flush=True)
        return

    if due in state:
        print('Close delay alert: ALREADY SENT', due, flush=True)
        return

    count = pending.get(due, {}).get('attempts', 0)

    message = (
        '⚠️ 오실레이터 종가 데이터 지연\n\n'
        f'미수신 거래일: {due}\n'
        f'최신 저장 종가: {latest}\n'
        f'기록된 실패 횟수: {count}\n'
        f'확인 시각: {now:%Y-%m-%d %H:%M:%S} KST\n\n'
        '저장소의 종가 데이터 기준 경고입니다.\n'
        '다음 자동 실행에서 복구를 시도합니다.\n\n'
        f'{run_url}'
    )

    send_telegram(message)

    state[due] = now_s
    save_state(path, state)

    print('Close delay alert: SENT', due, flush=True)


if __name__ == '__main__':
    main()
