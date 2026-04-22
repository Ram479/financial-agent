"""Real-time XAGUSD signal monitor — prints BUY/SELL with exact levels."""

import MetaTrader5 as mt5
import pandas as pd
import time
from datetime import datetime
import pytz

mt5.initialize()
mt5.login(login=11743999, password="lB*1WY_%4", server="FundingPips2-SIM")

sym = mt5.symbol_info("XAGUSD")
CONTRACT = sym.trade_contract_size  # 5000
LOT = 0.02
MAX_RISK_DOLLARS = 45


def get_indicators():
    m1 = pd.DataFrame(mt5.copy_rates_from_pos("XAGUSD", mt5.TIMEFRAME_M1, 0, 200))
    m5 = pd.DataFrame(mt5.copy_rates_from_pos("XAGUSD", mt5.TIMEFRAME_M5, 0, 100))
    m15 = pd.DataFrame(mt5.copy_rates_from_pos("XAGUSD", mt5.TIMEFRAME_M15, 0, 60))

    for df in [m1, m5, m15]:
        df["time"] = pd.to_datetime(df["time"], unit="s")
        df["ema9"] = df["close"].ewm(span=9).mean()
        df["ema21"] = df["close"].ewm(span=21).mean()
        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / loss
        df["rsi"] = 100 - (100 / (1 + rs))

    return m1, m5, m15


def find_signal(m1, m5, m15, bid, ask):
    l1 = m1.iloc[-1]
    l5 = m5.iloc[-1]
    l15 = m15.iloc[-1]
    p1 = m1.iloc[-2]

    m1_bull = l1["ema9"] > l1["ema21"]
    m5_bull = l5["ema9"] > l5["ema21"]
    m15_bull = l15["ema9"] > l15["ema21"]

    m1_ema_cross_up = l1["ema9"] > l1["ema21"] and p1["ema9"] <= p1["ema21"]
    m1_ema_cross_dn = l1["ema9"] < l1["ema21"] and p1["ema9"] >= p1["ema21"]

    m1_rsi = l1["rsi"]
    m5_rsi = l5["rsi"]

    m1_20 = m1.tail(20)
    recent_high = m1_20["high"].max()
    recent_low = m1_20["low"].min()

    m5_10 = m5.tail(10)
    m5_high = m5_10["high"].max()
    m5_low = m5_10["low"].min()

    # Count streaks
    last5 = m1.tail(5)
    green_streak = 0
    for _, c in last5.iloc[::-1].iterrows():
        if c["close"] > c["open"]:
            green_streak += 1
        else:
            break
    red_streak = 0
    for _, c in last5.iloc[::-1].iterrows():
        if c["close"] < c["open"]:
            red_streak += 1
        else:
            break

    # === BUY SCORE ===
    buy_score = 0
    buy_reasons = []

    if m15_bull:
        buy_score += 2
        buy_reasons.append("M15 bull")
    if m5_bull:
        buy_score += 2
        buy_reasons.append("M5 bull")
    if m1_bull:
        buy_score += 1
        buy_reasons.append("M1 bull")
    if m1_ema_cross_up:
        buy_score += 2
        buy_reasons.append("M1 EMA CROSS UP")
    if m1_rsi < 35:
        buy_score += 2
        buy_reasons.append("M1 RSI oversold ({:.0f})".format(m1_rsi))
    elif m1_rsi < 45:
        buy_score += 1
        buy_reasons.append("M1 RSI low ({:.0f})".format(m1_rsi))
    if green_streak >= 3:
        buy_score += 1
        buy_reasons.append("{} green streak".format(green_streak))
    if bid > l1["ema21"] and bid > l1["ema9"]:
        buy_score += 1
        buy_reasons.append("price > EMAs")

    # === SELL SCORE ===
    sell_score = 0
    sell_reasons = []

    if not m15_bull:
        sell_score += 2
        sell_reasons.append("M15 bear")
    if not m5_bull:
        sell_score += 2
        sell_reasons.append("M5 bear")
    if not m1_bull:
        sell_score += 1
        sell_reasons.append("M1 bear")
    if m1_ema_cross_dn:
        sell_score += 2
        sell_reasons.append("M1 EMA CROSS DN")
    if m1_rsi > 65:
        sell_score += 2
        sell_reasons.append("M1 RSI overbought ({:.0f})".format(m1_rsi))
    elif m1_rsi > 55:
        sell_score += 1
        sell_reasons.append("M1 RSI high ({:.0f})".format(m1_rsi))
    if red_streak >= 3:
        sell_score += 1
        sell_reasons.append("{} red streak".format(red_streak))
    if bid < l1["ema21"] and bid < l1["ema9"]:
        sell_score += 1
        sell_reasons.append("price < EMAs")

    return {
        "buy_score": buy_score, "buy_reasons": buy_reasons,
        "sell_score": sell_score, "sell_reasons": sell_reasons,
        "m1_rsi": m1_rsi, "m5_rsi": m5_rsi,
        "m5_bull": m5_bull, "m15_bull": m15_bull, "m1_bull": m1_bull,
        "recent_high": recent_high, "recent_low": recent_low,
    }


