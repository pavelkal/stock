import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

US_UNIVERSE = [
    ("NVDA", "NVIDIA Corp."),
    ("AVGO", "Broadcom Inc."),
    ("META", "Meta Platforms Inc."),
    ("AMZN", "Amazon.com Inc."),
    ("MSFT", "Microsoft Corp."),
    ("GOOGL", "Alphabet Inc."),
    ("PLTR", "Palantir Technologies"),
    ("APP", "AppLovin Corp."),
    ("CRWD", "CrowdStrike Holdings"),
    ("ARM", "Arm Holdings"),
    ("COIN", "Coinbase Global"),
    ("TSLA", "Tesla Inc."),
]

TASE_UNIVERSE = [
    ("NICE.TA", "נייס"),
    ("TEVA.TA", "טבע"),
    ("ESLT.TA", "אלביט מערכות"),
    ("POLI.TA", "בנק הפועלים"),
    ("LUMI.TA", "בנק לאומי"),
    ("MZTF.TA", "מזרחי טפחות"),
]


def fetch_bars(symbol, api_key, outputsize=90):
    encoded_sym = urllib.parse.quote(symbol)
    url = (
        f"https://api.twelvedata.com/time_series"
        f"?symbol={encoded_sym}&interval=1day&outputsize={outputsize}&apikey={api_key}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "StagedScanner/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if data.get("status") == "error":
        raise RuntimeError(f"TwelveData API error for {symbol}: {data.get('message', 'unknown error')}")

    vals = data.get("values") or []
    bars = []
    for v in reversed(vals):
        bars.append({
            "date": v["datetime"],
            "open": float(v["open"]),
            "high": float(v["high"]),
            "low": float(v["low"]),
            "close": float(v["close"]),
            "volume": float(v.get("volume") or 1.0),
        })
    return bars


def sma(values, period):
    if len(values) < period:
        return sum(values) / max(len(values), 1)
    return sum(values[-period:]) / period


def ema_series(values, period):
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for val in values[1:]:
        out.append(val * k + out[-1] * (1.0 - k))
    return out


def compute_rsi(closes, period=14):
    if len(closes) <= period:
        return 50.0
    gains = []
    losses = []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def compute_macd(closes):
    ema12 = ema_series(closes, 12)
    ema26 = ema_series(closes, 26)
    macd_line = [a - b for a, b in zip(ema12, ema26)]
    signal_line = ema_series(macd_line, 9)
    hist = macd_line[-1] - signal_line[-1]
    return macd_line[-1], signal_line[-1], hist


def compute_bollinger(closes, period=20, num_std=2.0):
    window = closes[-period:] if len(closes) >= period else closes
    mid = sum(window) / len(window)
    variance = sum((x - mid) ** 2 for x in window) / len(window)
    std = math.sqrt(variance)
    upper = mid + num_std * std
    lower = mid - num_std * std
    return lower, mid, upper


def compute_atr(bars, period=14):
    if len(bars) < 2:
        return 0.0
    trs = []
    for i in range(1, len(bars)):
        h = bars[i]["high"]
        l = bars[i]["low"]
        pc = bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < period:
        return sum(trs) / len(trs)
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def compute_adx(bars, period=14):
    if len(bars) < period + 2:
        return 20.0, True
    plus_dm = []
    minus_dm = []
    trs = []
    for i in range(1, len(bars)):
        up_move = bars[i]["high"] - bars[i - 1]["high"]
        down_move = bars[i - 1]["low"] - bars[i]["low"]
        plus_dm.append(up_move if (up_move > down_move and up_move > 0) else 0.0)
        minus_dm.append(down_move if (down_move > up_move and down_move > 0) else 0.0)
        h = bars[i]["high"]
        l = bars[i]["low"]
        pc = bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))

    dx_vals = []
    for end in range(period, len(trs) + 1):
        tr_sum = sum(trs[end - period:end]) or 1e-9
        p_di = 100.0 * (sum(plus_dm[end - period:end]) / tr_sum)
        m_di = 100.0 * (sum(minus_dm[end - period:end]) / tr_sum)
        denom = (p_di + m_di) or 1e-9
        dx_vals.append(100.0 * abs(p_di - m_di) / denom)

    adx = sum(dx_vals[-period:]) / max(len(dx_vals[-period:]), 1)
    last_tr = sum(trs[-period:]) or 1e-9
    last_p_di = 100.0 * (sum(plus_dm[-period:]) / last_tr)
    last_m_di = 100.0 * (sum(minus_dm[-period:]) / last_tr)
    return adx, (last_p_di >= last_m_di)


