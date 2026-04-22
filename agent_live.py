"""
LIVE TRADING SIGNAL AGENT
=========================
Scans XAGUSD, XAUUSD, BTCUSD, ETHUSD, UKOIL, USOIL every 5 minutes.
Gives clear BUY / SELL / NO TRADE verdict with exact entry, SL, TP levels.
Tracks signal changes and flags them.

Press Ctrl+C to stop.
"""

import time
import sys
import os
import io
from datetime import datetime

# Fix Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import MetaTrader5 as mt5
import pandas as pd
import pandas_ta as ta


# ── Config ──────────────────────────────────────────────────────────
SYMBOLS = ["XAGUSD", "XAUUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL"]
INTERVAL = 300  # 5 minutes
CANDLE_COUNT = 300

PREV_DIR = os.path.join(os.path.dirname(__file__), "_signal_state")
os.makedirs(PREV_DIR, exist_ok=True)


def digits_for(sym):
    if "XAG" in sym:
        return 5
    if "XAU" in sym or "BTC" in sym or "ETH" in sym:
        return 2
    return 2


def fmt(val, d):
    return f"{val:.{d}f}"


# ── Single TF analysis ─────────────────────────────────────────────
def analyze_tf(sym, tf_name, tf_val, d):
    rates = mt5.copy_rates_from_pos(sym, tf_val, 0, CANDLE_COUNT)
    if rates is None or len(rates) == 0:
        return None

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")

    df["ema9"] = ta.ema(df["close"], length=9)
    df["ema21"] = ta.ema(df["close"], length=21)
    df["ema50"] = ta.ema(df["close"], length=50)
    df["sma200"] = ta.sma(df["close"], length=200)
    df["rsi"] = ta.rsi(df["close"], length=14)
    df["atr"] = ta.atr(df["high"], df["low"], df["close"], length=14)

    macd_df = ta.macd(df["close"], fast=12, slow=26, signal=9)
    if macd_df is not None:
        for pfx, col in [("MACDh", "macd_hist"), ("MACD_", "macd_line"), ("MACDs", "macd_sig")]:
            cols = [c for c in macd_df.columns if c.startswith(pfx)]
            if not cols and pfx == "MACD_":
                cols = [c for c in macd_df.columns if c == "MACD"]
            if cols:
                df[col] = macd_df[cols[0]]

    bb_df = ta.bbands(df["close"], length=20, std=2)
    if bb_df is not None:
        for pfx, col in [("BBL", "bb_lo"), ("BBU", "bb_hi"), ("BBM", "bb_mid")]:
            cols = [c for c in bb_df.columns if c.startswith(pfx)]
            if cols:
                df[col] = bb_df[cols[0]]

    stoch = ta.stochrsi(df["close"], length=14, rsi_length=14, k=3, d=3)
    if stoch is not None:
        k_cols = [c for c in stoch.columns if "K" in c.upper()]
        d_cols = [c for c in stoch.columns if "D" in c.upper()]
        if k_cols:
            df["stk"] = stoch[k_cols[0]]
        if d_cols:
            df["std"] = stoch[d_cols[0]]

    df["vol_sma"] = ta.sma(df["tick_volume"].astype(float), length=20)

    last = df.iloc[-1]
    prev = df.iloc[-2]

    def s(series, col, default=0):
        v = series.get(col)
        return float(v) if v is not None and pd.notna(v) else default

    r = {
        "close": s(last, "close"), "open": s(last, "open"),
        "high": s(last, "high"), "low": s(last, "low"),
        "ema9": s(last, "ema9"), "ema21": s(last, "ema21"),
        "ema50": s(last, "ema50"), "sma200": s(last, "sma200"),
        "rsi": s(last, "rsi", 50), "atr": s(last, "atr"),
        "macd_h": s(last, "macd_hist"), "macd_h_prev": s(prev, "macd_hist"),
        "bb_lo": s(last, "bb_lo"), "bb_hi": s(last, "bb_hi"), "bb_mid": s(last, "bb_mid"),
        "stk": s(last, "stk", 50), "std": s(last, "std", 50),
        "vol": s(last, "tick_volume"), "vol_avg": s(last, "vol_sma"),
    }

    # ── Score ──
    sc = 0
    bulls = []
    bears = []

    close, ema9, ema21, ema50, sma200 = r["close"], r["ema9"], r["ema21"], r["ema50"], r["sma200"]
    rsi, mh, mhp = r["rsi"], r["macd_h"], r["macd_h_prev"]
    bb_lo, bb_hi = r["bb_lo"], r["bb_hi"]
    stk, std_v = r["stk"], r["std"]
    vol, vol_avg = r["vol"], r["vol_avg"]
    opn = r["open"]

    # --- Detect exhaustion zones FIRST ---
    # These flags modify how trend factors are weighted
    deeply_oversold = rsi < 28  # bounce zone, don't sell here
    deeply_overbought = rsi > 72  # rejection zone, don't buy here
    extreme_oversold = rsi < 22  # extreme bounce, strong BUY bias
    extreme_overbought = rsi > 78  # extreme rejection, strong SELL bias

    # BB position
    bb_position = 0.5
    if bb_hi > bb_lo and (bb_hi - bb_lo) > 0:
        bb_position = (close - bb_lo) / (bb_hi - bb_lo)

    # Exhaustion = extreme RSI + at BB band edge
    sell_exhausted = deeply_oversold and bb_position < 0.20
    buy_exhausted = deeply_overbought and bb_position > 0.80

    # ── 1. EMA alignment (reduced weight when exhausted) ──
    if ema9 > ema21 > ema50:
        pts = 1 if buy_exhausted else 2  # weaken if overbought at BB top
        sc += pts; bulls.append("EMA 9>21>50")
    elif ema9 < ema21 < ema50:
        pts = -1 if sell_exhausted else -2  # weaken if oversold at BB bottom
        sc += pts; bears.append("EMA 9<21<50")
    elif ema9 > ema21:
        sc += 1; bulls.append("EMA9>21")
    elif ema9 < ema21:
        sc -= 1; bears.append("EMA9<21")

    # ── 2. Price vs EMAs (reduced weight when exhausted) ──
    if close > ema9 > ema21:
        sc += (0 if buy_exhausted else 1); bulls.append("Price>EMAs")
    elif close < ema9 < ema21:
        sc += (0 if sell_exhausted else -1); bears.append("Price<EMAs")

    # ── 3. SMA200 (reduced weight when exhausted) ──
    if sma200 > 0:
        if close > sma200:
            sc += (0 if buy_exhausted else 1); bulls.append("Above SMA200")
        else:
            sc += (0 if sell_exhausted else -1); bears.append("Below SMA200")

    # ── 4. RSI — ENHANCED with stronger reversal weighting ──
    if extreme_oversold:
        sc += 3; bulls.append(f"RSI EXTREME OS({rsi:.0f})!")  # strong bounce signal
    elif rsi < 28:
        sc += 2; bulls.append(f"RSI OS({rsi:.0f})")
    elif rsi < 40:
        sc += 1; bulls.append(f"RSI low({rsi:.0f})")
    elif extreme_overbought:
        sc -= 3; bears.append(f"RSI EXTREME OB({rsi:.0f})!")  # strong reversal signal
    elif rsi > 72:
        sc -= 2; bears.append(f"RSI OB({rsi:.0f})")
    elif rsi > 60:
        sc -= 1; bears.append(f"RSI hi({rsi:.0f})")

    # ── 5. MACD histogram (reduced if exhausted in opposite direction) ──
    if mh > 0 and mh > mhp:
        pts = 1 if buy_exhausted else 2
        sc += pts; bulls.append("MACD bull+rise")
    elif mh > 0:
        sc += 1; bulls.append("MACD bull,fade")
    elif mh < 0 and mh < mhp:
        pts = -1 if sell_exhausted else -2
        sc += pts; bears.append("MACD bear+fall")
    elif mh < 0:
        sc -= 1; bears.append("MACD bear,recov")

    # ── 6. MACD crossover ──
    if mh > 0 and mhp <= 0:
        sc += 2; bulls.append("MACD CROSS UP!")
    elif mh < 0 and mhp >= 0:
        sc -= 2; bears.append("MACD CROSS DN!")

    # ── 7. BB — ENHANCED with reversal detection ──
    if bb_hi > bb_lo and (bb_hi - bb_lo) > 0:
        if bb_position < 0.10:
            sc += 2; bulls.append("BB EXTREME lower (reversal)")
        elif bb_position < 0.20:
            sc += 1; bulls.append("BB lower")
        elif bb_position > 0.90:
            sc -= 2; bears.append("BB EXTREME upper (reversal)")
        elif bb_position > 0.80:
            sc -= 1; bears.append("BB upper")

    # ── 8. StochRSI — ENHANCED ──
    if stk < 10:
        sc += 2; bulls.append(f"StK EXTREME OS({stk:.0f})!")
    elif stk < 20:
        sc += 1; bulls.append(f"StK OS({stk:.0f})")
    elif stk > 90:
        sc -= 2; bears.append(f"StK EXTREME OB({stk:.0f})!")
    elif stk > 80:
        sc -= 1; bears.append(f"StK OB({stk:.0f})")
    if stk > std_v and stk < 30:
        sc += 1; bulls.append("StK cross up OS")
    elif stk < std_v and stk > 70:
        sc -= 1; bears.append("StK cross dn OB")

    # ── 9. Volume ──
    if vol_avg > 0 and vol > vol_avg * 1.5:
        if close > opn:
            sc += 1; bulls.append("Vol spike GREEN")
        elif close < opn:
            sc -= 1; bears.append("Vol spike RED")

    # ── 10. Candle pattern — with reversal bonus ──
    body = abs(close - opn)
    cr = r["high"] - r["low"]
    candle = ""
    if cr > 0:
        bp2 = body / cr
        wu = r["high"] - max(close, opn)
        wd = min(close, opn) - r["low"]
        if bp2 < 0.05:
            candle = "Doji"
        elif wd > body * 2 and wu < body * 0.5:
            candle = "Hammer(Bull)"
            if sell_exhausted:
                sc += 2; bulls.append("Hammer in OS zone!")
            else:
                sc += 1; bulls.append("Hammer")
        elif wu > body * 2 and wd < body * 0.5:
            candle = "ShootStar(Bear)"
            if buy_exhausted:
                sc -= 2; bears.append("ShootStar in OB zone!")
            else:
                sc -= 1; bears.append("ShootStar")
        elif bp2 > 0.7 and close > opn:
            candle = "Marubozu(Bull)"
            if sell_exhausted:
                sc += 1; bulls.append("Bull candle in OS zone")
        elif bp2 > 0.7 and close < opn:
            candle = "Marubozu(Bear)"
            if buy_exhausted:
                sc -= 1; bears.append("Bear candle in OB zone")

    # ── 11. EXHAUSTION TAGS (for display) ──
    if sell_exhausted:
        bulls.append("**SELL EXHAUSTED**")
    if buy_exhausted:
        bears.append("**BUY EXHAUSTED**")

    # Bias
    if sc >= 5:
        bias = "STRONG BUY"
    elif sc >= 2:
        bias = "BUY"
    elif sc <= -5:
        bias = "STRONG SELL"
    elif sc <= -2:
        bias = "SELL"
    else:
        bias = "NEUTRAL"

    r["score"] = sc
    r["bias"] = bias
    r["bulls"] = bulls
    r["bears"] = bears
    r["candle"] = candle
    r["tf"] = tf_name
    r["deeply_oversold"] = deeply_oversold
    r["deeply_overbought"] = deeply_overbought
    r["sell_exhausted"] = sell_exhausted
    r["buy_exhausted"] = buy_exhausted

    return r


