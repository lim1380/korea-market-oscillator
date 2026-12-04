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

    print(
        'Close delay check:', due,
        'latest saved:', latest,
        flush=True
    )

    if due in available:
        print('Close delay alert: NOT NEEDED', flush=True)
        return

    path = DATA / 'close_alert_state.json'
    state = read_json(path, {})

    if not isinstance(state, dict):
        raise RuntimeError('Invalid close alert state')

    if due in state:
        print('Close delay alert: ALREADY SENT', due, flush=True)
        return

    pending = read_json(DATA / 'pending_dates.json', {})
    count = pending.get(due, {}).get('attempts', 0)

    repo = os.environ.get('GITHUB_REPOSITORY', '')
    run_id = os.environ.get('GITHUB_RUN_ID', '')

    message = (
        '⚠️ 오실레이터 종가 데이터 지연\n\n'
        f'미수신 거래일: {due}\n'
        f'최신 저장 종가: {latest}\n'
        f'기록된 실패 횟수: {count}\n'
        f'확인 시각: {now:%Y-%m-%d %H:%M:%S} KST\n\n'
        '저장소의 종가 데이터 기준 경고입니다.\n'
        '다음 자동 실행에서 복구를 시도합니다.\n\n'
        f'https://github.com/{repo}/actions/runs/{run_id}'
    )

    send_telegram(message)

    state[due] = now.isoformat(timespec='seconds')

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

    print('Close delay alert: SENT', due, flush=True)


if __name__ == '__main__':
    main()