def compute_stochastic(bars, k_period=14):
    window = bars[-k_period:] if len(bars) >= k_period else bars
    lowest_low = min(b["low"] for b in window)
    highest_high = max(b["high"] for b in window)
    denom = highest_high - lowest_low
    if denom <= 0:
        return 50.0
    return 100.0 * (bars[-1]["close"] - lowest_low) / denom


def compute_williams_r(bars, period=14):
    window = bars[-period:] if len(bars) >= period else bars
    lowest_low = min(b["low"] for b in window)
    highest_high = max(b["high"] for b in window)
    denom = highest_high - lowest_low
    if denom <= 0:
        return -50.0
    return -100.0 * (highest_high - bars[-1]["close"]) / denom


def compute_cci(bars, period=20):
    window = bars[-period:] if len(bars) >= period else bars
    tps = [(b["high"] + b["low"] + b["close"]) / 3.0 for b in window]
    mean_tp = sum(tps) / len(tps)
    mean_dev = sum(abs(x - mean_tp) for x in tps) / len(tps)
    if mean_dev <= 0:
        return 0.0
    return (tps[-1] - mean_tp) / (0.015 * mean_dev)


def compute_mfi(bars, period=14):
    if len(bars) <= period:
        return 50.0
    pos_flow = 0.0
    neg_flow = 0.0
    for i in range(len(bars) - period, len(bars)):
        tp = (bars[i]["high"] + bars[i]["low"] + bars[i]["close"]) / 3.0
        prev_tp = (bars[i - 1]["high"] + bars[i - 1]["low"] + bars[i - 1]["close"]) / 3.0
        raw_mf = tp * bars[i]["volume"]
        if tp >= prev_tp:
            pos_flow += raw_mf
        else:
            neg_flow += raw_mf
    if neg_flow == 0:
        return 100.0
    mfr = pos_flow / neg_flow
    return 100.0 - (100.0 / (1.0 + mfr))


def compute_cmf(bars, period=20):
    window = bars[-period:] if len(bars) >= period else bars
    mfv_sum = 0.0
    vol_sum = 0.0
    for b in window:
        hl = b["high"] - b["low"]
        mult = ((b["close"] - b["low"]) - (b["high"] - b["close"])) / hl if hl > 0 else 0.0
        mfv_sum += mult * b["volume"]
        vol_sum += b["volume"]
    return mfv_sum / vol_sum if vol_sum > 0 else 0.0


def fmt_num(val, is_tase):
    if is_tase:
        return f"{val:,.0f}" if val >= 100 else f"{val:,.2f}"
    return f"{val:,.2f}"


