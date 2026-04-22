"""Live M1/M5/M15/M30 signal scanner for XAGUSD & XAUUSD.

Refreshes every 10 minutes. Press Ctrl+C to stop.
"""

import time
import sys
from datetime import datetime

import MetaTrader5 as mt5
import pandas as pd
import pandas_ta as ta


SYMBOLS = ["XAGUSD", "XAUUSD"]
INTERVAL_SECONDS = 600  # 10 minutes
CANDLE_COUNT = 300


def get_timeframes():
    return {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
    }


def analyze_tf(sym, tf_name, tf_val, d):
    """Analyze a single timeframe. Returns (score, details_dict, output_lines)."""
    lines = []
    rates = mt5.copy_rates_from_pos(sym, tf_val, 0, CANDLE_COUNT)
    if rates is None or len(rates) == 0:
        lines.append(f"  [{tf_name}] No data")
        return 0, {}, lines

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")

    # Indicators
    df["ema_9"] = ta.ema(df["close"], length=9)
    df["ema_21"] = ta.ema(df["close"], length=21)
    df["ema_50"] = ta.ema(df["close"], length=50)
    df["sma_200"] = ta.sma(df["close"], length=200)
    df["rsi"] = ta.rsi(df["close"], length=14)

    macd_df = ta.macd(df["close"], fast=12, slow=26, signal=9)
    if macd_df is not None:
        for prefix, col_name in [("MACDh", "macd_hist"), ("MACD_", "macd_line"), ("MACDs", "macd_signal")]:
            cols = [c for c in macd_df.columns if c.startswith(prefix)]
            if not cols and prefix == "MACD_":
                cols = [c for c in macd_df.columns if c == "MACD"]
            if cols:
                df[col_name] = macd_df[cols[0]]

    bb_df = ta.bbands(df["close"], length=20, std=2)
    if bb_df is not None:
        for prefix, col_name in [("BBL", "bb_lower"), ("BBU", "bb_upper"), ("BBM", "bb_mid")]:
            cols = [c for c in bb_df.columns if c.startswith(prefix)]
            if cols:
                df[col_name] = bb_df[cols[0]]

    df["atr"] = ta.atr(df["high"], df["low"], df["close"], length=14)

    stoch = ta.stochrsi(df["close"], length=14, rsi_length=14, k=3, d=3)
    if stoch is not None:
        k_cols = [c for c in stoch.columns if "K" in c.upper() or "k" in c]
        d_cols = [c for c in stoch.columns if "D" in c.upper() or "d" in c]
        if k_cols:
            df["stoch_k"] = stoch[k_cols[0]]
        if d_cols:
            df["stoch_d"] = stoch[d_cols[0]]

    df["vol_sma"] = ta.sma(df["tick_volume"].astype(float), length=20)

    last = df.iloc[-1]
    prev = df.iloc[-2]

    def safe(series, col, default=0):
        v = series.get(col)
        return float(v) if v is not None and pd.notna(v) else default

    close = safe(last, "close")
    opn = safe(last, "open")
    high = safe(last, "high")
    low = safe(last, "low")
    ema9 = safe(last, "ema_9")
    ema21 = safe(last, "ema_21")
    ema50 = safe(last, "ema_50")
    sma200 = safe(last, "sma_200")
    rsi = safe(last, "rsi", 50)
    macd_h = safe(last, "macd_hist")
    macd_h_prev = safe(prev, "macd_hist")
    macd_line = safe(last, "macd_line")
    macd_sig = safe(last, "macd_signal")
    atr_val = safe(last, "atr")
    bb_lo = safe(last, "bb_lower")
    bb_hi = safe(last, "bb_upper")
    bb_mid = safe(last, "bb_mid")
    stoch_k = safe(last, "stoch_k", 50)
    stoch_d = safe(last, "stoch_d", 50)
    vol = safe(last, "tick_volume")
    vol_avg = safe(last, "vol_sma")

    # Candle pattern
    body = abs(close - opn)
    wick_up = high - max(close, opn)
    wick_dn = min(close, opn) - low
    candle_range = high - low
    candle_pat = ""
    if candle_range > 0:
        body_pct = body / candle_range
        if body_pct < 0.05:
            candle_pat = "Doji"
        elif wick_dn > body * 2 and wick_up < body * 0.5:
            candle_pat = "Hammer/Pin (Bullish)"
        elif wick_up > body * 2 and wick_dn < body * 0.5:
            candle_pat = "Shooting Star (Bearish)"
        elif body_pct > 0.7 and close > opn:
            candle_pat = "Bullish Marubozu"
        elif body_pct > 0.7 and close < opn:
            candle_pat = "Bearish Marubozu"
        elif body_pct > 0.5 and close > opn:
            candle_pat = "Bullish"
        elif body_pct > 0.5 and close < opn:
            candle_pat = "Bearish"

    # --- SCORING ---
    score = 0
    reasons_bull = []
    reasons_bear = []

    # 1. EMA alignment
    if ema9 > ema21 > ema50:
        score += 2; reasons_bull.append("EMA 9>21>50")
    elif ema9 < ema21 < ema50:
        score -= 2; reasons_bear.append("EMA 9<21<50")
    elif ema9 > ema21:
        score += 1; reasons_bull.append("EMA9>21")
    elif ema9 < ema21:
        score -= 1; reasons_bear.append("EMA9<21")

    # 2. Price vs EMAs
    if close > ema9 > ema21:
        score += 1; reasons_bull.append("Price>EMA9>21")
    elif close < ema9 < ema21:
        score -= 1; reasons_bear.append("Price<EMA9<21")

    # 3. SMA200
    if sma200 > 0:
        if close > sma200:
            score += 1; reasons_bull.append("Above SMA200")
        else:
            score -= 1; reasons_bear.append("Below SMA200")

    # 4. RSI
    if rsi < 30:
        score += 2; reasons_bull.append(f"RSI OVERSOLD({rsi:.0f})")
    elif rsi < 40:
        score += 1; reasons_bull.append(f"RSI low({rsi:.0f})")
    elif rsi > 70:
        score -= 2; reasons_bear.append(f"RSI OVERBOUGHT({rsi:.0f})")
    elif rsi > 60:
        score -= 1; reasons_bear.append(f"RSI high({rsi:.0f})")

    # 5. MACD histogram
    if macd_h > 0 and macd_h > macd_h_prev:
        score += 2; reasons_bull.append("MACD bull+rising")
    elif macd_h > 0:
        score += 1; reasons_bull.append("MACD bull,fading")
    elif macd_h < 0 and macd_h < macd_h_prev:
        score -= 2; reasons_bear.append("MACD bear+falling")
    elif macd_h < 0:
        score -= 1; reasons_bear.append("MACD bear,recovering")

    # 6. MACD crossover
    if macd_h > 0 and macd_h_prev <= 0:
        score += 2; reasons_bull.append("MACD CROSS UP")
    elif macd_h < 0 and macd_h_prev >= 0:
        score -= 2; reasons_bear.append("MACD CROSS DOWN")

    # 7. BB
    if bb_hi > bb_lo and (bb_hi - bb_lo) > 0:
        bb_pos = (close - bb_lo) / (bb_hi - bb_lo)
        if bb_pos < 0.15:
            score += 1; reasons_bull.append("BB lower bounce")
        elif bb_pos > 0.85:
            score -= 1; reasons_bear.append("BB upper reject")

    # 8. StochRSI
    if stoch_k < 20:
        score += 1; reasons_bull.append(f"StochK OS({stoch_k:.0f})")
    elif stoch_k > 80:
        score -= 1; reasons_bear.append(f"StochK OB({stoch_k:.0f})")
    if stoch_k > stoch_d and stoch_k < 30:
        score += 1; reasons_bull.append("StochRSI bull cross OS")
    elif stoch_k < stoch_d and stoch_k > 70:
        score -= 1; reasons_bear.append("StochRSI bear cross OB")

    # 9. Volume
    if vol_avg > 0 and vol > vol_avg * 1.5:
        if close > opn:
            score += 1; reasons_bull.append("Vol spike GREEN")
        elif close < opn:
            score -= 1; reasons_bear.append("Vol spike RED")

    # Bias
    if score >= 5:
        bias = "STRONG BUY"
    elif score >= 2:
        bias = "BUY"
    elif score <= -5:
        bias = "STRONG SELL"
    elif score <= -2:
        bias = "SELL"
    else:
        bias = "NEUTRAL"

    details = {
        "close": close, "ema9": ema9, "ema21": ema21, "ema50": ema50,
        "sma200": sma200, "rsi": rsi, "macd_h": macd_h,
        "atr": atr_val, "bb_lo": bb_lo, "bb_hi": bb_hi, "bb_mid": bb_mid,
        "stoch_k": stoch_k, "stoch_d": stoch_d,
        "score": score, "bias": bias,
    }

    # Position label
    if close > ema9:
        pos = "Above EMA9"
    elif close > ema21:
        pos = "EMA9-21"
    elif close > ema50:
        pos = "EMA21-50"
    else:
        pos = "Below EMA50"

    # MACD label
    if macd_h > 0 and macd_h > macd_h_prev:
        ms = "Bull+Rising"
    elif macd_h > 0:
        ms = "Bull,Fading"
    elif macd_h < 0 and macd_h < macd_h_prev:
        ms = "Bear+Falling"
    elif macd_h < 0:
        ms = "Bear,Recovering"
    else:
        ms = "Flat"

    vol_s = f"{vol:.0f}"
    if vol_avg > 0:
        r = vol / vol_avg
        if r > 1.5:
            vol_s += "(HI)"
        elif r < 0.5:
            vol_s += "(LO)"

    lines.append("")
    lines.append(f"  [{tf_name}] {bias} ({score:+d})")
    lines.append(f"    Price: {close:.{d}f}  |  {pos}  |  RSI: {rsi:.1f}  StochK: {stoch_k:.0f}")
    lines.append(f"    EMA: {ema9:.{d}f} / {ema21:.{d}f} / {ema50:.{d}f}  |  SMA200: {sma200:.{d}f}")
    lines.append(f"    MACD: {macd_h:.{d}f} [{ms}]  |  BB: [{bb_lo:.{d}f} - {bb_hi:.{d}f}]")
    lines.append(f"    ATR: {atr_val:.{d}f}  |  Vol: {vol_s}" + (f"  |  Candle: {candle_pat}" if candle_pat else ""))
    if reasons_bull:
        lines.append(f"    + {' | '.join(reasons_bull)}")
    if reasons_bear:
        lines.append(f"    - {' | '.join(reasons_bear)}")

    return score, details, lines


