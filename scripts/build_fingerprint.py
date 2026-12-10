import datetime as dt
import hashlib
import os
import subprocess
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from theme_dashboard import snapshot_signature

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/v2'
KST = dt.timezone(dt.timedelta(hours=9))


def fingerprint():
    tracked = subprocess.check_output(
        ['git', 'ls-files', '-z', '--', 'scripts', 'web',
         '.github/workflows/refresh.yml'], cwd=ROOT
    ).decode('utf-8').split('\0')

    files = {ROOT / p for p in tracked if p}

    files.update((DATA / 'days').glob('*.csv.gz'))

    files.update(DATA / n for n in (
        'aux.json', 'credit.json', 'metadata.json',
        'holidays.json', 'last_candidates.json',
        'sectors.csv'
    ))

    digest = hashlib.sha256()

    context = '|'.join((
        dt.datetime.now(KST).date().isoformat(),
        sys.version.split()[0],
        np.__version__,
        pd.__version__
    ))

    digest.update(context.encode('utf-8') + b'\n')
    # Include the published theme snapshot.
    # Pending recovery files are not published data.

    theme_signature = (
        snapshot_signature()
        or 'unavailable'
    )

    digest.update(
        (
            'theme_snapshot\0'
            + theme_signature
            + '\n'
        ).encode('utf-8')
    )
    history_signature = os.environ.get(
        'GROUP_HISTORY_SIGNATURE',
        'unavailable'
    )

    digest.update(
        (
            'group_history\0'
            + history_signature
            + '\n'
        ).encode('utf-8')
    )
    for p in sorted(
        files,
        key=lambda x: x.relative_to(ROOT).as_posix()
    ):
        name = p.relative_to(ROOT).as_posix()

        value = (
            hashlib.sha256(p.read_bytes()).hexdigest()
            if p.is_file() else 'missing'
        )

        digest.update(
            (name + '\0' + value + '\n').encode('utf-8')
        )

    return digest.hexdigest()


if __name__ == '__main__':
    print(fingerprint())