def evaluate_stock(symbol, name, market, bars):
    closes = [b["close"] for b in bars]
    volumes = [b["volume"] for b in bars]
    last = bars[-1]
    close = last["close"]
    is_tase = market == "TASE"

    # 1. EMA (20)
    ema20 = ema_series(closes, 20)[-1]
    ema_bull = close > ema20

    # 2. SMA (50)
    sma50 = sma(closes, 50)
    sma_bull = close > sma50

    # 3. RSI (14)
    rsi = compute_rsi(closes, 14)
    rsi_bull = 45.0 <= rsi <= 72.0

    # 4. MACD (12, 26, 9)
    macd_val, macd_sig, macd_hist = compute_macd(closes)
    macd_bull = macd_val > macd_sig and macd_hist > 0

    # 5. Bollinger Bands (20, 2)
    bb_low, bb_mid, bb_up = compute_bollinger(closes, 20, 2.0)
    bb_bull = bb_mid <= close <= bb_up * 1.01
    bb_pos = "Upper-Mid" if close >= bb_mid else "Lower-Half"

    # 6. VWAP (20-day rolling typical price volume weighted)
    vwap_win = bars[-20:] if len(bars) >= 20 else bars
    tp_vol = sum(((b["high"] + b["low"] + b["close"]) / 3.0) * b["volume"] for b in vwap_win)
    tot_vol = sum(b["volume"] for b in vwap_win) or 1.0
    vwap20 = tp_vol / tot_vol
    vwap_bull = close >= vwap20

    # 7. Supertrend (ATR 10, mult 3.0)
    atr10 = compute_atr(bars[-25:], 10)
    hl2 = (last["high"] + last["low"]) / 2.0
    st_lower = hl2 - 3.0 * atr10
    st_upper = hl2 + 3.0 * atr10
    st_bull = close > st_lower and close > ema20

    # 8. ADX (14)
    adx, plus_gt_minus = compute_adx(bars, 14)
    adx_bull = adx >= 20.0 and plus_gt_minus

    # 9. ATR (14) - Volatility suitability for 5% target
    atr14 = compute_atr(bars, 14)
    atr_pct = (atr14 / close * 100.0) if close > 0 else 0.0
    atr_bull = 1.2 <= atr_pct <= 6.5

    # 10. Stochastic Oscillator (14)
    stoch_k = compute_stochastic(bars, 14)
    stoch_bull = 35.0 <= stoch_k <= 80.0

    # 11. Ichimoku Cloud (Tenkan 9, Kijun 26, Span A/B)
    w9 = bars[-9:] if len(bars) >= 9 else bars
    w26 = bars[-26:] if len(bars) >= 26 else bars
    w52 = bars[-52:] if len(bars) >= 52 else bars
    tenkan = (max(b["high"] for b in w9) + min(b["low"] for b in w9)) / 2.0
    kijun = (max(b["high"] for b in w26) + min(b["low"] for b in w26)) / 2.0
    span_a = (tenkan + kijun) / 2.0
    span_b = (max(b["high"] for b in w52) + min(b["low"] for b in w52)) / 2.0
    cloud_top = max(span_a, span_b)
    ichi_bull = close > cloud_top and tenkan >= kijun

    # 12. OBV (10-day slope)
    obv = [0.0]
    for i in range(1, len(bars)):
        if bars[i]["close"] > bars[i - 1]["close"]:
            obv.append(obv[-1] + bars[i]["volume"])
        elif bars[i]["close"] < bars[i - 1]["close"]:
            obv.append(obv[-1] - bars[i]["volume"])
        else:
            obv.append(obv[-1])
    obv_ref = obv[-10] if len(obv) >= 10 else obv[0]
    obv_bull = obv[-1] > obv_ref

    # 13. Volume Ratio (vs 20-day avg)
    avg_vol20 = sma(volumes[:-1], 20) if len(volumes) > 1 else volumes[-1]
    vol_ratio = (last["volume"] / avg_vol20) if avg_vol20 > 0 else 1.0
    vol_bull = vol_ratio >= 1.05 and last["close"] >= last["open"]

    # 14. MFI (14)
    mfi = compute_mfi(bars, 14)
    mfi_bull = 45.0 <= mfi <= 78.0

    # 15. CCI (20)
    cci = compute_cci(bars, 20)
    cci_bull = 0.0 <= cci <= 180.0

    # 16. Williams %R (14)
    will_r = compute_williams_r(bars, 14)
    will_bull = -65.0 <= will_r <= -15.0

    # 17. ROC (12-day Rate of Change)
    roc_base = closes[-13] if len(closes) >= 13 else closes[0]
    roc = ((close - roc_base) / roc_base * 100.0) if roc_base > 0 else 0.0
    roc_bull = roc > 0.0

    # 18. Donchian Channels (20)
    don_win = bars[-21:-1] if len(bars) >= 21 else bars[:-1]
    don_high = max(b["high"] for b in don_win) if don_win else last["high"]
    don_low = min(b["low"] for b in don_win) if don_win else last["low"]
    don_mid = (don_high + don_low) / 2.0
    don_bull = close >= don_mid
    don_label = "Breakout" if close >= don_high else ("Mid-Upper" if don_bull else "Lower")

    # 19. Keltner Channels (EMA 20 +/- 1.5 * ATR 14)
    kc_upper = ema20 + 1.5 * atr14
    kc_bull = close >= ema20
    kc_label = "Upper Band" if close >= kc_upper * 0.99 else ("Mid-Upper" if kc_bull else "Below EMA")

    # 20. CMF (20)
    cmf = compute_cmf(bars, 20)
    cmf_bull = cmf >= 0.05

    indicators_20 = {
        "EMA": {"signal": "BUY" if ema_bull else "SELL", "value": fmt_num(ema20, is_tase), "bull": ema_bull},
        "SMA": {"signal": "BUY" if sma_bull else "SELL", "value": fmt_num(sma50, is_tase), "bull": sma_bull},
        "RSI": {"signal": "BUY" if rsi_bull else ("SELL" if rsi > 75 or rsi < 35 else "NEUTRAL"), "value": f"{rsi:.1f}", "bull": rsi_bull},
        "MACD": {"signal": "BUY" if macd_bull else "SELL", "value": f"{macd_hist:+.2f}", "bull": macd_bull},
        "Bollinger Bands": {"signal": "BUY" if bb_bull else "NEUTRAL", "value": bb_pos, "bull": bb_bull},
        "VWAP": {"signal": "BUY" if vwap_bull else "SELL", "value": fmt_num(vwap20, is_tase), "bull": vwap_bull},
        "Supertrend": {"signal": "BUY" if st_bull else "SELL", "value": "Bullish" if st_bull else "Bearish", "bull": st_bull},
        "ADX": {"signal": "BUY" if adx_bull else "NEUTRAL", "value": f"{adx:.1f}", "bull": adx_bull},
        "ATR": {"signal": "PASS" if atr_bull else "NEUTRAL", "value": f"{atr_pct:.1f}%", "bull": atr_bull},
        "Stochastic Oscillator": {"signal": "BUY" if stoch_bull else "NEUTRAL", "value": f"{stoch_k:.1f}", "bull": stoch_bull},
        "Ichimoku Cloud": {"signal": "BUY" if ichi_bull else "SELL", "value": "Above Cloud" if ichi_bull else "In/Below", "bull": ichi_bull},
        "OBV": {"signal": "BUY" if obv_bull else "SELL", "value": "Rising" if obv_bull else "Falling", "bull": obv_bull},
        "Volume": {"signal": "BUY" if vol_bull else "NEUTRAL", "value": f"{vol_ratio:.2f}x Avg", "bull": vol_bull},
        "MFI": {"signal": "BUY" if mfi_bull else "NEUTRAL", "value": f"{mfi:.1f}", "bull": mfi_bull},
        "CCI": {"signal": "BUY" if cci_bull else "NEUTRAL", "value": f"{cci:+.1f}", "bull": cci_bull},
        "Williams %R": {"signal": "BUY" if will_bull else "NEUTRAL", "value": f"{will_r:.1f}", "bull": will_bull},
        "ROC": {"signal": "BUY" if roc_bull else "SELL", "value": f"{roc:+.1f}%", "bull": roc_bull},
        "Donchian Channels": {"signal": "BUY" if don_bull else "NEUTRAL", "value": don_label, "bull": don_bull},
        "Keltner Channels": {"signal": "BUY" if kc_bull else "NEUTRAL", "value": kc_label, "bull": kc_bull},
        "CMF": {"signal": "BUY" if cmf_bull else "NEUTRAL", "value": f"{cmf:+.2f}", "bull": cmf_bull},
    }

    bull_count = sum(1 for item in indicators_20.values() if item["bull"])

    # Weighted Score (0-100): Trend 40%, Momentum 25%, Volume 20%, Volatility/Structure 15%
    trend_keys = ["EMA", "SMA", "MACD", "Supertrend", "ADX", "Ichimoku Cloud"]
    mom_keys = ["RSI", "Stochastic Oscillator", "CCI", "Williams %R", "ROC"]
    vol_keys = ["VWAP", "OBV", "Volume", "MFI", "CMF"]
    struct_keys = ["ATR", "Bollinger Bands", "Donchian Channels", "Keltner Channels"]

    trend_score = sum(1 for k in trend_keys if indicators_20[k]["bull"]) / len(trend_keys) * 40.0
    mom_score = sum(1 for k in mom_keys if indicators_20[k]["bull"]) / len(mom_keys) * 25.0
    vol_score = sum(1 for k in vol_keys if indicators_20[k]["bull"]) / len(vol_keys) * 20.0
    struct_score = sum(1 for k in struct_keys if indicators_20[k]["bull"]) / len(struct_keys) * 15.0
    score = round(trend_score + mom_score + vol_score + struct_score)

    entry = round(close, 2)
    target = round(entry * 1.05, 2)
    stop_dist = max(atr14 * 1.25, entry * 0.018)
    stop_dist = min(stop_dist, entry * 0.045)
    stop = round(entry - stop_dist, 2)

    status = "PASS" if (bull_count >= 12 and score >= 65 and atr_bull) else "WATCH"

    return {
        "symbol": symbol,
        "ticker": symbol,
        "name": name,
        "market": market,
        "status": status,
        "price": entry,
        "entry": entry,
        "target": target,
        "stop": stop,
        "atr_pct": round(atr_pct, 2),
        "score": score,
        "bull_count": bull_count,
        "indicators_20": indicators_20,
    }


