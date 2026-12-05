"""Synthetic recovery integration test. No live data, API, or remote Git writes."""
import argparse
import csv
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
BASE = 'data/v2/days/20261202.csv.gz'
BAD = 'data/v2/days/20261203.csv.gz'
GOOD = 'data/v2/days/20261204.csv.gz'
AUX = 'data/v2/aux.json'
PENDING = 'data/v2/pending_dates.json'
EXPECTED = {BAD, GOOD, AUX, PENDING}
EXPECTED_ERROR = '20261203.csv.gz KOSPI:000001: OHLC range mismatch'
FIELDS = ['key', 'market', 'code', 'name', 'close', 'open', 'high', 'low', 'volume', 'value']


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def output(key, value):
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            f.write(f'{key}={value}\n')


def snapshot(path, bad=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, 'wt', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for market in ('KOSPI', 'KOSDAQ'):
            for i in range(1, 501):
                code = f'{i:06d}'
                writer.writerow({
                    'key': f'{market}:{code}', 'market': market,
                    'code': code, 'name': 'Synthetic ' + code,
                    'close': 120 if bad and market == 'KOSPI' and i == 1 else 100,
                    'open': 99, 'high': 110, 'low': 90,
                    'volume': 100, 'value': 10000
                })


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, sort_keys=True), encoding='utf-8')


def init_fixture(root):
    # A new directory is mandatory; never modify an existing repository.
    root.mkdir(parents=True, exist_ok=False)
    (root / 'scripts').mkdir()
    for name in ('validate_stock_snapshots.py', 'preserve_recovery.py'):
        shutil.copyfile(SOURCE / name, root / 'scripts' / name)
    git(root, 'init', '-q')
    git(root, 'config', 'user.name', 'Synthetic recovery test')
    git(root, 'config', 'user.email', 'synthetic@example.invalid')
    snapshot(root / BASE)
    write_json(root / AUX, {'20261202': {'kospi': 3000}})
    write_json(root / PENDING, {})
    git(root, 'add', 'scripts', 'data')
    git(root, 'commit', '-qm', 'Synthetic baseline')
    return git(root, 'rev-parse', 'HEAD').decode().strip()


def validate(root):
    return subprocess.run(
        [sys.executable, str(root / 'scripts/validate_stock_snapshots.py')],
        cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )


def prepare(root):
    base = init_fixture(root)
    first = validate(root)
    require(first.returncode == 0, 'Synthetic baseline did not pass validation')
    snapshot(root / GOOD)
    snapshot(root / BAD, bad=True)
    write_json(root / AUX, {'20261202': {'kospi': 3000}, '20261204': {'kospi': 3100}})
    write_json(root / PENDING, {'20261203': {'status': 'synthetic_invalid_ohlc', 'attempts': 1}})
    (root / 'data/v2/ignored-test.txt').write_text('synthetic excluded file', encoding='utf-8')
    print('Synthetic baseline: PASS', flush=True)
    print('Synthetic baseline commit:', base, flush=True)
    output('base', base)


def expect_failure(root):
    result = validate(root)
    print(result.stdout, end='', flush=True)
    require(result.returncode != 0 and EXPECTED_ERROR in result.stdout,
            'Validation did not fail for the intended synthetic OHLC error')
    print('Expected OHLC failure confirmed', flush=True)
    output('expected_failure', 'true')
    # The workflow marks this one step continue-on-error and checks its outcome.
    return 1


def check_baseline(root, base):
    require(git(root, 'rev-parse', 'HEAD').decode().strip() == base,
            'Synthetic HEAD unexpectedly changed')
    require((root / BASE).read_bytes() == git(root, 'show', f'{base}:{BASE}'),
            'Committed baseline snapshot changed')
    for path in (BAD, GOOD):
        require(not git(root, 'ls-tree', '--name-only', base, '--', path).strip(),
                'Unverified candidate committed')
    require(not git(root, 'remote').strip(), 'Synthetic repo unexpectedly has a remote')
    print('Baseline snapshot preserved; candidates not committed: PASS', flush=True)


def verify(root, artifact, restore, base):
    check_baseline(root, base)
    require(not artifact.is_symlink() and artifact.is_dir(), 'Missing artifact directory')
