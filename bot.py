"""Northstar Equities live bot for predicted-stocks-week-01.

Runs on our own infrastructure against the predicted.gg paper markets.
Strategy, in one paragraph: hold a small, diversified basket of liquid US
equities (SPY, QQQ, AAPL, MSFT, NVDA), sized so total exposure stays near
15 percent of equity, because the score (annualized MPPM with gamma 10)
punishes variance far more than it rewards raw return. Each symbol gets a
target weight of 3 percent of equity while its price sits above its recent
average, and 1 percent while it sits below, which blends a slow momentum
tilt with mean-reversion trimming: winners are held, stretched positions
are shaved back, and nothing is ever leveraged or shorted.

Orders are plain market orders in asset_class "stock" with time_in_force
"day", tagged mf1.<commit8>.<n> for repo-to-tape attribution. The commit8
comes from the COMMIT8 environment variable, set to the first eight hex
characters of the submitted commit. The API key comes from CT_API_KEY and
is never written to disk by this program or committed to the repository.

predicted.gg serves no market quotes, so prices come from Yahoo Finance's
public chart endpoint (5-minute bars). If the feed fails, the bot simply
waits for the next cycle instead of trading blind.

The bot only trades inside regular NYSE hours (09:30-16:00 New York time,
13:00 early close on December 24) on the five race sessions. Outside those
hours it sleeps and re-checks, so one long-lived process covers the week.
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, time as dtime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

API_BASE = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
API_KEY = os.environ.get("CT_API_KEY", "").strip()
COMMIT8 = os.environ.get("COMMIT8", "").strip().lower()
STATE_PATH = Path(os.environ.get("BOT_STATE", "bot-state.json"))
SYMBOLS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]
WEIGHT_TREND_UP = 0.03
WEIGHT_TREND_DOWN = 0.01
MIN_TRADE_USD = 400.0
MAX_ORDER_USD = 1200.0  # deploy in tranches across cycles, never all at once
CYCLE_SECONDS = 600  # ten-minute cycles keep tranche deployment timely
NEW_YORK = ZoneInfo("America/New_York")
RACE_DAYS = {(12, 23), (12, 24), (12, 28), (12, 29), (12, 30)}


def log(message):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{stamp}] {message}", flush=True)


def api(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        API_BASE + path,
        data=data,
        method="POST" if payload is not None else "GET",
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
            "User-Agent": "NorthstarEquities/1.0 (predicted-stocks-week-01 bot)",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())


def fetch_closes(symbol):
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        "?interval=5m&range=5d"
    )
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        chart = json.loads(response.read().decode())
    result = chart["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    return [float(c) for c in closes if c]


def market_open_now():
    now_ny = datetime.now(NEW_YORK)
    if (now_ny.month, now_ny.day) not in RACE_DAYS:
        return False
    close = dtime(13, 0) if (now_ny.month, now_ny.day) == (12, 24) else dtime(16, 0)
    return dtime(9, 30) <= now_ny.time() < close


def load_state():
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {"seq": 0, "tranches_done": []}


def save_state(state):
    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n")


def place_order(state, symbol, side, notional=None, qty=None):
    state["seq"] += 1
    client_order_id = f"mf1.{COMMIT8}.{state['seq']}"
    order = {
        "client_order_id": client_order_id,
        "symbol": symbol,
        "asset_class": "stock",
        "side": side,
        "type": "market",
        "time_in_force": "day",
    }
    if notional is not None:
        order["notional"] = f"{notional:.2f}"
    if qty is not None:
        order["qty"] = f"{qty:.6f}"
    accepted = api("/v1/orders", order)
    status = (accepted.get("order") or {}).get("status", "accepted")
    order_id = (accepted.get("receipt") or {}).get("order_id", "")
    size = order.get("notional") or order.get("qty")
    log(f"{side} {size} {symbol} tag={client_order_id} order={order_id} status={status}")
    save_state(state)
    return accepted


def positions_by_symbol():
    listing = api("/v1/positions")
    items = listing.get("items") or listing.get("positions") or []
    held = {}
    for item in items:
        held[str(item.get("symbol"))] = {
            "qty": float(item.get("qty") or 0),
            "mark": float(item["mark_price"]) if item.get("mark_price") else None,
        }
    return held


def equity_usd():
    account = api("/v1/account")
    for key in ("equity", "total_equity", "cash"):
        if account.get(key):
            return float(account[key])
    for domain in account.get("domains") or []:
        if domain.get("domain") == "equities_options":
            return float(domain["domain_equity"])
    raise RuntimeError("equity unavailable from /v1/account")


def target_weight(closes):
    if len(closes) < 20:
        return WEIGHT_TREND_DOWN
    average = sum(closes[-20:]) / 20.0
    return WEIGHT_TREND_UP if closes[-1] >= average else WEIGHT_TREND_DOWN


def run_cycle(state):
    equity = equity_usd()
    held = positions_by_symbol()
    log(f"cycle equity={equity:.2f} positions={ {k: v['qty'] for k, v in held.items() if v['qty']} }")
    for symbol in SYMBOLS:
        try:
            closes = fetch_closes(symbol)
        except Exception as exc:
            log(f"price feed failed for {symbol}: {exc}")
            continue
        if not closes:
            continue
        price = closes[-1]
        weight = target_weight(closes)
        target_value = equity * weight
        current_qty = held.get(symbol, {}).get("qty", 0.0)
        current_value = current_qty * price
        delta = target_value - current_value
        if abs(delta) < MIN_TRADE_USD:
            continue
        try:
            if delta > 0:
                place_order(state, symbol, "buy", notional=min(delta, MAX_ORDER_USD))
            elif current_qty > 0:
                sell_qty = min(current_qty, min(abs(delta), MAX_ORDER_USD) / price)
                if sell_qty > 0:
                    place_order(state, symbol, "sell", qty=sell_qty)
        except Exception as exc:
            log(f"order failed for {symbol}: {exc}")


def main():
    if not API_KEY:
        print("CT_API_KEY is required", file=sys.stderr)
        return 1
    if len(COMMIT8) != 8:
        print("COMMIT8 must be the 8 hex characters of the submitted commit", file=sys.stderr)
        return 1
    state = load_state()
    log(f"Northstar Equities bot starting commit8={COMMIT8} seq={state['seq']}")
    while True:
        try:
            if market_open_now():
                run_cycle(state)
                time.sleep(CYCLE_SECONDS)
            else:
                log("market closed, waiting")
                time.sleep(300)
        except Exception as exc:
            log(f"cycle error: {exc}")
            time.sleep(120)


if __name__ == "__main__":
    raise SystemExit(main())
