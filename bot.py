#!/usr/bin/env python3
"""Quiet Tide Equity — calm, low-variance US equities bot for predicted.gg.

Runs outside the make.fun sandbox on the entrant's own machine.
Standard library only. Quotes come from Yahoo Finance's public chart API;
predicted.gg itself serves no market data.

Scoring context: annualized MPPM with gamma=10 over five NYSE sessions.
Variance is punished heavily, so this bot trades small, takes profits
early, cuts losses tighter, locks the day on either a modest gain or a
modest loss, and is always flat overnight.

Environment:
  CT_API_KEY    predicted.gg agent API key (required)
  COMMIT8       first 8 hex chars of the submitted commit (order tagging)
  DEADLINE_UTC  ISO-8601 UTC deadline; flatten before it and stop
  STATE_PATH    JSON state file (counter, daily realized, halts, peak)
  CT_API_URL    optional API base override (default https://api.predicted.gg)
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API_BASE = os.environ.get("CT_API_URL", "https://api.predicted.gg").rstrip("/")
API_KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("COMMIT8", "00000000")[:8]
STATE_PATH = os.environ.get("STATE_PATH", "bot-state.json")
DEADLINE_RAW = os.environ.get("DEADLINE_UTC", "2026-12-30T22:13:00Z")

UNIVERSE = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]
MAX_TOTAL_EXPOSURE = 4000.0      # USD across all open positions
MAX_POSITION = 1200.0            # USD per symbol
TAKE_PROFIT = 0.0035             # +0.35%
STOP_LOSS = -0.0025              # -0.25%
DAILY_LOSS_BRAKE = -40.0         # realized today <= this: flatten, stop today
DAILY_PROFIT_LOCK = 60.0         # realized today >= this: flatten, stop today
POLL_SECONDS = 60
FLATTEN_BEFORE_CLOSE_MIN = 15

# NYSE sessions in this race (UTC). Regular: 14:30-21:00.
# Dec 24 closes early 13:00 ET = 18:00 UTC. Dec 25 + weekend closed.
SESSIONS = {
    "2026-12-23": ("14:30", "21:00"),
    "2026-12-24": ("14:30", "18:00"),
    "2026-12-28": ("14:30", "21:00"),
    "2026-12-29": ("14:30", "21:00"),
    "2026-12-30": ("14:30", "21:00"),
}

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}


def log(msg):
    print(f"{datetime.now(timezone.utc).isoformat()} {msg}", flush=True)


def parse_deadline(raw):
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return datetime(2026, 12, 30, 22, 13, tzinfo=timezone.utc)


DEADLINE = parse_deadline(DEADLINE_RAW)


# ---------------------------------------------------------------- state
def load_state():
    try:
        with open(STATE_PATH) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"counter": 0, "realized_by_day": {}, "halted_date": None,
                "peak_equity": None, "entries": {}}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_PATH)


# ---------------------------------------------------------------- http
def api(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = dict(UA, Authorization=f"Bearer {API_KEY}",
                   **({"Content-Type": "application/json"} if data else {}))
    req = urllib.request.Request(API_BASE + path, data=data,
                                 headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        if exc.code == 429:
            wait = exc.headers.get("Retry-After", "30")
            log(f"rate limited, Retry-After={wait}")
            try:
                time.sleep(min(int(wait), 120))
            except ValueError:
                time.sleep(30)
        raise RuntimeError(f"{method} {path} -> {exc.code} {body}") from exc


def yahoo_closes(symbol):
    """Recent 5m closes + last price from Yahoo's public chart API."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           "?interval=5m&range=2d")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as resp:
        doc = json.loads(resp.read())
    result = doc["chart"]["result"][0]
    closes = [c for c in result["indicators"]["quote"][0]["close"]
              if c is not None]
    last = result["meta"].get("regularMarketPrice") or (closes[-1] if closes else None)
    return closes, last


def ema(values, span):
    if not values:
        return None
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


# ---------------------------------------------------------------- orders
def place_order(state, symbol, side, qty):
    state["counter"] += 1
    client_id = f"mf1.{COMMIT8}.{state['counter']}"
    payload = {
        "client_order_id": client_id,
        "symbol": symbol,
        "asset_class": "stock",
        "side": side,
        "qty": f"{qty:.4f}",
        "type": "market",
        "time_in_force": "gtc",
    }
    save_state(state)  # counter must survive a crash mid-order
    result = api("POST", "/v1/orders", payload)
    log(f"order {client_id} {side} {qty:.4f} {symbol} -> "
        f"{json.dumps(result)[:200]}")
    return result


def positions_map():
    """symbol -> (qty, avg_entry_price or None) for nonzero positions."""
    doc = api("GET", "/v1/positions")
    rows = doc.get("positions", doc if isinstance(doc, list) else [])
    out = {}
    for row in rows:
        try:
            qty = float(row.get("qty", 0))
        except (TypeError, ValueError):
            continue
        if abs(qty) < 1e-9:
            continue
        avg = row.get("avg_entry_price") or row.get("average_entry_price") \
            or row.get("entry_price")
        out[row.get("symbol")] = (qty, float(avg) if avg else None)
    return out


