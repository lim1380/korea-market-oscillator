import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUPPORT = {
    'aux.json', 'credit.json', 'metadata.json',
    'metadata_cache.json', 'aux_retry_state.json',
    'credit_fetch_state.json', 'pending_dates.json'
}


def git(*args):
    return subprocess.check_output(
        ['git', *args], cwd=ROOT
    )


def preserve(base, output):
    base = git(
        'rev-parse', '--verify', base + '^{commit}'
    ).decode().strip()

    changed = git(
        'diff', '--name-only', '--no-renames', '-z',
        base, '--', 'data/v2'
    )

    untracked = git(
        'ls-files', '--others', '--exclude-standard',
        '-z', '--', 'data/v2'
    )

    names = set(
        (changed + untracked).decode('utf-8').split('\0')
    )

    entries = []

    for name in sorted(names):
        allowed = (
            re.fullmatch(
                r'data/v2/days/\d{8}\.csv\.gz', name
            )
            or name in {'data/v2/' + x for x in SUPPORT}
        )

        if not allowed:
            continue

        src = ROOT / name

        if not src.is_file() or src.is_symlink():
            continue

        if not src.resolve().is_relative_to(ROOT.resolve()):
            raise RuntimeError('Unsafe recovery file path')

        dst = output / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)

        entries.append({
            'path': name,
            'bytes': dst.stat().st_size,
            'sha256': hashlib.sha256(
                dst.read_bytes()
            ).hexdigest()
        })

    if entries:
        manifest = {
            'base_commit': base,
            'runner_head': git(
                'rev-parse', 'HEAD'
            ).decode().strip(),
            'run_id': os.environ.get('GITHUB_RUN_ID', ''),
            'status': 'unverified_recovery_candidate',
            'files': entries
        }

        (output / 'manifest.json').write_text(
            json.dumps(manifest, indent=2),
            encoding='utf-8'
        )

    print(
        'Recovery candidate files:',
        len(entries),
        flush=True
    )

    return bool(entries)


if __name__ == '__main__':
    p = argparse.ArgumentParser()

    p.add_argument('--base', required=True)

    p.add_argument(
        '--output', required=True, type=Path
    )

    args = p.parse_args()

    has_files = preserve(args.base, args.output)

    if os.environ.get('GITHUB_OUTPUT'):
        with open(
            os.environ['GITHUB_OUTPUT'],
            'a',
            encoding='utf-8'
        ) as f:
            f.write(
                f'has_files={str(has_files).lower()}\n'
            )
