"""Deep M1/M5/M15/M30 scalping scanner for XAGUSD and XAUUSD."""

import MetaTrader5 as mt5
import pandas as pd
import pandas_ta as ta

if not mt5.initialize():
    print("FAILED to connect to MT5")
    exit(1)

symbols = ["XAGUSD", "XAUUSD"]
timeframes = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
}

for sym in symbols:
    d = 5 if "XAG" in sym else 2
    print("")
    print("=" * 70)
    print(f"  {sym} -- SCALP ANALYSIS (M1 / M5 / M15 / M30)")
    print("=" * 70)

    tf_biases = {}
    tf_details = {}

    for tf_name, tf_val in timeframes.items():
        rates = mt5.copy_rates_from_pos(sym, tf_val, 0, 300)
        if rates is None or len(rates) == 0:
            print(f"  [{tf_name}] No data")
            continue

        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s")

        df["ema_9"] = ta.ema(df["close"], length=9)
        df["ema_21"] = ta.ema(df["close"], length=21)
        df["ema_50"] = ta.ema(df["close"], length=50)
        df["sma_200"] = ta.sma(df["close"], length=200)
        df["rsi"] = ta.rsi(df["close"], length=14)

        macd_df = ta.macd(df["close"], fast=12, slow=26, signal=9)
        if macd_df is not None:
            hist_cols = [c for c in macd_df.columns if c.startswith("MACDh")]
            line_cols = [c for c in macd_df.columns if c.startswith("MACD_") or c == "MACD"]
            sig_cols = [c for c in macd_df.columns if c.startswith("MACDs")]
            if hist_cols:
                df["macd_hist"] = macd_df[hist_cols[0]]
            if line_cols:
                df["macd_line"] = macd_df[line_cols[0]]
            if sig_cols:
                df["macd_signal"] = macd_df[sig_cols[0]]

        bb_df = ta.bbands(df["close"], length=20, std=2)
        if bb_df is not None:
            bbl = [c for c in bb_df.columns if c.startswith("BBL")]
            bbu = [c for c in bb_df.columns if c.startswith("BBU")]
            bbm = [c for c in bb_df.columns if c.startswith("BBM")]
            if bbl:
                df["bb_lower"] = bb_df[bbl[0]]
            if bbu:
                df["bb_upper"] = bb_df[bbu[0]]
            if bbm:
                df["bb_mid"] = bb_df[bbm[0]]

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

        close = float(last["close"])
        opn = float(last["open"])
        high = float(last["high"])
        low = float(last["low"])
        ema9 = float(last["ema_9"]) if pd.notna(last.get("ema_9")) else 0
        ema21 = float(last["ema_21"]) if pd.notna(last.get("ema_21")) else 0
        ema50 = float(last["ema_50"]) if pd.notna(last.get("ema_50")) else 0
        sma200 = float(last["sma_200"]) if pd.notna(last.get("sma_200")) else 0
        rsi = float(last["rsi"]) if pd.notna(last.get("rsi")) else 50
        macd_h = float(last.get("macd_hist", 0)) if pd.notna(last.get("macd_hist")) else 0
        macd_h_prev = float(prev.get("macd_hist", 0)) if pd.notna(prev.get("macd_hist")) else 0
        macd_line = float(last.get("macd_line", 0)) if pd.notna(last.get("macd_line")) else 0
        macd_sig = float(last.get("macd_signal", 0)) if pd.notna(last.get("macd_signal")) else 0
        atr_val = float(last.get("atr", 0)) if pd.notna(last.get("atr")) else 0
        bb_lo = float(last.get("bb_lower", 0)) if pd.notna(last.get("bb_lower")) else 0
        bb_hi = float(last.get("bb_upper", 0)) if pd.notna(last.get("bb_upper")) else 0
        bb_mid = float(last.get("bb_mid", 0)) if pd.notna(last.get("bb_mid")) else 0
        stoch_k = float(last.get("stoch_k", 50)) if pd.notna(last.get("stoch_k")) else 50
        stoch_d = float(last.get("stoch_d", 50)) if pd.notna(last.get("stoch_d")) else 50
        vol = float(last.get("tick_volume", 0))
        vol_avg = float(last.get("vol_sma", 0)) if pd.notna(last.get("vol_sma")) else 0

        body = abs(close - opn)
        wick_up = high - max(close, opn)
        wick_dn = min(close, opn) - low
        candle_range = high - low

        candle_pat = ""
        if candle_range > 0:
            body_pct = body / candle_range
            if body_pct < 0.05:
                candle_pat = "Doji (Indecision)"
            elif wick_dn > body * 2 and wick_up < body * 0.5:
                candle_pat = "Hammer / Pin Bar (Bullish reversal)"
            elif wick_up > body * 2 and wick_dn < body * 0.5:
                candle_pat = "Shooting Star (Bearish reversal)"
            elif body_pct > 0.7 and close > opn:
                candle_pat = "Strong Bullish Marubozu"
            elif body_pct > 0.7 and close < opn:
                candle_pat = "Strong Bearish Marubozu"
            elif body_pct > 0.5 and close > opn:
                candle_pat = "Bullish candle"
            elif body_pct > 0.5 and close < opn:
                candle_pat = "Bearish candle"

        # --- SCORING ---
        score = 0
        reasons_bull = []
        reasons_bear = []

        # 1. EMA alignment
        if ema9 > ema21 > ema50:
            score += 2
            reasons_bull.append("EMA 9>21>50 aligned")
        elif ema9 < ema21 < ema50:
            score -= 2
            reasons_bear.append("EMA 9<21<50 aligned")
        elif ema9 > ema21:
            score += 1
            reasons_bull.append("EMA9 > EMA21")
        elif ema9 < ema21:
            score -= 1
            reasons_bear.append("EMA9 < EMA21")

        # 2. Price vs EMAs
        if close > ema9 > ema21:
            score += 1
            reasons_bull.append("Price > EMA9 > EMA21")
        elif close < ema9 < ema21:
            score -= 1
            reasons_bear.append("Price < EMA9 < EMA21")

        # 3. Price vs SMA200
        if sma200 > 0:
            if close > sma200:
                score += 1
                reasons_bull.append("Above SMA200")
            else:
                score -= 1
                reasons_bear.append("Below SMA200")

        # 4. RSI
        if rsi < 30:
            score += 2
            reasons_bull.append(f"RSI OVERSOLD ({rsi:.1f})")
        elif rsi < 40:
            score += 1
            reasons_bull.append(f"RSI low ({rsi:.1f})")
        elif rsi > 70:
            score -= 2
            reasons_bear.append(f"RSI OVERBOUGHT ({rsi:.1f})")
        elif rsi > 60:
            score -= 1
            reasons_bear.append(f"RSI high ({rsi:.1f})")

        # 5. MACD histogram direction
        if macd_h > 0 and macd_h > macd_h_prev:
            score += 2
            reasons_bull.append("MACD bullish & rising")
        elif macd_h > 0:
            score += 1
            reasons_bull.append("MACD bullish, fading")
        elif macd_h < 0 and macd_h < macd_h_prev:
            score -= 2
            reasons_bear.append("MACD bearish & falling")
        elif macd_h < 0:
            score -= 1
            reasons_bear.append("MACD bearish, recovering")

        # 6. MACD crossover
        if macd_h > 0 and macd_h_prev <= 0:
            score += 2
            reasons_bull.append("*** MACD BULLISH CROSSOVER ***")
        elif macd_h < 0 and macd_h_prev >= 0:
            score -= 2
            reasons_bear.append("*** MACD BEARISH CROSSOVER ***")

        # 7. BB position
        if bb_hi > bb_lo and (bb_hi - bb_lo) > 0:
            bb_pos = (close - bb_lo) / (bb_hi - bb_lo)
            if bb_pos < 0.15:
                score += 1
                reasons_bull.append("Near BB lower band (bounce)")
            elif bb_pos > 0.85:
                score -= 1
                reasons_bear.append("Near BB upper band (reject)")

        # 8. StochRSI
        if stoch_k < 20:
            score += 1
            reasons_bull.append(f"StochRSI oversold (K={stoch_k:.0f})")
        elif stoch_k > 80:
            score -= 1
            reasons_bear.append(f"StochRSI overbought (K={stoch_k:.0f})")
        if stoch_k > stoch_d and stoch_k < 30:
            score += 1
            reasons_bull.append("StochRSI bullish cross in oversold")
        elif stoch_k < stoch_d and stoch_k > 70:
            score -= 1
            reasons_bear.append("StochRSI bearish cross in overbought")

        # 9. Volume spike
        if vol_avg > 0 and vol > vol_avg * 1.5:
            if close > opn:
                score += 1
                reasons_bull.append("Volume spike on green candle")
            elif close < opn:
                score -= 1
                reasons_bear.append("Volume spike on red candle")

        # Bias label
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

        tf_biases[tf_name] = score
        tf_details[tf_name] = {
            "close": close, "ema9": ema9, "ema21": ema21, "ema50": ema50,
            "sma200": sma200, "rsi": rsi, "macd_h": macd_h,
            "macd_line": macd_line, "macd_sig": macd_sig,
            "atr": atr_val, "bb_lo": bb_lo, "bb_hi": bb_hi,
            "bb_mid": bb_mid, "stoch_k": stoch_k, "stoch_d": stoch_d,
            "score": score, "bias": bias,
        }

        # Position label
        if close > ema9:
            pos = "Above EMA9"
        elif close > ema21:
            pos = "Between EMA9 & EMA21"
        elif close > ema50:
            pos = "Between EMA21 & EMA50"
        else:
            pos = "Below EMA50"

        # MACD momentum label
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

        vol_str = f"{vol:.0f}"
        if vol_avg > 0:
            ratio = vol / vol_avg
            if ratio > 1.5:
                vol_str += " (HIGH)"
            elif ratio < 0.5:
                vol_str += " (LOW)"

        print("")
        print(f"  --- [{tf_name}] {bias} (score: {score:+d}) ---")
        print(f"  Price:     {close:.{d}f}   Position: {pos}")
        print(f"  EMA9:      {ema9:.{d}f}   EMA21: {ema21:.{d}f}   EMA50: {ema50:.{d}f}   SMA200: {sma200:.{d}f}")
        print(f"  RSI:       {rsi:.1f}       StochRSI: K={stoch_k:.1f}  D={stoch_d:.1f}")
        print(f"  MACD:      Line={macd_line:.{d}f}  Sig={macd_sig:.{d}f}  Hist={macd_h:.{d}f} [{macd_str}]")
        print(f"  BB:        [{bb_lo:.{d}f} -- {bb_mid:.{d}f} -- {bb_hi:.{d}f}]")
        print(f"  ATR:       {atr_val:.{d}f}   Volume: {vol_str}")
        if candle_pat:
            print(f"  Candle:    {candle_pat}")
        if reasons_bull:
            print(f"  + Bullish: {' | '.join(reasons_bull)}")
        if reasons_bear:
            print(f"  - Bearish: {' | '.join(reasons_bear)}")

    # ---- COMBINED VERDICT ----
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

    ref = tf_details.get("M5") or tf_details.get("M15") or {}
    close = ref.get("close", 0)
    atr_val = ref.get("atr", 0)

    print("")
    print("  " + "=" * 60)
    print(f"  COMBINED: {verdict}  (total: {total:+d})  [{aligned}]")
    print(f"  M1={tf_biases.get('M1',0):+d}  M5={tf_biases.get('M5',0):+d}  M15={tf_biases.get('M15',0):+d}  M30={tf_biases.get('M30',0):+d}")
    print("  " + "=" * 60)

    if "BUY" in verdict and close and atr_val:
        sl = close - (2.0 * atr_val)
        tp1 = close + (2.0 * atr_val)
        tp2 = close + (3.0 * atr_val)
        tp3 = close + (4.0 * atr_val)
        risk = abs(close - sl)
        rr1 = abs(tp1 - close) / risk if risk > 0 else 0
        rr2 = abs(tp2 - close) / risk if risk > 0 else 0
        rr3 = abs(tp3 - close) / risk if risk > 0 else 0
        print(f"  Direction: BUY (Long)")
        print(f"  Entry:     {close:.{d}f}")
        print(f"  SL:        {sl:.{d}f}  (2x ATR, risk: {risk:.{d}f})")
        print(f"  TP1:       {tp1:.{d}f}  (R:R 1:{rr1:.1f})  -- close 33%")
        print(f"  TP2:       {tp2:.{d}f}  (R:R 1:{rr2:.1f})  -- close 33%")
        print(f"  TP3:       {tp3:.{d}f}  (R:R 1:{rr3:.1f})  -- trail remainder")
    elif "SELL" in verdict and close and atr_val:
        sl = close + (2.0 * atr_val)
        tp1 = close - (2.0 * atr_val)
        tp2 = close - (3.0 * atr_val)
        tp3 = close - (4.0 * atr_val)
        risk = abs(sl - close)
        rr1 = abs(close - tp1) / risk if risk > 0 else 0
        rr2 = abs(close - tp2) / risk if risk > 0 else 0
        rr3 = abs(close - tp3) / risk if risk > 0 else 0
        print(f"  Direction: SELL (Short)")
        print(f"  Entry:     {close:.{d}f}")
        print(f"  SL:        {sl:.{d}f}  (2x ATR, risk: {risk:.{d}f})")
        print(f"  TP1:       {tp1:.{d}f}  (R:R 1:{rr1:.1f})  -- close 33%")
        print(f"  TP2:       {tp2:.{d}f}  (R:R 1:{rr2:.1f})  -- close 33%")
        print(f"  TP3:       {tp3:.{d}f}  (R:R 1:{rr3:.1f})  -- trail remainder")
    else:
        print("  No clear entry -- conflicting TFs, wait for alignment")

mt5.shutdown()
print("")
print("=" * 70)
print("  SCAN COMPLETE")
print("=" * 70)