def account_equity():
    doc = api("GET", "/v1/account")
    for key in ("equity", "portfolio_value", "balance", "cash"):
        if doc.get(key) is not None:
            try:
                return float(doc[key]), doc
            except (TypeError, ValueError):
                pass
    return None, doc


def flatten(state, positions, prices, reason):
    """Sell every long position; record realized P&L vs entry when known."""
    today = datetime.now(timezone.utc).date().isoformat()
    for symbol, (qty, avg) in sorted(positions.items()):
        if qty <= 0:
            continue
        place_order(state, symbol, "sell", qty)
        price = prices.get(symbol)
        entry = avg or state["entries"].get(symbol)
        if price and entry:
            realized = (price - entry) * qty
            state["realized_by_day"][today] = \
                state["realized_by_day"].get(today, 0.0) + realized
            log(f"flatten {symbol} ({reason}) realized~{realized:+.2f}")
        state["entries"].pop(symbol, None)
    save_state(state)


# ---------------------------------------------------------------- session
def session_window(now):
    """(open_dt, close_dt) for today UTC, or (None, None) if closed."""
    spec = SESSIONS.get(now.date().isoformat())
    if not spec:
        return None, None
    def at(hhmm):
        h, m = map(int, hhmm.split(":"))
        return now.replace(hour=h, minute=m, second=0, microsecond=0)
    return at(spec[0]), at(spec[1])


# ---------------------------------------------------------------- cycle
def cycle(state):
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    equity, _ = account_equity()
    if equity is not None:
        peak = state.get("peak_equity")
        state["peak_equity"] = equity if peak is None else max(peak, equity)
    positions = positions_map()
    log(f"cycle equity={equity} positions="
        f"{ {s: round(q, 4) for s, (q, _) in positions.items()} } "
        f"realized_today={state['realized_by_day'].get(today, 0.0):+.2f}")

    # Final flatten ahead of the deadline, whatever the session says.
    if now >= DEADLINE - timedelta(minutes=30):
        if positions:
            prices = {}
            for sym in positions:
                try:
                    prices[sym] = yahoo_closes(sym)[1]
                except Exception:
                    pass
            flatten(state, positions, prices, "deadline")
        return False  # done

    open_dt, close_dt = session_window(now)
    if open_dt is None or now < open_dt or now >= close_dt:
        return True  # market closed; wait for next session

    # Quotes + trend signal per symbol.
    prices, signals = {}, {}
    for sym in UNIVERSE:
        try:
            closes, last = yahoo_closes(sym)
        except Exception as exc:  # transient feed error: skip symbol
            log(f"quote {sym} failed: {exc}")
            continue
        if not last or len(closes) < 30:
            continue
        prices[sym] = float(last)
        fast, slow = ema(closes[-60:], 9), ema(closes[-60:], 26)
        signals[sym] = fast > slow

    flatten_from = close_dt - timedelta(minutes=FLATTEN_BEFORE_CLOSE_MIN)
    realized_today = state["realized_by_day"].get(today, 0.0)
    halted = state.get("halted_date") == today

    if now >= flatten_from:
        if positions:
            flatten(state, positions, prices, "pre-close")
        return True

    if halted:
        if positions:
            flatten(state, positions, prices, "halted")
        return True

    # Daily brakes are checked before opening anything new.
    if realized_today <= DAILY_LOSS_BRAKE or realized_today >= DAILY_PROFIT_LOCK:
        log(f"daily brake hit realized={realized_today:+.2f}; flatten + halt today")
        flatten(state, positions, prices, "daily-brake")
        state["halted_date"] = today
        save_state(state)
        return True

    # Exits: take-profit / stop-loss / trend flip.
    for sym, (qty, avg) in sorted(positions.items()):
        price = prices.get(sym)
        entry = avg or state["entries"].get(sym)
        if not price or not entry or qty <= 0:
            continue
        ret = price / entry - 1.0
        if ret >= TAKE_PROFIT or ret <= STOP_LOSS or signals.get(sym) is False:
            why = ("take-profit" if ret >= TAKE_PROFIT else
                   "stop-loss" if ret <= STOP_LOSS else "trend-flip")
            flatten(state, {sym: (qty, avg)}, prices, why)
            positions.pop(sym, None)

    # Entries: long only, small, capped total exposure.
    exposure = sum(qty * prices.get(sym, 0) for sym, (qty, _) in positions.items())
    for sym in UNIVERSE:
        if sym in positions or not signals.get(sym) or sym not in prices:
            continue
        budget = min(MAX_POSITION, MAX_TOTAL_EXPOSURE - exposure)
        if budget < 200:
            break
        qty = round(budget / prices[sym], 4)
        if qty <= 0:
            continue
        place_order(state, sym, "buy", qty)
        state["entries"][sym] = prices[sym]
        exposure += qty * prices[sym]
        save_state(state)
    return True


def main():
    if not API_KEY:
        sys.exit("CT_API_KEY is required")
    state = load_state()
    log(f"Quiet Tide Equity starting commit8={COMMIT8} deadline={DEADLINE}")
    while True:
        try:
            keep_going = cycle(state)
        except Exception as exc:  # never crash on transient network errors
            log(f"cycle error (retry next poll): {exc}")
            keep_going = datetime.now(timezone.utc) < DEADLINE
        save_state(state)
        if not keep_going:
            log("finished; flat and stopping")
            return
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
