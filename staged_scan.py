import json
import os
import time
import urllib.request
from datetime import datetime, timezone

US_UNIVERSE = ["NVDA", "AVGO", "META", "AMZN", "MSFT", "GOOGL", "PLTR", "APP", "CRWD", "ARM", "COIN", "TSLA"]
TASE_UNIVERSE = ["NICE.TA", "TEVA.TA", "ESLT.TA", "POLI.TA", "LUMI.TA", "MZTF.TA"]

def fetch_bars(symbol, api_key):
    url = f"https://api.twelvedata.com/time_series?symbol={symbol}&interval=1day&outputsize=60&apikey={api_key}"
    with urllib.request.urlopen(url, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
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

def main():
    api_key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    if os.path.exists("scanner_data.json"):
        with open("scanner_data.json", "r", encoding="utf-8") as f:
            payload = json.load(f)
    else:
        payload = {"picks": []}

    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    payload["mode"] = "staged_us_tase_live" if api_key else "staged_us_tase_fallback"

    # Keep existing structure if API key is absent or rate-limited
    if api_key:
        updated = 0
        for pick in payload.get("picks", []):
            sym = pick["ticker"]
            if sym not in US_UNIVERSE and sym not in TASE_UNIVERSE:
                continue
            try:
                bars = fetch_bars(sym, api_key)
                if len(bars) >= 20:
                    last_close = bars[-1]["close"]
                    pick["price"] = round(last_close, 2)
                    updated += 1
                time.sleep(8) # Respect free-tier pacing
            except Exception:
                continue
        payload["live_updated_count"] = updated

    with open("scanner_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