def calc_levels(direction, bid, ask, s, m1):
    # Use last 7 candles for tighter structure-based SL
    m1_7 = m1.tail(7)
    tight_low = m1_7["low"].min()
    tight_high = m1_7["high"].max()

    if direction == "BUY":
        entry = ask
        sl = tight_low - 0.05  # Below 7-candle low + small buffer
        # Cap max risk distance at 0.40 ($40 on 0.02 lot)
        if entry - sl > 0.40:
            sl = entry - 0.40
        tp_dist = (entry - sl) * 2
        tp = entry + tp_dist
        risk = abs(entry - sl)
    else:
        entry = bid
        sl = tight_high + 0.05  # Above 7-candle high + small buffer
        if sl - entry > 0.40:
            sl = entry + 0.40
        tp_dist = (sl - entry) * 2
        tp = entry - tp_dist
        risk = abs(sl - entry)

    risk_dollars = risk * CONTRACT * LOT
    return entry, sl, tp, risk, risk_dollars


SIGNAL_THRESHOLD = 5
last_signal_time = 0

print("=" * 65)
print("  XAGUSD REAL-TIME MONITOR - Scanning every 15s")
print("  Lot: 0.02 | Max risk: $45 | R:R minimum: 2:1")
print("  Signals print with exact Entry/SL/TP for manual execution")
print("=" * 65)

for scan in range(240):  # ~60 min
    try:
        tick = mt5.symbol_info_tick("XAGUSD")
        bid, ask = tick.bid, tick.ask
        now = datetime.now(pytz.utc).strftime("%H:%M:%S")

        m1, m5, m15 = get_indicators()
        s = find_signal(m1, m5, m15, bid, ask)

        trend = "BULL" if s["m5_bull"] else "BEAR"
        line = "[{}] Bid={:.3f} | M1 RSI={:.0f} | M5 {} | Buy={} Sell={}".format(
            now, bid, s["m1_rsi"], trend, s["buy_score"], s["sell_score"]
        )

        # BUY SIGNAL
        if s["buy_score"] >= SIGNAL_THRESHOLD and time.time() - last_signal_time > 120:
            entry, sl, tp, risk, risk_dollars = calc_levels("BUY", bid, ask, s, m1)
            if risk_dollars <= MAX_RISK_DOLLARS and risk_dollars > 5 and entry > sl:
                print(line)
                print("!" * 65)
                print("  >>> BUY SIGNAL <<<  Score: {}/10".format(s["buy_score"]))
                print("  Reasons: {}".format(" | ".join(s["buy_reasons"])))
                print("  Entry: {:.3f} (ask)".format(entry))
                print("  SL:    {:.3f}".format(sl))
                print("  TP:    {:.3f}".format(tp))
                print("  Risk:  ${:.2f} | R:R 1:2".format(risk_dollars))
                print("!" * 65)
                last_signal_time = time.time()
            else:
                print(line + "  [BUY candidate, risk ${:.0f} out of range]".format(risk_dollars))

        # SELL SIGNAL
        elif s["sell_score"] >= SIGNAL_THRESHOLD and time.time() - last_signal_time > 120:
            entry, sl, tp, risk, risk_dollars = calc_levels("SELL", bid, ask, s, m1)
            if risk_dollars <= MAX_RISK_DOLLARS and risk_dollars > 5 and entry < sl:
                print(line)
                print("!" * 65)
                print("  >>> SELL SIGNAL <<<  Score: {}/10".format(s["sell_score"]))
                print("  Reasons: {}".format(" | ".join(s["sell_reasons"])))
                print("  Entry: {:.3f} (bid)".format(entry))
                print("  SL:    {:.3f}".format(sl))
                print("  TP:    {:.3f}".format(tp))
                print("  Risk:  ${:.2f} | R:R 1:2".format(risk_dollars))
                print("!" * 65)
                last_signal_time = time.time()
            else:
                print(line + "  [SELL candidate, risk ${:.0f} out of range]".format(risk_dollars))
        else:
            print(line + "  -- no signal")

        # Check open positions
        positions = mt5.positions_get()
        if positions and len(positions) > 0:
            p = positions[0]
            d = "BUY" if p.type == 0 else "SELL"
            print("  ** OPEN: #{} {} {} P&L=${:.2f} **".format(p.ticket, d, p.symbol, p.profit))

        time.sleep(15)

    except Exception as e:
        print("  ERROR: {}".format(e))
        time.sleep(15)

print("\nMonitor ended (60 min limit)")
mt5.shutdown()