def analyze_symbol(sym):
    """Full analysis for one symbol. Returns list of output lines."""
    d = 5 if "XAG" in sym else 2
    tfs = get_timeframes()
    output = []

    output.append("")
    output.append("=" * 70)
    output.append(f"  {sym}  |  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    output.append("=" * 70)

    tf_biases = {}
    tf_details = {}

    for tf_name, tf_val in tfs.items():
        score, details, lines = analyze_tf(sym, tf_name, tf_val, d)
        tf_biases[tf_name] = score
        tf_details[tf_name] = details
        output.extend(lines)

    # Combined
    total = sum(tf_biases.values())
    biases_list = list(tf_biases.values())
    all_bull = all(b >= 1 for b in biases_list) if biases_list else False
    all_bear = all(b <= -1 for b in biases_list) if biases_list else False
    aligned = "ALL ALIGNED" if (all_bull or all_bear) else "MIXED"

    if total >= 10:
        verdict = "STRONG BUY"
    elif total >= 4:
        verdict = "BUY"
    elif total <= -10:
        verdict = "STRONG SELL"
    elif total <= -4:
        verdict = "SELL"
    else:
        verdict = "NEUTRAL (NO TRADE)"

    # Signal change detection vs previous
    prev_file = f"_prev_{sym}.txt"
    prev_verdict = ""
    try:
        with open(prev_file, "r") as f:
            prev_verdict = f.read().strip()
    except FileNotFoundError:
        pass

    changed = ""
    if prev_verdict and prev_verdict != verdict:
        changed = f"  *** SIGNAL CHANGED: {prev_verdict} --> {verdict} ***"

    try:
        with open(prev_file, "w") as f:
            f.write(verdict)
    except Exception:
        pass

    ref = tf_details.get("M5") or tf_details.get("M15") or {}
    close = ref.get("close", 0)
    atr_val = ref.get("atr", 0)

    output.append("")
    output.append("  " + "-" * 60)
    output.append(f"  VERDICT: {verdict}  (M1={tf_biases.get('M1',0):+d} M5={tf_biases.get('M5',0):+d} M15={tf_biases.get('M15',0):+d} M30={tf_biases.get('M30',0):+d} = {total:+d})  [{aligned}]")
    if changed:
        output.append(changed)
    output.append("  " + "-" * 60)

    if "BUY" in verdict and close and atr_val:
        sl = close - (2.0 * atr_val)
        tp1 = close + (2.0 * atr_val)
        tp2 = close + (3.0 * atr_val)
        tp3 = close + (4.0 * atr_val)
        risk = abs(close - sl)
        rr1 = abs(tp1 - close) / risk if risk > 0 else 0
        rr2 = abs(tp2 - close) / risk if risk > 0 else 0
        rr3 = abs(tp3 - close) / risk if risk > 0 else 0
        output.append(f"  >> BUY @ {close:.{d}f}")
        output.append(f"     SL:  {sl:.{d}f}  (risk: {risk:.{d}f})")
        output.append(f"     TP1: {tp1:.{d}f}  (R:R 1:{rr1:.1f}) close 33%")
        output.append(f"     TP2: {tp2:.{d}f}  (R:R 1:{rr2:.1f}) close 33%")
        output.append(f"     TP3: {tp3:.{d}f}  (R:R 1:{rr3:.1f}) trail rest")
    elif "SELL" in verdict and close and atr_val:
        sl = close + (2.0 * atr_val)
        tp1 = close - (2.0 * atr_val)
        tp2 = close - (3.0 * atr_val)
        tp3 = close - (4.0 * atr_val)
        risk = abs(sl - close)
        rr1 = abs(close - tp1) / risk if risk > 0 else 0
        rr2 = abs(close - tp2) / risk if risk > 0 else 0
        rr3 = abs(close - tp3) / risk if risk > 0 else 0
        output.append(f"  >> SELL @ {close:.{d}f}")
        output.append(f"     SL:  {sl:.{d}f}  (risk: {risk:.{d}f})")
        output.append(f"     TP1: {tp1:.{d}f}  (R:R 1:{rr1:.1f}) close 33%")
        output.append(f"     TP2: {tp2:.{d}f}  (R:R 1:{rr2:.1f}) close 33%")
        output.append(f"     TP3: {tp3:.{d}f}  (R:R 1:{rr3:.1f}) trail rest")
    else:
        output.append("  >> No entry -- wait for TF alignment")

    return output


def run_scan():
    """Run one full scan cycle."""
    all_lines = []
    all_lines.append("")
    all_lines.append("#" * 70)
    all_lines.append(f"  LIVE SIGNAL SCAN  |  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    all_lines.append(f"  Next refresh in {INTERVAL_SECONDS // 60} minutes")
    all_lines.append("#" * 70)

    for sym in SYMBOLS:
        all_lines.extend(analyze_symbol(sym))

    all_lines.append("")
    all_lines.append("#" * 70)
    all_lines.append(f"  Scan complete. Next refresh at {datetime.fromtimestamp(time.time() + INTERVAL_SECONDS).strftime('%H:%M:%S')}")
    all_lines.append("#" * 70)

    return "\n".join(all_lines)


def main():
    print("")
    print("  Starting LIVE SIGNAL MONITOR (XAGUSD / XAUUSD)")
    print("  Interval: every 10 minutes")
    print("  Press Ctrl+C to stop")
    print("")

    if not mt5.initialize():
        print("FAILED to connect to MT5. Is the terminal running?")
        sys.exit(1)

    scan_count = 0
    try:
        while True:
            scan_count += 1
            output = run_scan()
            print(output)
            sys.stdout.flush()

            # Wait 10 minutes
            for remaining in range(INTERVAL_SECONDS, 0, -1):
                mins, secs = divmod(remaining, 60)
                print(f"\r  Next scan in {mins:02d}:{secs:02d} ...  (scan #{scan_count} done)    ", end="", flush=True)
                time.sleep(1)
            print("")  # newline after countdown

    except KeyboardInterrupt:
        print("\n\n  Monitor stopped by user.")
    finally:
        mt5.shutdown()
        # Clean up prev files
        import os
        for sym in SYMBOLS:
            try:
                os.remove(f"_prev_{sym}.txt")
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    main()