# ── Full symbol analysis ───────────────────────────────────────────
def analyze_symbol(sym):
    d = digits_for(sym)
    tfs = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
    }

    results = {}
    lines = []

    lines.append(f"  {sym}")
    lines.append(f"  {'-' * 50}")

    for tf_name, tf_val in tfs.items():
        r = analyze_tf(sym, tf_name, tf_val, d)
        if r is None:
            lines.append(f"  [{tf_name}] No data")
            continue
        results[tf_name] = r

        sc = r["score"]
        bias = r["bias"]
        close = r["close"]
        rsi = r["rsi"]
        stk = r["stk"]
        mh = r["macd_h"]

        # Position
        if close > r["ema9"]:
            pos = "Above EMA9"
        elif close > r["ema21"]:
            pos = "EMA9-21"
        elif close > r["ema50"]:
            pos = "EMA21-50"
        else:
            pos = "Below EMA50"

        # MACD label
        mhp = r["macd_h_prev"]
        if mh > 0 and mh > mhp:
            ml = "Bull+Rise"
        elif mh > 0:
            ml = "Bull,Fade"
        elif mh < 0 and mh < mhp:
            ml = "Bear+Fall"
        elif mh < 0:
            ml = "Bear,Recov"
        else:
            ml = "Flat"

        lines.append(f"  [{tf_name}] {bias:12s} ({sc:+d})  Price:{fmt(close,d)}  RSI:{rsi:.0f}  StK:{stk:.0f}  MACD:{ml}  {pos}" + (f"  {r['candle']}" if r['candle'] else ""))
        if r["bulls"]:
            lines.append(f"       + {' | '.join(r['bulls'])}")
        if r["bears"]:
            lines.append(f"       - {' | '.join(r['bears'])}")

    # ── Cross-TF exhaustion veto ──
    # Count how many TFs are deeply oversold/overbought
    os_count = sum(1 for r in results.values() if r.get("deeply_oversold", False))
    ob_count = sum(1 for r in results.values() if r.get("deeply_overbought", False))
    exhausted_sell_count = sum(1 for r in results.values() if r.get("sell_exhausted", False))
    exhausted_buy_count = sum(1 for r in results.values() if r.get("buy_exhausted", False))
    total_tfs = len(results)

    # ── Combined verdict ──
    scores = {k: v["score"] for k, v in results.items()}
    total = sum(scores.values())
    vals = list(scores.values())
    all_bull = all(v >= 1 for v in vals) if vals else False
    all_bear = all(v <= -1 for v in vals) if vals else False
    aligned = "ALIGNED" if (all_bull or all_bear) else "MIXED"

    if total >= 10:
        verdict = "STRONG BUY"
    elif total >= 4:
        verdict = "BUY"
    elif total <= -10:
        verdict = "STRONG SELL"
    elif total <= -4:
        verdict = "SELL"
    else:
        verdict = "NO TRADE"

    # ── VETO: Block selling into oversold / buying into overbought ──
    veto_msg = ""
    if "SELL" in verdict and os_count >= 2:
        # 2+ timeframes deeply oversold — don't sell, bounce is likely
        veto_msg = f"  !! VETO: SELL blocked -- {os_count}/{total_tfs} TFs deeply oversold (RSI<28). Bounce likely. !!"
        if exhausted_sell_count >= 2:
            verdict = "REVERSAL BUY"
            veto_msg += "\n  !! REVERSAL: Oversold + BB lower on {0}/{1} TFs -- mean reversion BUY opportunity !!".format(exhausted_sell_count, total_tfs)
        else:
            verdict = "NO TRADE"

    if "BUY" in verdict and ob_count >= 2:
        # 2+ timeframes deeply overbought — don't buy, pullback is likely
        veto_msg = f"  !! VETO: BUY blocked -- {ob_count}/{total_tfs} TFs deeply overbought (RSI>72). Pullback likely. !!"
        if exhausted_buy_count >= 2:
            verdict = "REVERSAL SELL"
            veto_msg += "\n  !! REVERSAL: Overbought + BB upper on {0}/{1} TFs -- mean reversion SELL opportunity !!".format(exhausted_buy_count, total_tfs)
        else:
            verdict = "NO TRADE"

    # Signal change detection
    pf = os.path.join(PREV_DIR, f"{sym}.txt")
    prev_verdict = ""
    try:
        with open(pf) as f:
            prev_verdict = f.read().strip()
    except FileNotFoundError:
        pass
    try:
        with open(pf, "w") as f:
            f.write(verdict)
    except Exception:
        pass

    change_str = ""
    if prev_verdict and prev_verdict != verdict:
        change_str = f"  *** SIGNAL CHANGED: {prev_verdict} --> {verdict} ***"

    # Entry levels
    ref = results.get("M5") or results.get("M15") or results.get("M1") or {}
    close = ref.get("close", 0)
    atr = ref.get("atr", 0)

    lines.append("")
    sc_str = "  ".join(f"{k}={v:+d}" for k, v in scores.items())
    lines.append(f"  >>> {verdict}  ({sc_str} = {total:+d})  [{aligned}]")
    if os_count >= 2:
        lines.append(f"      Oversold TFs: {os_count}/{total_tfs}  |  Exhausted(OS+BB): {exhausted_sell_count}/{total_tfs}")
    if ob_count >= 2:
        lines.append(f"      Overbought TFs: {ob_count}/{total_tfs}  |  Exhausted(OB+BB): {exhausted_buy_count}/{total_tfs}")
    if veto_msg:
        lines.append(veto_msg)
    if change_str:
        lines.append(change_str)

    if verdict == "REVERSAL BUY" and close and atr:
        # Tighter SL/TP for mean reversion — 1.5x ATR
        sl = close - 1.5 * atr
        tp1 = close + 1.5 * atr
        tp2 = close + 2.5 * atr
        tp3 = close + 3.5 * atr
        lines.append(f"      REVERSAL BUY @ {fmt(close,d)}   SL: {fmt(sl,d)}   TP1: {fmt(tp1,d)} (1:1)   TP2: {fmt(tp2,d)} (1:1.7)   TP3: {fmt(tp3,d)} (1:2.3)")
    elif verdict == "REVERSAL SELL" and close and atr:
        sl = close + 1.5 * atr
        tp1 = close - 1.5 * atr
        tp2 = close - 2.5 * atr
        tp3 = close - 3.5 * atr
        lines.append(f"      REVERSAL SELL @ {fmt(close,d)}   SL: {fmt(sl,d)}   TP1: {fmt(tp1,d)} (1:1)   TP2: {fmt(tp2,d)} (1:1.7)   TP3: {fmt(tp3,d)} (1:2.3)")
    elif "BUY" in verdict and close and atr:
        sl = close - 2.0 * atr
        tp1 = close + 2.0 * atr
        tp2 = close + 3.0 * atr
        tp3 = close + 4.0 * atr
        lines.append(f"      BUY  @ {fmt(close,d)}   SL: {fmt(sl,d)}   TP1: {fmt(tp1,d)} (1:1)   TP2: {fmt(tp2,d)} (1:1.5)   TP3: {fmt(tp3,d)} (1:2)")
    elif "SELL" in verdict and close and atr:
        sl = close + 2.0 * atr
        tp1 = close - 2.0 * atr
        tp2 = close - 3.0 * atr
        tp3 = close - 4.0 * atr
        lines.append(f"      SELL @ {fmt(close,d)}   SL: {fmt(sl,d)}   TP1: {fmt(tp1,d)} (1:1)   TP2: {fmt(tp2,d)} (1:1.5)   TP3: {fmt(tp3,d)} (1:2)")
    else:
        lines.append(f"      No entry -- timeframes conflicting, wait")

    return verdict, total, aligned, lines