def main():
    api_key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    existing_picks = []
    if os.path.exists("scanner_data.json"):
        try:
            with open("scanner_data.json", "r", encoding="utf-8") as f:
                old_data = json.load(f)
                existing_picks = old_data.get("picks", [])
        except Exception as exc:
            print(f"[WARN] Could not read existing scanner_data.json: {exc}")

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "updated_at": now_iso,
        "generated_at": now_iso,
        "target_pct": 5.0,
        "indicators_count": 20,
        "mode": "staged_us_tase_live" if api_key else "staged_us_tase_fallback",
        "picks": existing_picks,
    }

    if not api_key:
        print("[WARN] TWELVEDATA_API_KEY is missing; keeping existing scanner_data.json.")
        with open("scanner_data.json", "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return

    universe = [(s, n, "US") for s, n in US_UNIVERSE] + [(s, n, "TASE") for s, n in TASE_UNIVERSE]
    evaluated = []
    errors = []

    for idx, (sym, name, market) in enumerate(universe):
        try:
            bars = fetch_bars(sym, api_key, outputsize=90)
            if len(bars) >= 30:
                pick = evaluate_stock(sym, name, market, bars)
                evaluated.append(pick)
                print(f"[OK] {sym} ({market}): price={pick['entry']}, bull={pick['bull_count']}/20, score={pick['score']}, status={pick['status']}")
            else:
                print(f"[SKIP] {sym}: insufficient bars ({len(bars)})")
        except Exception as exc:
            errors.append(f"{sym}: {exc}")
            print(f"[ERR] {sym}: {exc}")

        if idx < len(universe) - 1:
            time.sleep(8.2)

    if evaluated:
        evaluated.sort(key=lambda x: (x["status"] == "PASS", x["bull_count"], x["score"]), reverse=True)
        payload["picks"] = evaluated
        payload["live_updated_count"] = len(evaluated)
    else:
        print("[WARN] No symbols evaluated successfully; retaining previous picks.")
        payload["live_updated_count"] = 0

    if errors:
        payload["scan_warnings"] = errors[:10]

    with open("scanner_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[DONE] Saved scanner_data.json with {len(payload['picks'])} picks.")


if __name__ == "__main__":
    main()
