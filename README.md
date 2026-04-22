# Financial Trading Agent

A professional-grade automated trading agent for **Gold (XAUUSD)**, **Silver (XAGUSD)**, **Bitcoin (BTCUSD)**, and **Ethereum (ETHUSD)** on MetaTrader 5 at 100x leverage.

Built for the **Funding Pips** prop firm challenge with hardcoded safety limits to protect your capital.

---

## Table of Contents

- [Quick Start](#quick-start)
- [Installation](#installation)
- [Configuration](#configuration)
- [Commands](#commands)
- [Example Outputs](#example-outputs)
- [Trading Strategies](#trading-strategies)
- [Risk Management](#risk-management)
- [Safety Features](#safety-features)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [FAQ](#faq)

---

## Quick Start

```bash
# 1. Install dependencies
cd financial-agent
pip install -r requirements.txt

# 2. Run interactive setup (MT5 credentials, risk params)
python bin/cli.py config --init

# 3. Check your account status
python bin/cli.py status

# 4. Analyze Silver
python bin/cli.py analyze XAGUSD

# 5. Start monitoring all symbols
python bin/cli.py watch

# 6. Place a manual trade
python bin/cli.py trade XAGUSD --buy --lot 0.02 --sl 29.50 --tp 30.80
```

---

## Installation

### Requirements

- **Python 3.13+** (required for MetaTrader5 API)
- **Windows OS** (MT5 Python API is Windows-only)
- **MetaTrader 5 Terminal** installed and running
- A **Funding Pips** account (or any MT5 broker)

### Steps

```bash
# Clone or navigate to the project
cd financial-agent

# Create a virtual environment (recommended)
python -m venv venv
venv\Scripts\activate

# Install all dependencies
pip install -r requirements.txt

# (Optional) Install as a package for system-wide access
pip install -e .
```

### Dependencies

| Package | Purpose |
|---------|---------|
| `MetaTrader5` | Connect to MT5, fetch data, place orders |
| `pandas` | Data manipulation for candle data |
| `pandas-ta` | Technical indicators (EMA, RSI, MACD, BB, ATR) |
| `numpy` | Numerical computations |
| `click` | CLI framework |
| `rich` | Colored console output, tables, panels |
| `pyyaml` | Configuration file handling |
| `python-dotenv` | Load credentials from `.env` file |
| `pytz` | Timezone handling |

---

## Configuration

### Option 1: Interactive Setup (Recommended)

```bash
python bin/cli.py config --init
```

This walks you through:
1. MT5 login credentials
2. Trading mode (alert vs auto)
3. Risk parameters
4. Prop firm phase
5. Default lot size
6. Connection test

### Option 2: Environment Variables

Create a `.env` file (copy from `.env.example`):

```env
MT5_LOGIN=12345678
MT5_PASSWORD=your_password
MT5_SERVER=FundingPips-Server
TRADING_MODE=alert
DAILY_LOSS_LIMIT=250
MAX_DRAWDOWN=500
```

### Option 3: YAML Config File

Config is stored at `~/.financial-agent/config.yaml`. You can edit it directly or use:

```bash
# View all config
python bin/cli.py config --show

# Set a specific value
python bin/cli.py config --set trading.mode auto
python bin/cli.py config --set risk.daily_loss_limit 200

# Get a specific value
python bin/cli.py config --get risk.daily_loss_limit
```

### Trading Modes

| Mode | Behavior |
|------|----------|
| **`alert`** (default) | Analyzes markets, prints signals with exact entry/SL/TP for you to place manually |
| **`auto`** (opt-in) | Places orders directly on MT5 — still requires confirmation prompt before each trade |

---

## Commands

### `config` — Setup & Configuration

```bash
# Interactive setup wizard
python bin/cli.py config --init

# Show all current settings
python bin/cli.py config --show

# Get a specific setting
python bin/cli.py config --get risk.daily_loss_limit

# Set a specific setting
python bin/cli.py config --set trading.default_lot_size 0.03
python bin/cli.py config --set prop_firm.phase master
```

### `status` — Account & Risk Overview

```bash
python bin/cli.py status
```

Shows:
- Account balance, equity, floating P&L
- Daily P&L and remaining risk budget
- Drawdown tracking
- Open position count
- Prop firm phase progress (student/master/real)
- Anti-revenge guard state (consecutive losses, cooldown, lot reduction)

### `analyze` — Full Multi-Timeframe Analysis

```bash
# Analyze Silver
python bin/cli.py analyze XAGUSD

# Analyze Gold (also accepts aliases)
python bin/cli.py analyze GOLD

# Analyze Bitcoin
python bin/cli.py analyze BTC
```

Runs a comprehensive analysis across 6 timeframes (M1, M5, M15, H1, H4, D1) and shows:

- **Per-timeframe bias** with RSI, MACD histogram, EMA values
- **Support & Resistance** levels (pivot-based, clustered)
- **Market Structure** — trend direction (HH/HL or LH/LL), Break of Structure, Change of Character
- **Fibonacci** retracement levels and golden pocket (61.8%-78.6%) detection
- **Smart Money Concepts** score — order blocks, fair value gaps, liquidity sweeps
- **Divergence** detection — RSI and MACD divergence
- **Candlestick patterns** — engulfing, pin bars, doji, morning/evening star

**Symbol aliases**: `SILVER`/`XAG` = XAGUSD, `GOLD`/`XAU` = XAUUSD, `BTC` = BTCUSD, `ETH` = ETHUSD

### `trade` — Place a Trade

```bash
# Manual trade with explicit parameters
python bin/cli.py trade XAGUSD --buy --lot 0.02 --sl 29.50 --tp 30.80
python bin/cli.py trade XAUUSD --sell --lot 0.01 --sl 2050 --tp 2010

# Auto-generate signal and trade (requires auto mode)
python bin/cli.py trade XAGUSD --auto

# Just see the signal without trading
python bin/cli.py trade XAGUSD
```

**Manual trade flow:**
1. Shows entry price (current ask/bid)
2. Validates against all risk rules
3. Asks for confirmation before placing
4. Places order with slippage buffer on SL

**Auto trade flow:**
1. Runs full multi-timeframe analysis
2. Generates signal with entry/SL/TP
3. Runs all filters (spread, volatility, session, time)
4. Validates against risk manager
5. Asks for confirmation (even in auto mode)
6. Places order

### `watch` — Continuous Monitoring

```bash
# Watch all configured symbols (default: XAGUSD, XAUUSD, BTCUSD, ETHUSD)
python bin/cli.py watch

# Watch specific symbols
python bin/cli.py watch -s XAGUSD -s XAUUSD

# Custom scan interval (default: 30 seconds)
python bin/cli.py watch -i 60

# Auto-trade on strong signals (requires auto mode in config)
python bin/cli.py watch --auto

# Press Ctrl+C to stop
```

Each scan cycle:
1. Checks risk state (blocks if daily limit hit or max positions reached)
2. Generates signals for each symbol
3. Displays alerts for any actionable signals
4. In auto mode: places trades that pass all filters and risk checks

### `positions` — View & Manage Positions

```bash
# View all open positions
python bin/cli.py positions

# Close a specific position by ticket number
python bin/cli.py positions --close 12345678

# EMERGENCY: Close ALL open positions immediately
python bin/cli.py positions --close-all
```

Shows: ticket, symbol, direction, lot size, open/current price, SL, TP, floating P&L.

### `history` — Trade History

```bash
# Last 7 days (default)
python bin/cli.py history

# Last 30 days
python bin/cli.py history --days 30
```

Shows: all closed trades with P&L, commissions, net profit, win rate.

---

## Example Outputs

### `status` command

```
$ python bin/cli.py status

╭──────────────────── Account Status ────────────────────╮
│                                                        │
│  Login:       12345678                                 │
│  Server:      FundingPips-Server                       │
│  Balance:     $5,000.00                                │
│  Equity:      $5,012.45                                │
│  Floating:    +$12.45                                  │
│                                                        │
│  Daily P&L:   +$38.20                                  │
│  Remaining:   $211.80 / $250.00                        │
│  Drawdown:    $0.00 / $500.00                          │
│  Positions:   1 / 3                                    │
│                                                        │
│  Phase:       Student                                  │
│  Progress:    $38.20 / $400.00 (9.6%)                  │
│                                                        │
│  Revenge Guard: OK                                     │
│  Consecutive Losses: 0 | Lot Multiplier: 1.0x          │
│                                                        │
╰────────────────────────────────────────────────────────╯
```

### `analyze` command

```
$ python bin/cli.py analyze XAGUSD

══════════════════ XAGUSD Analysis ══════════════════

  Timeframe Breakdown
  ───────────────────
  [D1]  BULLISH  (score: +8)   EMA 9>21>50 | RSI: 55 | MACD bull+rising
  [H4]  BULLISH  (score: +6)   EMA 9>21    | RSI: 52 | MACD bull+flat
  [H1]  BULLISH  (score: +4)   Price>EMAs  | RSI: 48 | MACD bull+rising
  [M15] BUY      (score: +5)   Pullback to EMA21 | RSI: 42 | MACD crossover
  [M5]  BUY      (score: +3)   At EMA50    | RSI: 38 | MACD bull+rising
  [M1]  NEUTRAL  (score: +1)   Consolidating | RSI: 45

  Overall Bias: BULLISH (weighted: +5.8)

  Support & Resistance
  ────────────────────
  R3: 31.25    R2: 30.95    R1: 30.68
  Pivot: 30.42
  S1: 30.15    S2: 29.88    S3: 29.58

  Market Structure: BULLISH (HH/HL sequence)
  Break of Structure (BoS) confirmed at 30.55 (bullish)
  No Change of Character detected

  Smart Money Concepts
  ────────────────────
  Bullish Order Block: 30.05 - 30.12 (unmitigated)
  Fair Value Gaps: 2 detected
    FVG 1: 30.18 - 30.25 (bullish, unfilled)
    FVG 2: 30.42 - 30.48 (bullish, partially filled)
  Liquidity Sweep: None detected

  Fibonacci Levels (Swing Low: 29.58 → Swing High: 31.25)
  ────────────────────────────────────────────────────────
  38.2%:  30.61
  50.0%:  30.42
  61.8%:  30.22  ◄ Golden Pocket
  78.6%:  29.94  ◄ Golden Pocket
  Price is IN the golden pocket zone

  Divergence: Bullish RSI divergence on M15
  Candlestick: Bullish engulfing on M15

  ╭──────────────────── SIGNAL ─────────────────────╮
  │                                                  │
  │  >>> BUY XAGUSD                                  │
  │                                                  │
  │  Entry:      30.12                               │
  │  Stop Loss:  29.50  (risk: $0.62)                │
  │  Take Profit: 31.36  (reward: $1.24)             │
  │  R:R Ratio:  1:2.0                               │
  │  Lot Size:   0.02                                │
  │  Risk:       $12.40                              │
  │                                                  │
  │  Confluence:  72% (STRONG)                       │
  │  Factors:    8/10 aligned                        │
  │                                                  │
  ╰──────────────────────────────────────────────────╯
```

### `watch` command

```
$ python bin/cli.py watch -s XAGUSD -s XAUUSD -i 30

  Watching: XAGUSD, XAUUSD | Interval: 30s | Mode: alert
  Press Ctrl+C to stop

  ─── Scan #1 at 14:23:15 UTC (London-NY Overlap) ───

  XAGUSD:  BUY signal @ 30.12 | SL: 29.50 | TP: 31.36 | Conf: 72%
           + D1/H4 bullish, golden pocket, bullish engulfing on M15
           + Filters: Spread OK (0.03) | Volatility normal | Session PRIME

  XAUUSD:  No signal — price mid-range, no confluence zone
           RSI: 51 | No divergence | No patterns

  Positions: 0/3 | Daily P&L: $0.00 | Budget: $250.00

  ─── Scan #2 at 14:23:45 UTC (London-NY Overlap) ───

  XAGUSD:  BUY signal persists @ 30.10 | Conf: 74% (strengthening)
  XAUUSD:  Approaching support at 2,015 — watching for entry

  ─── Scan #3 at 14:24:15 UTC (London-NY Overlap) ───

  XAGUSD:  In position (BUY ticket #12345678 | P&L: +$4.20)
           Trailing: SL at 29.50 (waiting for 1R breakeven)
  XAUUSD:  BUY signal @ 2,015.80 | SL: 2,010.00 | TP: 2,027.40 | Conf: 68%
           + H4 bullish, FVG fill at 2,015, pin bar on M5
```

### `positions` command

```
$ python bin/cli.py positions

╭───────────────── Open Positions ──────────────────╮
│                                                    │
│  #12345678  XAGUSD  BUY   0.02 lots               │
│  Opened:    30.12  →  Current: 30.35               │
│  SL: 30.12 (breakeven)  TP: 31.36                  │
│  P&L: +$4.60                                       │
│                                                    │
│  #12345679  XAUUSD  BUY   0.01 lots               │
│  Opened:    2015.80  →  Current: 2018.40            │
│  SL: 2010.00  TP: 2027.40                           │
│  P&L: +$2.60                                       │
│                                                    │
│  Total Floating: +$7.20  |  Positions: 2/3         │
╰────────────────────────────────────────────────────╯
```

### `history` command

```
$ python bin/cli.py history --days 7

╭──────────────── Trade History (7 days) ────────────────╮
│                                                        │
│  Date        Symbol   Dir   Lot   Entry   Close   P&L  │
│  ──────────  ───────  ────  ────  ──────  ──────  ──── │
│  2026-04-21  XAGUSD   BUY  0.02  29.85   30.48  +$12.60│
│  2026-04-21  XAUUSD   BUY  0.01  2008.5  2022.1 +$13.60│
│  2026-04-20  XAGUSD  SELL  0.02  30.92   30.55  +$7.40 │
│  2026-04-19  BTCUSD   BUY  0.01  41500   42150  +$6.50 │
│  2026-04-19  XAGUSD   BUY  0.02  29.60   29.42  -$3.60 │
│  2026-04-18  XAUUSD  SELL  0.01  2045.0  2052.0 -$7.00 │
│                                                        │
│  Summary                                               │
│  ──────────────────────────────────────                 │
│  Total Trades: 6  |  Wins: 4  |  Losses: 2             │
│  Win Rate: 66.7%                                       │
│  Gross P&L: +$29.50                                    │
│  Commissions: -$4.20                                   │
│  Net P&L: +$25.30                                      │
│                                                        │
╰────────────────────────────────────────────────────────╯
```

### Anti-Revenge Guard in Action

```
$ python bin/cli.py status

  ...
  Revenge Guard: ACTIVE — COOLDOWN
  Consecutive Losses: 3 | Lot Multiplier: 0.25x
  Cooldown: 18 minutes remaining
  Next lot size: 0.005 (reduced from 0.02)
  Reason: 3 consecutive losses triggered 30-min cooldown
  ...

$ python bin/cli.py trade XAGUSD --auto

  ✗ BLOCKED: Anti-revenge cooldown active
  → 3 consecutive losses detected
  → Trading locked for 18 more minutes
  → Lot will be reduced to 0.005 when cooldown ends
  → Take a break. Review your journal. Come back fresh.
```

### Standalone Scanner (`agent_pro.py`)

```
$ python agent_pro.py

  ══════ Pro Strategist v7 — 1-min scan ══════
  Symbols: XAGUSD, XAUUSD, BTCUSD, ETHUSD, USOIL, UKOIL

  ─── 14:30:01 UTC ───

  XAGUSD  ★ STRONG BUY
  ├─ Entry: 30.12 (FVG fill at 30.10-30.18)
  ├─ SL: 29.50 | TP1: 30.74 (1R) | TP2: 31.36 (2R)
  ├─ Lot: 0.02 (risk: $12.40)
  ├─ Confluence: 78% — 9/10 factors aligned
  └─ Edge: Golden pocket + bullish OB + RSI divergence

  XAUUSD  ○ WAIT
  ├─ Bias: Bullish but no entry zone
  └─ Watching: support at 2,015 for long setup

  BTCUSD  ○ NEUTRAL
  └─ Ranging 41,800-42,400 — no directional bias

  ETHUSD  ▼ WEAK SELL
  ├─ Below VWAP, H4 bearish
  └─ Conf: 52% — below 60% threshold, skipping

  USOIL   ○ WAIT
  UKOIL   ○ WAIT

  Next scan in 60s...
```

---

## Trading Strategies

The agent uses a **layered confluence system** — no trade is taken unless multiple independent strategies agree. Each layer adds confidence:

### Layer 1: Multi-Timeframe Trend (Foundation)

**What:** Checks the trend direction across 6 timeframes with weighted scoring.

| Timeframe | Weight | Purpose |
|-----------|--------|---------|
| D1 | 30% | Primary trend direction |
| H4 | 25% | Trend confirmation |
| H1 | 20% | Intermediate trend |
| M15 | 15% | Entry timing |
| M5 | 7% | Fine-tuned entry |
| M1 | 3% | Noise filter |

**Rule:** Only trade in the direction of the higher timeframe trend (D1 + H4). If D1 is bullish and H4 is bullish, only look for BUY signals.

### Layer 2: Market Structure Analysis

**What:** Identifies the sequence of Higher Highs / Higher Lows (uptrend) or Lower Highs / Lower Lows (downtrend).

- **Break of Structure (BoS):** Price breaks a key swing level in the trend direction — confirms continuation
- **Change of Character (ChoCH):** First break against the prevailing trend — signals potential reversal

**Rule:** Only enter trades aligned with the current market structure. A ChoCH is a strong warning to wait.

### Layer 3: Smart Money Concepts (Institutional Trading)

**What:** Identifies where large institutional traders are placing orders:

- **Order Blocks:** The last opposing candle before a major price move. Price often returns to these zones before continuing.
- **Fair Value Gaps (FVG):** Three-candle patterns where the middle candle creates an unfilled price gap — these gaps often get filled.
- **Liquidity Sweeps:** When price briefly pierces above/below a swing high/low to grab stop losses, then reverses. This is a strong entry signal.

**Rule:** Enter trades when price returns to an unmitigated order block or fills a fair value gap in the trend direction.

### Layer 4: Fibonacci Retracement

**What:** Calculates key Fibonacci levels (38.2%, 50%, 61.8%, 78.6%) between swing high and swing low.

- **Golden Pocket (61.8% - 78.6%):** The highest-probability reversal zone. If price retraces to this zone and holds, it's a strong entry signal.
- **Fibonacci Extensions (127.2%, 161.8%):** Used as take-profit targets beyond the original swing range.

**Rule:** Best entries happen at the 61.8%-78.6% golden pocket with confluence from other signals. SL below the swing low, TP at Fibonacci extensions.

### Layer 5: VWAP & Volume Analysis

**What:** Volume Weighted Average Price — the price level where 50% of volume traded above and 50% below. Institutions use VWAP as their benchmark.

- **Above VWAP:** Bullish bias (institutions buying)
- **Below VWAP:** Bearish bias (institutions selling)
- **At VWAP:** High-probability bounce zone

**Volume Profile** identifies the Point of Control (most traded price level) and Value Area (where 70% of trading volume occurred).

**Rule:** Buy near/below VWAP in an uptrend. Sell near/above VWAP in a downtrend.

### Layer 6: RSI & MACD Divergence

**What:** When price makes a new high/low but the indicator doesn't confirm it, signaling weakening momentum:

- **Regular Bullish Divergence:** Price makes lower low, RSI makes higher low = potential reversal up
- **Regular Bearish Divergence:** Price makes higher high, RSI makes lower high = potential reversal down
- **Hidden Divergence:** Trend continuation signal

**Rule:** Divergence is a powerful confirmation when it appears at a confluence zone (Fibonacci level + order block + support). Never trade divergence alone.

### Layer 7: Candlestick Pattern Confirmation

**What:** Entry trigger patterns at key levels:

| Pattern | Signal | Strength |
|---------|--------|----------|
| Bullish Engulfing | BUY | Strong |
| Bearish Engulfing | SELL | Strong |
| Morning Star | BUY | Very Strong |
| Evening Star | SELL | Very Strong |
| Bullish Pin Bar | BUY | Medium |
| Bearish Pin Bar | SELL | Medium |
| Doji | Indecision | Needs confirmation |

**Rule:** Candlestick patterns are used ONLY as final confirmation at zones identified by other strategies — never traded in isolation.

### Layer 8: Session-Based Timing

**What:** Different assets move best during specific trading sessions:

| Session | Hours (UTC) | Best For |
|---------|-------------|----------|
| Asian | 00:00-09:00 | Range formation (avoid entries for metals) |
| London | 07:00-16:00 | Gold/Silver primary moves |
| New York | 13:00-22:00 | Gold peak volatility |
| **London-NY Overlap** | **13:00-16:00** | **PRIME TIME for metals** |

**Rule:** For Gold/Silver, only enter during London or New York sessions. The London-NY overlap (13:00-16:00 UTC) has the highest quality signals. Crypto trades 24/7 but sees peak volume during US hours.

### Layer 9: Technical Indicators

Standard indicators used as supporting evidence:

- **EMA 9/21/50:** Fast/Slow/Trend — alignment confirms direction
- **SMA 200:** Long-term trend filter (price above = bullish)
- **RSI 14:** Overbought (>70) / Oversold (<30) zones
- **MACD (12,26,9):** Histogram direction and crossovers
- **Bollinger Bands (20,2):** Price near bands = potential reversal
- **ATR 14:** Volatility measurement for SL/TP sizing

### The Confluence Scoring System

All 10 factors are combined into a single weighted score (0.0 to 1.0):

| Factor | Weight | What It Checks |
|--------|--------|----------------|
| Overall Bias | 2.5 | Multi-TF trend direction |
| Higher TF Trend | 2.5 | D1 + H4 alignment |
| Lower TF Entry | 1.5 | M15 + M5 pullback to EMA |
| RSI | 1.5 | Overbought/oversold confirmation |
| MACD | 1.5 | Momentum and histogram direction |
| S/R Proximity | 1.5 | Distance to support/resistance |
| Market Structure | 2.0 | HH/HL/LH/LL + BoS/ChoCH |
| Smart Money | 1.5 | Order blocks, FVGs, sweeps |
| Fibonacci | 1.5 | Golden pocket proximity |
| Divergence + Candles | 1.5 | RSI/MACD divergence + patterns |

**Minimum confluence required: 60%.** Trades below this threshold are rejected. Scores above 75% are considered strong signals.

---

## Risk Management

### Hard Limits (Cannot Be Bypassed)

| Protection | Limit | What Happens |
|-----------|-------|--------------|
| Daily Loss Cap | $250 | Trading halted for the rest of the day |
| Max Drawdown | $500 | All trading locked, emergency close recommended |
| Max Positions | 3 | No new trades until one closes |
| Min R:R Ratio | 1:2 | Signals with reward < 2x risk are rejected |
| Slippage Buffer | $15 | Added to every risk calculation for safety |
| Max Trades/Day | 8 | Prevents overtrading |

### Anti-Revenge Trading System

This is the most important safety feature. It prevents the emotional spiral that destroys accounts:

| Rule | Trigger | Action |
|------|---------|--------|
| Consecutive Loss Limit | 3 losses in a row | Trading halted for 30 minutes |
| Lot Size Reduction | After each loss | Lot halved (0.02 -> 0.01 -> 0.005) |
| Daily Trade Limit | 8 trades | No more trades that day |
| Auto-Reset | Win after losses | Consecutive counter resets, full lot restored |

**This system is HARDCODED and cannot be disabled at runtime** — preventing you from turning it off during emotional moments.

### Trailing Stop System

Once a trade is open, it's managed with a three-tier system:

1. **Break-Even at 1R:** When the trade moves 1x the risk distance in profit, stop loss is moved to entry price. The trade is now risk-free.

2. **Partial Take-Profit:**
   - Close 33% at 1R (lock in initial profit)
   - Close 33% at 2R (secure more profit)
   - Let remaining 34% run with trailing stop

3. **ATR Trailing Stop:** The remaining position trails at 2x ATR behind the current price. The stop only moves in the profitable direction — never backwards.

### Prop Firm Phase Tracking

| Phase | Profit Target | Daily Loss Limit | Max Drawdown |
|-------|--------------|-----------------|--------------|
| Student | $400 | $250 | $500 |
| Master | $300 | $250 | $500 |
| Real (Funded) | None | $250 | $500 |

The agent tracks your progress and displays how close you are to passing each phase.

---

## Safety Features Summary

| Feature | How It Works |
|---------|-------------|
| Alert mode by default | You must explicitly enable auto-trading |
| Confirmation prompts | Even in auto mode, each trade requires a Y/N confirmation |
| Daily loss hard stop | Trading locks automatically at -$250 daily |
| Max drawdown lockout | Trading locks if equity drops below $4,500 |
| Anti-revenge cooldown | 30-minute cooldown after 3 consecutive losses |
| Progressive lot reduction | Lot size halves after each consecutive loss |
| Session filtering | Blocks metals trades during Asian session |
| Spread filtering | Rejects trades when spread is abnormally wide |
| Volatility filtering | Rejects trades during extreme volatility |
| R:R enforcement | Every signal must have minimum 1:2 reward-to-risk |
| Slippage buffer | $15 safety margin built into every risk calculation |
| Complete audit trail | Every decision logged to `~/.financial-agent/logs/` |
| Emergency close-all | `positions --close-all` closes everything instantly |

---

## Project Structure

```
financial-agent/
├── README.md                          # This file
├── requirements.txt                   # Python dependencies
├── setup.py                           # Package setup
├── .env.example                       # Environment variable template
├── .gitignore                         # Git ignore rules
├── bin/
│   └── cli.py                         # CLI entrypoint
├── src/
│   ├── config/
│   │   ├── settings.py                # YAML config loader
│   │   └── defaults.py                # Default values
│   ├── mt5/
│   │   ├── connection.py              # MT5 init/login/shutdown
│   │   ├── data.py                    # OHLCV candle fetching
│   │   ├── orders.py                  # Place/close/modify orders
│   │   ├── account.py                 # Balance, P&L, positions
│   │   └── symbols.py                 # Symbol info, filling modes
│   ├── analysis/
│   │   ├── indicators.py              # EMA, SMA, RSI, MACD, BB, ATR
│   │   ├── support_resistance.py      # Pivot-based S/R detection
│   │   ├── multi_timeframe.py         # Weighted multi-TF analysis
│   │   ├── fibonacci.py               # Fib retracements & extensions
│   │   ├── candlestick_patterns.py    # Engulfing, pin bars, stars
│   │   ├── divergence.py              # RSI & MACD divergence
│   │   ├── market_structure.py        # HH/HL/LH/LL, BoS, ChoCH
│   │   ├── smart_money.py             # Order blocks, FVGs, sweeps
│   │   └── vwap.py                    # VWAP & Volume Profile
│   ├── strategy/
│   │   ├── signals.py                 # Signal generation engine
│   │   ├── confluence.py              # 10-factor confluence scorer
│   │   ├── filters.py                 # Spread/volatility/time/session
│   │   └── session.py                 # Trading session detection
│   ├── risk/
│   │   ├── manager.py                 # SAFETY-CRITICAL: trade gate
│   │   ├── position_sizer.py          # Lot calculator with buffer
│   │   ├── prop_firm.py               # Funding Pips phase rules
│   │   ├── anti_revenge.py            # Consecutive loss protection
│   │   └── trailing_stop.py           # ATR trail, breakeven, partial TP
│   ├── alerts/
│   │   └── console.py                 # Colored console alerts
│   ├── commands/
│   │   ├── config_cmd.py              # config command
│   │   ├── status.py                  # status command
│   │   ├── analyze.py                 # analyze command
│   │   ├── trade.py                   # trade command
│   │   ├── watch.py                   # watch command
│   │   ├── positions.py               # positions command
│   │   └── history.py                 # history command
│   └── utils/
│       ├── constants.py               # All constants and defaults
│       ├── logger.py                  # Logging setup
│       └── formatting.py             # Rich formatting utilities
└── tests/
    ├── test_risk_manager.py           # Risk manager tests
    ├── test_indicators.py             # Indicator math tests
    └── test_position_sizer.py         # Position sizing tests
```

---

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run specific test file
pytest tests/test_risk_manager.py -v

# Run with coverage
pytest tests/ --cov=src -v
```

Tests use **mocks** for the MT5 API so they can run without a live connection.

### What's Tested

- **Risk Manager:** Daily loss limits, drawdown caps, position limits, R:R validation, trading locks
- **Indicators:** EMA, SMA, RSI, MACD, Bollinger Bands, ATR mathematical correctness
- **Position Sizer:** Lot calculations, slippage buffer deduction, min/max clamping

---

## Logs & Audit Trail

All logs are stored at `~/.financial-agent/logs/`:

| Log File | Contents |
|----------|----------|
| `YYYY-MM-DD.log` | Full application log for each day |
| `trades.log` | Trade-specific audit trail (entries, exits, risk checks) |

Every trade decision — approved, rejected, filled, or failed — is logged with timestamps and full context.

---

## FAQ

**Q: Can the agent trade without my confirmation?**
A: In alert mode (default), it never places trades. In auto mode, it still asks for confirmation before each trade. There is no "fully autonomous" mode — by design.

**Q: What happens if I lose $250 in a day?**
A: Trading is automatically locked. No more trades can be placed until the next day. The lockout cannot be bypassed.

**Q: What if my internet disconnects during a trade?**
A: SL and TP are placed on the broker's server when the order is sent. They execute even if your connection drops.

**Q: Can I use this with other brokers?**
A: Yes, any MT5 broker. Just change the server in config. The prop firm rules are configurable.

**Q: Why does the agent sometimes skip signals?**
A: The 10-factor confluence system is intentionally strict. It rejects trades that don't have enough confirmation across multiple strategies. This reduces the number of trades but significantly increases win rate.

**Q: What's the golden pocket?**
A: The Fibonacci zone between 61.8% and 78.6% retracement. Historically, this is where institutional traders accumulate positions, making it the highest-probability reversal zone.

**Q: Why can't I disable the anti-revenge system?**
A: By design. The anti-revenge guard is hardcoded specifically to prevent you from disabling it during emotional moments — which is exactly when you'd want to disable it, and exactly when you shouldn't.

---

## Disclaimer

This software is for **educational purposes** and to assist with your own trading decisions. It does not guarantee profits. Trading involves significant risk of loss. Always understand the risks before trading with real money. The anti-revenge trading system and risk limits are there to help protect your capital, but no system can eliminate all risk.

---

*Built with Python 3.13, MetaTrader5 API, pandas-ta, click, and Rich*
