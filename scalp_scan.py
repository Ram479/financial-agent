"""Quick M1/M5/M15 scalping scanner for all symbols."""

import MetaTrader5 as mt5
import pandas as pd
import pandas_ta as ta

if not mt5.initialize():
    print("FAILED to connect to MT5")
    exit(1)

symbols = ["XAGUSD", "XAUUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL"]
timeframes = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
}

for sym in symbols:
    print(f"\n{'='*70}")
    print(f"  {sym} -- SHORT-TERM SCALPING ANALYSIS (M1/M5/M15)")
    print(f"{'='*70}")

    tf_biases = {}
    tf_details = {}

    for tf_name, tf_val in timeframes.items():
        rates = mt5.copy_rates_from_pos(sym, tf_val, 0, 200)
        if rates is None or len(rates) == 0:
            print(f"  [{tf_name}] No data")
            continue

        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s")

        df["ema_9"] = ta.ema(df["close"], length=9)
        df["ema_21"] = ta.ema(df["close"], length=21)
        df["ema_50"] = ta.ema(df["close"], length=50)
        df["rsi"] = ta.rsi(df["close"], length=14)

        macd_df = ta.macd(df["close"], fast=12, slow=26, signal=9)
        if macd_df is not None:
            hist_cols = [c for c in macd_df.columns if c.startswith("MACDh")]
            if hist_cols:
                df["macd_hist"] = macd_df[hist_cols[0]]

        bb_df = ta.bbands(df["close"], length=20, std=2)
        if bb_df is not None:
            bbl = [c for c in bb_df.columns if c.startswith("BBL")]
            bbu = [c for c in bb_df.columns if c.startswith("BBU")]
            if bbl:
                df["bb_lower"] = bb_df[bbl[0]]
            if bbu:
                df["bb_upper"] = bb_df[bbu[0]]

        df["atr"] = ta.atr(df["high"], df["low"], df["close"], length=14)

        last = df.iloc[-1]
        prev = df.iloc[-2]

        close = float(last["close"])
        ema9 = float(last["ema_9"]) if pd.notna(last.get("ema_9")) else 0
        ema21 = float(last["ema_21"]) if pd.notna(last.get("ema_21")) else 0
        ema50 = float(last["ema_50"]) if pd.notna(last.get("ema_50")) else 0
        rsi = float(last["rsi"]) if pd.notna(last.get("rsi")) else 50
        macd_h = float(last.get("macd_hist", 0)) if pd.notna(last.get("macd_hist")) else 0
        macd_h_prev = float(prev.get("macd_hist", 0)) if pd.notna(prev.get("macd_hist")) else 0
        atr_val = float(last.get("atr", 0)) if pd.notna(last.get("atr")) else 0
        bb_lo = float(last.get("bb_lower", 0)) if pd.notna(last.get("bb_lower")) else 0
        bb_hi = float(last.get("bb_upper", 0)) if pd.notna(last.get("bb_upper")) else 0

        # Score
        score = 0

        # EMA alignment
        if ema9 > ema21 > ema50:
            score += 2
        elif ema9 < ema21 < ema50:
            score -= 2
        elif ema9 > ema21:
            score += 1
        elif ema9 < ema21:
            score -= 1

        # Price vs EMAs
        if close > ema9 > ema21:
            score += 1
        elif close < ema9 < ema21:
            score -= 1

        # RSI
        if rsi < 30:
            score += 2
        elif rsi < 40:
            score += 1
        elif rsi > 70:
            score -= 2
        elif rsi > 60:
            score -= 1

        # MACD histogram
        if macd_h > 0 and macd_h > macd_h_prev:
            score += 2
        elif macd_h > 0:
            score += 1
        elif macd_h < 0 and macd_h < macd_h_prev:
            score -= 2
        elif macd_h < 0:
            score -= 1

        # BB position
        if bb_hi > bb_lo and (bb_hi - bb_lo) > 0:
            bb_pos = (close - bb_lo) / (bb_hi - bb_lo)
            if bb_pos < 0.15:
                score += 1
            elif bb_pos > 0.85:
                score -= 1

        # MACD crossover
        if macd_h > 0 and macd_h_prev <= 0:
            score += 1
        elif macd_h < 0 and macd_h_prev >= 0:
            score -= 1

        if score >= 3:
            bias = "STRONG BUY"
        elif score >= 1:
            bias = "BUY"
        elif score <= -3:
            bias = "STRONG SELL"
        elif score <= -1:
            bias = "SELL"
        else:
            bias = "NEUTRAL"

        tf_biases[tf_name] = score
        tf_details[tf_name] = {
            "close": close, "ema9": ema9, "ema21": ema21, "ema50": ema50,
            "rsi": rsi, "macd_h": macd_h, "atr": atr_val,
            "bb_lo": bb_lo, "bb_hi": bb_hi, "score": score, "bias": bias,
        }

        # Price position
        if close > ema9:
            pos = "Above EMA9"
        elif close > ema21:
            pos = "Between EMA9 & EMA21"
        elif close > ema50:
            pos = "Between EMA21 & EMA50"
        else:
            pos = "Below EMA50"

        # MACD trend
        if macd_h > 0 and macd_h > macd_h_prev:
            macd_str = "Bullish & Rising"
        elif macd_h > 0:
            macd_str = "Bullish & Fading"
        elif macd_h < 0 and macd_h < macd_h_prev:
            macd_str = "Bearish & Falling"
        elif macd_h < 0:
            macd_str = "Bearish & Recovering"
        else:
            macd_str = "Flat"

        d = 5 if "XAG" in sym else (2 if "XAU" in sym or "BTC" in sym or "ETH" in sym or "OIL" in sym else 2)

        print(f"  [{tf_name}] {bias} (score: {score:+d})")
        print(f"    Close: {close:.{d}f}  |  RSI: {rsi:.1f}  |  ATR: {atr_val:.{d}f}")
        print(f"    EMA9: {ema9:.{d}f}  EMA21: {ema21:.{d}f}  EMA50: {ema50:.{d}f}")
        print(f"    Price Position: {pos}")
        print(f"    MACD Hist: {macd_str} ({macd_h:.{d}f})")
        print(f"    BB: [{bb_lo:.{d}f} -- {bb_hi:.{d}f}]")

    # Combined
    total = sum(tf_biases.values())
    ref = tf_details.get("M5") or tf_details.get("M15") or tf_details.get("M1") or {}
    close = ref.get("close", 0)
    atr_val = ref.get("atr", 0)

    if total >= 6:
        verdict = "STRONG BUY"
    elif total >= 2:
        verdict = "BUY"
    elif total <= -6:
        verdict = "STRONG SELL"
    elif total <= -2:
        verdict = "SELL"
    else:
        verdict = "NEUTRAL (NO TRADE)"

    # Check alignment
    biases_list = list(tf_biases.values())
    all_bullish = all(b >= 1 for b in biases_list)
    all_bearish = all(b <= -1 for b in biases_list)
    aligned = all_bullish or all_bearish
    align_str = "ALL ALIGNED" if aligned else "MIXED"

    print(f"\n  >>> COMBINED VERDICT: {verdict} (total: {total:+d}) [{align_str}]")

    d = 5 if "XAG" in sym else 2

    if "BUY" in verdict and close and atr_val:
        sl = close - (2.0 * atr_val)
        tp1 = close + (2.0 * atr_val)
        tp2 = close + (4.0 * atr_val)
        rr = abs(tp1 - close) / abs(close - sl) if abs(close - sl) > 0 else 0
        print(f"    Entry: {close:.{d}f}")
        print(f"    SL:    {sl:.{d}f} (2x ATR)")
        print(f"    TP1:   {tp1:.{d}f} (2x ATR, R:R 1:{rr:.1f})")
        print(f"    TP2:   {tp2:.{d}f} (4x ATR)")
    elif "SELL" in verdict and close and atr_val:
        sl = close + (2.0 * atr_val)
        tp1 = close - (2.0 * atr_val)
        tp2 = close - (4.0 * atr_val)
        rr = abs(close - tp1) / abs(sl - close) if abs(sl - close) > 0 else 0
        print(f"    Entry: {close:.{d}f}")
        print(f"    SL:    {sl:.{d}f} (2x ATR)")
        print(f"    TP1:   {tp1:.{d}f} (2x ATR, R:R 1:{rr:.1f})")
        print(f"    TP2:   {tp2:.{d}f} (4x ATR)")
    else:
        print(f"    No clear entry -- wait for alignment across all 3 timeframes")

mt5.shutdown()
print(f"\n{'='*70}")
print("  SCAN COMPLETE")
print(f"{'='*70}")
