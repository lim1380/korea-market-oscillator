import json
import math
import csv
import gzip
import os
from pathlib import Path
from datetime import datetime, timedelta, timezone
from collections import Counter
from data_freshness import build_freshness
from notify_close_delay import latest_due
from instrument_audit import audit_classification
from dashboard_v2 import classify
from validate_market_sentiment import audit_market_sentiment
from rs_metrics import audit_rs
from rs_changes import audit_rs_changes
from rs_line import audit_rs_line
from listing_history import audit_listing_history
from vcp_v2 import audit_vcp_v2
from vcp_state import audit_vcp_state
from vcp_score import audit_vcp_score
from sector_mapping import load_sector_mapping
from sector_periods import audit_sector_periods
from sector_rotation import audit_sector_rotation
from sector_breadth import audit_sector_breadth
from sector_breadth_changes import audit_breadth_changes
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/v2"
WEB = ROOT / "web/data"

errors = []
warnings = []

def valid_number(x):
    return (
        isinstance(x, (int, float))
        and not isinstance(x, bool)
        and math.isfinite(x)
    )

def check(condition, message):
    if not condition:
        errors.append(message)

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def is_session(day, holidays):
    return (
        day.weekday() < 5
        and day.strftime("%Y%m%d") not in holidays
    )

def main():
    d = read_json(WEB / "dashboard.json")
    holidays = set(read_json(DATA / "holidays.json"))
    now = datetime.now(timezone(timedelta(hours=9)))

    latest = datetime.strptime(
        d["date"], "%Y%m%d"
    ).date()

    # 09:00 KST 이후에는 직전 거래일 종가 필수
    anchor = now.date()
    if now.hour < 9:
        anchor -= timedelta(days=1)

    expected = anchor - timedelta(days=1)

    while not is_session(expected, holidays):
        expected -= timedelta(days=1)

    check(
        expected <= latest <= now.date(),
        f"Unexpected market date: {latest}; "
        f"minimum required: {expected}"
    )

    due = latest_due(now, holidays)

    if d["date"] < due:
        warnings.append(
            f"KRX close overdue: "
            f"expected={due}, actual={d['date']}"
        )

    history = d["history"]
    stocks = d["stocks"]
    components = d["components"]
    dates = [x["date"] for x in history]

    # 거래일 연속성 및 중복 검사
    check(len(dates) == len(set(dates)),
          "Duplicate trading dates")
    check(dates == sorted(dates),
          "Trading dates out of order")
    check(bool(dates) and dates[-1] == d["date"],
          "History date mismatch")
    check(d["sessions"] == len(history),
          "Session count mismatch")

    if dates:
        cursor = datetime.strptime(
            dates[0], "%Y%m%d"
        ).date()
        missing = []
        known = set(dates)

        while cursor <= latest:
            key = cursor.strftime("%Y%m%d")
            if is_session(cursor, holidays) and key not in known:
                missing.append(key)
            cursor += timedelta(days=1)

        check(not missing,
              f"Missing sessions: {missing}")

    # 전체 종목 검증
    counts = Counter(s["market"] for s in stocks)

    check(d["total"] == len(stocks),
          "Stock count mismatch")
    check(len(stocks) == len({s["key"] for s in stocks}),
          "Duplicate stock codes")

    # 직전 거래일 대비 시장별 종목 수 검사
    if len(dates) >= 2:
        previous = DATA / "days" / (dates[-2] + ".csv.gz")

        if previous.exists():
            with gzip.open(
                previous, "rt", encoding="utf-8"
            ) as f:
                old = Counter(
                    r["market"] for r in csv.DictReader(f)
                )

            for market in ("KOSPI", "KOSDAQ"):
                check(
                    counts[market] >= old[market] * 0.95,
                    f"{market}: coverage dropped over 5%"
                )
        else:
            errors.append("Previous snapshot missing")

    # 공포·탐욕지수 검증
    check(d["sessions"] >= 504,
          "Insufficient trading history")
    check(len(components) == 8,
          "Expected 8 fear and greed components")

    for c in components:
        score = c["score"]
        check(
            valid_number(score) and 0 <= score <= 100,
            f"Invalid score: {c['name']}"
        )
        check(c["observations"] >= 252,
              f"Insufficient observations: {c['name']}")

    for field in ("fear", "fear_1w", "fear_1m"):
        value = d.get(field)
        check(
            valid_number(value) and 0 <= value <= 100,
            f"Invalid index: {field}"
        )

    if d["sessions"] >= 755:
        value = d.get("fear_1y_avg")
        check(
            valid_number(value) and 0 <= value <= 100,
            "Invalid one-year average"
        )

    # RS 상대강도 검증
    ranked = sum(valid_number(s.get("rs")) for s in stocks)

    check(ranked == d["ranked"],
          "RS count mismatch")
    check(ranked > 0, "No RS data")

    for s in stocks:
        rs = s.get("rs")
        if rs is not None:
            check(
                valid_number(rs) and 1 <= rs <= 99,
                f"Invalid RS: {s['key']}"
            )
    # Verify source freshness against raw observations.
    saved = sorted(
        p.name[:8]
        for p in (DATA / "days").glob("*.csv.gz")
    )

    check(
        bool(saved) and d["date"] == saved[-1],
        "Dashboard date differs from latest snapshot"
    )

    actual = build_freshness(
        dates,
        read_json(DATA / "aux.json"),
        read_json(DATA / "credit.json")
    )

    check(
        d.get("data_freshness") == actual,
        "Dashboard source freshness mismatch"
    )

    for field in ("kospi", "vkospi", "bond"):
        info = actual[field]

        check(
            info["status"] == "fresh",
            f"KRX auxiliary observation missing: {field}"
        )

        print(
            f"Source freshness: {field} "
            f"{info['status']} "
            f"observed={info['observed_date']} "
            f"lag={info['lag_sessions']}"
        )

    info = actual["credit"]

    print(
        f"Source freshness: credit "
        f"{info['status']} "
        f"observed={info['observed_date']} "
        f"lag={info['lag_sessions']}"
    )

    if info["status"] == "carried":
        warnings.append(
            f"ECOS credit spread carried forward: "
            f"{info['lag_sessions']} session(s), "
            f"observed={info['observed_date']}"
        )

    elif info["status"] != "fresh":
        errors.append(
            "ECOS credit spread missing or expired"
        )
    # Verify instrument classification by market.
    snapshot_path = (
        DATA / "days" / (d["date"] + ".csv.gz")
    )

    with gzip.open(
        snapshot_path,
        "rt",
        encoding="utf-8"
    ) as f:
        raw_rows = list(csv.DictReader(f))

    metadata_path = DATA / "metadata.json"

    metadata = (
        read_json(metadata_path)
        if metadata_path.exists() else {}
    )

    stats, class_errors, class_warnings = (
        audit_classification(
            d,
            raw_rows,
            metadata,
            classify
        )
    )

    errors.extend(class_errors)
    warnings.extend(class_warnings)

    for market, info in stats.items():
        print(
            f"Instrument audit: {market} "
            f"total={info['total']} "
            f"matched={info['matched']} "
            f"direct={info['direct']} "
            f"rule_excluded={info['rule_excluded']} "
            f"estimated={info['estimated']} "
            f"ordinary={info['ordinary']} "
            f"active_ordinary={info['active_ordinary']} "
            f"ranked={info['ranked']}"
        )

    print(
        "Instrument classification audit:",
        "FAIL" if class_errors else "PASS"
    )
    # Validate market-specific sentiment.
    sentiment_errors = audit_market_sentiment(d)
    errors.extend(sentiment_errors)

    print(
        "Market sentiment validation:",
        "FAIL" if sentiment_errors else "PASS"
    )
    # Verify legacy and multi-period RS rankings.
    rs_errors = audit_rs(d['stocks'])

    errors.extend(rs_errors)

    print(
        "Multi-period RS validation:",
        "FAIL" if rs_errors else "PASS"
    )
    # Validate reconstructed historical RS and changes.
    change_errors = audit_rs_changes(d)
    errors.extend(change_errors)

    print(
        "RS change validation:",
        "FAIL" if change_errors else "PASS"
    )

    print(
        "RS rising stocks:",
        sum(s.get('rs_rising') is True for s in d['stocks'])
    )
    # Validate relative strength line signals.
    line_errors = audit_rs_line(d)

    errors.extend(line_errors)

    print(
        "RS Line validation:",
        "FAIL" if line_errors else "PASS"
    )

    for market in ("KOSPI", "KOSDAQ"):
        rows = [
            s for s in d['stocks']
            if s['market'] == market
        ]

        print(
            "RS Line audit:", market,
            "valid=",
            sum(s.get('rs_line') is not None for s in rows),
            "new_high=",
            sum(s.get('rs_line_high_52w') is True for s in rows),
            "leading=",
            sum(s.get('rs_line_leading') is True for s in rows)
        )
    # Validate first observed listing history.
    listing_errors = audit_listing_history(d)
    errors.extend(listing_errors)

    print(
        "Listing history validation:",
        "FAIL" if listing_errors else "PASS"
    )

    for market in ("KOSPI", "KOSDAQ"):
        rows = [
            s for s in d['stocks']
            if s['market'] == market
            and s.get('new_listing_candidate') is True
        ]

        print(
            "New listing audit:", market,
            "total=", len(rows),
            "RS1M=", sum(s['rs_1m'] is not None for s in rows),
            "RS3M=", sum(s['rs_3m'] is not None for s in rows),
            "RS6M=", sum(s['rs_6m'] is not None for s in rows)
        )
    # Validate VCP V2 contraction and quality data.
    vcp_errors = audit_vcp_v2(d)

    errors.extend(vcp_errors)

    print(
        "VCP V2 validation:",
        "FAIL" if vcp_errors else "PASS"
    )

    for market in ("KOSPI", "KOSDAQ"):
        rows = [
            s for s in d['stocks']
            if s['market'] == market
        ]

        print(
            "VCP V2 audit:", market,
            "legacy=",
            sum(
                s['vcp'] is not None
                for s in rows
            ),
            "patterns=",
            sum(
                s.get('vcp_v2') is not None
                for s in rows
            ),
            "quality_pass=",
            sum(
                s['vcp_v2']['quality_pass'] is True
                for s in rows
                if s.get('vcp_v2') is not None
            )
        )
    # Recalculate VCP states from published chart data.
    state_errors = audit_vcp_state(
        d, WEB / "charts"
    )

    errors.extend(state_errors)

    print(
        "VCP state validation:",
        "FAIL" if state_errors else "PASS"
    )

    for market in ("KOSPI", "KOSDAQ"):
        rows = [
            s for s in d['stocks']
            if s['market'] == market
            and s.get('vcp_state') is not None
        ]

        print(
            "VCP state audit:", market,
            "patterns=", len(rows),
            "ready=",
            sum(
                s['vcp_state']['status']=='READY'
                for s in rows
            ),
            "retest=",
            sum(
                s['vcp_state']['status']=='RETEST'
                for s in rows
            ),
            "extended=",
            sum(
                s['vcp_state']['status']=='EXTENDED'
                for s in rows
            )
        )
    # Validate experimental VCP quality scores.
    score_errors = audit_vcp_score(d)

    errors.extend(score_errors)

    print(
        "VCP score validation:",
        "FAIL" if score_errors else "PASS"
    )

    scored = [
        s for s in d['stocks']
        if s.get('vcp_score') is not None
    ]

    if not score_errors:
        scored.sort(
            key=lambda s: s['vcp_score']['total'],
            reverse=True
        )

        print("VCP scored stocks:", len(scored))

        for s in scored[:10]:
            print(
                "VCP score top:",
                s['name'],
                s['vcp_score']['total'],
                s['vcp_state']['status']
            )
    # Validate sector classifications.
    sector_map = load_sector_mapping(
        DATA / "sectors.csv",
        d['stocks']
    )

    sector_errors = []

    for s in d['stocks']:
        expected = sector_map.get(
            s['code'], '미분류'
        )

        if s['sector'] != expected:
            sector_errors.append(
                f'Sector mismatch: {s["key"]}'
            )

    errors.extend(sector_errors)

    print(
        "Sector mapping validation:",
        "FAIL" if sector_errors else "PASS"
    )

    for market in ("KOSPI", "KOSDAQ"):
        rows = [
            s for s in d['stocks']
            if s['market'] == market
            and s['active']
            and s['kind'].startswith('보통주')
        ]

        mapped = sum(
            s['sector'] != '미분류'
            for s in rows
        )

        print(
            "Sector coverage:", market,
            mapped, "/", len(rows),
            f"{mapped/len(rows)*100:.2f}%"
            if rows else "N/A"
        )
    # Validate sector period returns and rankings.
    period_errors = audit_sector_periods(d)

    errors.extend(period_errors)

    print(
        "Sector period validation:",
        "FAIL" if period_errors else "PASS"
    )

    if not period_errors:
        for p in ('1m','3m','6m','12m'):
            ranked_sectors = [
                g for g in d['sectors']
                if g['periods'][p]['rs'] is not None
            ]

            ranked_sectors.sort(
                key=lambda g: g['periods'][p]['return_pct'],
                reverse=True
            )

            print(
                "Sector period audit:", p,
                "ranked=", len(ranked_sectors)
            )

            for g in ranked_sectors[:3]:
                print(
                    "Sector period top:", p,
                    g['sector'],
                    round(g['periods'][p]['return_pct'],2),
                    g['periods'][p]['rs']
                )
    # Validate sector RS changes and turnover metrics.
    rotation_errors = audit_sector_rotation(d)

    errors.extend(rotation_errors)

    print(
        "Sector rotation validation:",
        "FAIL" if rotation_errors else "PASS"
    )

    if not rotation_errors:

        for lag in ('5','21'):

            ranked = [
                g for g in d['sectors']
                if g['rotation'][lag]['delta']['1m'] is not None
            ]

            ranked.sort(
                key=lambda g:
                    g['rotation'][lag]['delta']['1m'],
                reverse=True
            )

            for g in ranked[:5]:

                print(
                    "Sector RS rising:",
                    lag,
                    g['sector'],
                    g['rotation'][lag]['delta']['1m']
                )

        turnover_ranked = [
            g for g in d['sectors']
            if g['turnover']['today']['share_pct'] is not None
        ]

        turnover_ranked.sort(
            key=lambda g:
                g['turnover']['today']['share_pct'],
            reverse=True
        )

        for g in turnover_ranked[:5]:

            print(
                "Sector turnover top:",
                g['sector'],
                round(
                    g['turnover']['today']['share_pct'],2
                ),
                "ratio=",
                g['turnover']['ratio_5_20'],
                "share_delta=",
                g['turnover']['share_delta_pp']
            )
    # Validate sector breadth metrics.
    breadth_errors = audit_sector_breadth(d)

    errors.extend(breadth_errors)

    print(
        "Sector breadth validation:",
        "FAIL" if breadth_errors else "PASS"
    )

    if not breadth_errors:

        for metric in (
            'price_high_52w',
            'rs_line_high_52w',
            'rs90',
            'rs80',
            'above_ma50',
            'above_ma200'
        ):
            leaders = [
                g for g in d['sectors']

                if g['breadth']['metrics'][
                    metric
                ]['pct'] is not None
            ]

            leaders.sort(
                key=lambda g: g['breadth']['metrics'][
                    metric
                ]['pct'],
                reverse=True
            )

            for g in leaders[:5]:

                print(
                    "Sector breadth top:",
                    metric,
                    g['sector'],
                    g['breadth']['metrics'][
                        metric
                    ]['pct']
                )
    # STEP 8-E-2: Validate historical breadth changes.
    breadth_change_errors = audit_breadth_changes(d)

    errors.extend(breadth_change_errors)

    print(
        "Sector breadth change validation:",
        "FAIL" if breadth_change_errors else "PASS"
    )

    if not breadth_change_errors:

        for lag in ('5', '21'):

            for metric in (
                'price_high_52w',
                'rs_line_high_52w',
                'rs90',
                'rs80',
                'above_ma50',
                'above_ma200'
            ):

                comparable = [
                    g for g in d['sectors']

                    if g['breadth_changes'][lag][
                        'delta_pp'
                    ][metric] is not None
                ]

                comparable.sort(
                    key=lambda g: g[
                        'breadth_changes'
                    ][lag]['delta_pp'][metric],
                    reverse=True
                )

                print(
                    "Sector breadth change audit:",
                    lag,
                    metric,
                    "comparable=",
                    len(comparable)
                )

                for g in comparable[:5]:

                    x = g['breadth_changes'][lag]

                    print(
                        "Sector breadth rising:",
                        lag,
                        metric,
                        g['sector'],
                        "prior=",
                        x['prior']['metrics'][
                            metric
                        ]['pct'],
                        "current=",
                        g['breadth']['metrics'][
                            metric
                        ]['pct'],
                        "delta_pp=",
                        x['delta_pp'][metric]
                    )

                for g in reversed(comparable[-3:]):

                    change = g['breadth_changes'][
                        lag
                    ]['delta_pp'][metric]

                    if change < 0:
                        print(
                            "Sector breadth falling:",
                            lag,
                            metric,
                            g['sector'],
                            "delta_pp=",
                            change
                        )
    # STEP 8-F-5: Validate integrated theme data.

    try:

        from theme_dashboard import (
            validate_dashboard_themes
        )

        validate_dashboard_themes(d)

        print(
            'Integrated theme dashboard validation:',
            'PASS'
        )

    except Exception as e:

        errors.append(
            'Theme dashboard validation failed: '
            + str(e)
        )

        print(
            'Integrated theme dashboard validation:',
            'FAIL'
        )
    # GitHub Actions 검증 결과
    lines = [
        "## Dashboard validation",
        f"- Market date: {d['date']}",
        f"- Sessions: {d['sessions']}",
        f"- Stocks: {d['total']}",
        f"- RS ranked: {ranked}",
        f"- Fear and Greed: {d.get('fear')}",
        f"- One-year average: {d.get('fear_1y_avg')}",
    ]

    for message in warnings:
        print(f"::warning::{message}")
        lines.append(f"- WARNING: {message}")

    for message in errors:
        print(f"::error::{message}")
        lines.append(f"- ERROR: {message}")

    status = "FAIL" if errors else "PASS"
    lines.append(f"- Result: {status}")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    print("\n".join(lines))

    if errors:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