# ── Dashboard ──────────────────────────────────────────────────────
def run_scan(scan_num):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out = []
    out.append("")
    out.append("=" * 80)
    out.append(f"  LIVE TRADING AGENT  |  Scan #{scan_num}  |  {now}  |  Refresh: 5 min")
    out.append("=" * 80)

    dashboard = []

    for sym in SYMBOLS:
        out.append("")
        verdict, total, aligned, lines = analyze_symbol(sym)
        out.extend(lines)
        d = digits_for(sym)

        # For dashboard
        dashboard.append((sym, verdict, total, aligned))

    # ── SUMMARY DASHBOARD ──
    out.append("")
    out.append("=" * 80)
    out.append(f"  DASHBOARD  |  {now}")
    out.append("=" * 80)
    out.append(f"  {'Symbol':<10} {'Signal':<18} {'Score':>6}  {'Alignment':<10}  Action")
    out.append(f"  {'-'*10} {'-'*18} {'-'*6}  {'-'*10}  {'-'*35}")

    best_buy = None
    best_sell = None

    for sym, verdict, total, aligned in dashboard:
        if verdict == "REVERSAL BUY":
            action = ">> REVERSAL LONG (oversold bounce)"
            if best_buy is None or total > best_buy[2]:
                best_buy = (sym, verdict, total, aligned)
        elif verdict == "REVERSAL SELL":
            action = ">> REVERSAL SHORT (overbought reject)"
            if best_sell is None or total < best_sell[2]:
                best_sell = (sym, verdict, total, aligned)
        elif "BUY" in verdict:
            action = ">> ENTER LONG"
            if best_buy is None or total > best_buy[2]:
                best_buy = (sym, verdict, total, aligned)
        elif "SELL" in verdict:
            action = ">> ENTER SHORT"
            if best_sell is None or total < best_sell[2]:
                best_sell = (sym, verdict, total, aligned)
        else:
            action = "   Wait"

        out.append(f"  {sym:<10} {verdict:<18} {total:>+6}  {aligned:<10}  {action}")

    # ── TOP PICK ──
    out.append("")
    out.append("-" * 80)
    if best_buy or best_sell:
        picks = []
        if best_buy:
            picks.append(f"BUY {best_buy[0]} (score {best_buy[2]:+d}, {best_buy[3]})")
        if best_sell:
            picks.append(f"SELL {best_sell[0]} (score {best_sell[2]:+d}, {best_sell[3]})")
        out.append(f"  TOP PICKS:  {' | '.join(picks)}")
    else:
        out.append(f"  NO CLEAR TRADES RIGHT NOW -- ALL MIXED/NEUTRAL")
    out.append("-" * 80)

    next_time = datetime.fromtimestamp(time.time() + INTERVAL).strftime("%H:%M:%S")
    out.append(f"  Next scan at {next_time}")
    out.append("=" * 80)

    return "\n".join(out)


# ── Main ───────────────────────────────────────────────────────────
def main():
    print("")
    print("  +======================================================+")
    print("  |   LIVE TRADING SIGNAL AGENT v2                      |")
    print("  |   + Oversold/Overbought Veto                        |")
    print("  |   + Mean Reversion Detection                        |")
    print("  |   + Exhaustion Protection                           |")
    print("  |   Symbols: XAGUSD XAUUSD BTCUSD ETHUSD UKOIL USOIL|")
    print("  |   Refresh: Every 5 minutes                          |")
    print("  |   Press Ctrl+C to stop                              |")
    print("  +======================================================+")
    print("")

    if not mt5.initialize():
        print("  FAILED to connect to MT5. Is the terminal running?")
        sys.exit(1)

    scan_num = 0
    try:
        while True:
            scan_num += 1
            output = run_scan(scan_num)
            print(output)
            sys.stdout.flush()

            for remaining in range(INTERVAL, 0, -1):
                m, s = divmod(remaining, 60)
                print(f"\r  Next scan in {m:02d}:{s:02d}  ", end="", flush=True)
                time.sleep(1)
            print("")

    except KeyboardInterrupt:
        print("\n\n  Agent stopped.")
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
