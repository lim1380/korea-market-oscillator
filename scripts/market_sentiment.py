"""Market-specific internal sentiment; not the original 8-factor index."""
import pandas as pd


def build_market_sentiment(close, returns, value, percentile, nullable):
    result = {}
    for market in ("KOSPI", "KOSDAQ"):
        cols = [k for k in close.columns if k.startswith(market + ":")]
        c = close[cols]
        r = returns[cols]
        v = value[cols]
        active = c.notna() & v.gt(0)
        traded = active & r.notna()
        r = r.where(traded)

        def ratio(a, b):
            return 100 * a / b.replace(0, float("nan"))

        high = c.shift(1).rolling(252, min_periods=252).max()
        low = c.shift(1).rolling(252, min_periods=252).min()
        valid = active & high.notna() & low.notna()
        strength = ratio(
            ((c > high) & valid).sum(axis=1)
            - ((c < low) & valid).sum(axis=1), valid.sum(axis=1)
        )

        breadth = []
        for w in (20, 60):
            ma = c.rolling(w, min_periods=w).mean()
            valid = active & ma.notna()
            breadth.append(ratio(((c > ma) & valid).sum(axis=1),
                                 valid.sum(axis=1)))

        up = v.where(r > 0).sum(axis=1)
        down = v.where(r < 0).sum(axis=1)
        ad = ratio((r > 0).sum(axis=1) - (r < 0).sum(axis=1),
                   r.notna().sum(axis=1))
        volatility = -r.mean(axis=1).rolling(20, min_periods=20).std() * 100
        raw = pd.DataFrame({
            "52주 종가 신고가·신저가 강도": strength,
            "시장 확산도(20·60일)": (breadth[0] + breadth[1]) / 2,
            "상승 거래대금 비율": ratio(up, up + down),
            "20일 상승·하락 확산": ad.rolling(20, min_periods=20).mean(),
            "20일 실현변동성(동일가중 수익률)": volatility,
        })
        scores = raw.apply(percentile)
        sentiment = scores.mean(axis=1).where(scores.notna().sum(axis=1) == 5)
        recent = sentiment.iloc[-252:]
        result[market] = {
            "score": nullable(sentiment.iloc[-1], 1),
            "week": nullable(sentiment.iloc[-6], 1) if len(sentiment) >= 6 else None,
            "month": nullable(sentiment.iloc[-22], 1) if len(sentiment) >= 22 else None,
            "year_avg": nullable(recent.mean(), 1) if recent.notna().sum() == 252 else None,
            "components": [
                {"name": name, "score": nullable(scores[name].iloc[-1], 1),
                 "observations": int(raw[name].iloc[-252:].notna().sum())}
                for name in raw
            ],
            "history": [{"date": str(d), "score": nullable(s, 1)}
                        for d, s in sentiment.items()],
        }
        print("Market sentiment:", market,
              "score", result[market]["score"],
              "year avg", result[market]["year_avg"],
              "components", int(scores.iloc[-1].notna().sum()), "/5",
              flush=True)
        if result[market]["score"] is None or result[market]["year_avg"] is None:
            print(f"::warning::{market} internal sentiment history incomplete", flush=True)
    return result
