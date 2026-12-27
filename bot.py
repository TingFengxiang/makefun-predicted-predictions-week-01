"""North Pier paper prediction basket. Run --self-test for the offline plan."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import urlencode, urlsplit


PAPER = "api.predicted.gg"
GAMMA = "gamma-api.polymarket.com"
USER_AGENT = "north-pier-probability-bot/1.0 (python)"
UTC = timezone.utc
STOP = datetime(2027, 1, 2, 23, 30, tzinfo=UTC).timestamp()
EXIT = datetime(2027, 1, 3, 0, 10, tzinfo=UTC).timestamp()
HOUR = 3600
TARGET, MIN_HELD, TOP_UP = 14, 10, 6
BATCH_GAP, COOLDOWN = 20 * HOUR, 6 * HOUR
MIN_TERM, MAX_TERM = 18 * HOUR, 21 * 24 * HOUR
D = Decimal
PRIMARY = (D("0.90"), D("0.985"), 20000)
RELAXED = (D("0.85"), D("0.99"), 2000)
FALLBACK = (D("0.80"), D("0.995"), 1000)
LOCK, BROKEN = D("0.995"), D("0.75")
BRAKE, MAX_LONG = D("99500"), D("0.02")


def log(message):
    print(datetime.now(UTC).isoformat(timespec="seconds"), message, flush=True)


def slice_size(equity):
    return max(D("50"), equity * D("0.001")).quantize(D("0.01"))


class Rejected(Exception):
    """An HTTP error, with no response body or headers in the log."""


class Client:
    def __init__(self, key, base_url, commit):
        url = urlsplit(base_url)
        if url.scheme != "https" or url.netloc not in (PAPER, PAPER + ":443") or url.query or url.fragment:
            raise ValueError("Expected the predicted.gg HTTPS paper endpoint")
        self.prefix = url.path.rstrip("/")
        self.key = key
        self.commit = commit

    def request(self, host, path, order=None):
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if host == PAPER:
            headers["Authorization"] = "Bearer " + self.key
            path = self.prefix + path
        elif host != GAMMA or order is not None:
            raise ValueError("Unexpected destination")
        body = None
        if order is not None:
            body = json.dumps(order)
            headers["Content-Type"] = "application/json"
        conn = http.client.HTTPSConnection(host, timeout=25)
        try:
            conn.request("GET" if order is None else "POST", path, body, headers)
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise Rejected(response.status)
            if order is None:
                return json.loads(response.read(), parse_float=D)
        finally:
            conn.close()

    def get(self, host, path, **params):
        if params:
            path += "?" + urlencode(params)
        for attempt in range(5):
            try:
                return self.request(host, path)
            except (OSError, http.client.HTTPException):
                if attempt == 4:
                    raise
                time.sleep(2 ** attempt)

    def items(self, path, **params):
        seen = set()
        while True:
            page = self.get(PAPER, path, **params)
            yield from page["items"]
            if not page.get("has_more"):
                return
            cursor = page["next_cursor"]
            if not cursor or cursor in seen:
                raise ValueError("Invalid pagination cursor")
            seen.add(cursor)
            params["cursor"] = cursor

    def instruments(self):
        rows = self.items("/v1/instruments", asset_class="prediction",
                          resolution_status="open", limit=500)
        return {row["symbol"] for row in rows
                if row["tradable"] and not row.get("close_only")
                and row["symbol"].endswith(".POLYMARKET")}

    def positions(self):
        held = {}
        for row in self.items("/v1/positions"):
            symbol = row["symbol"]
            asset = row.get("asset_class")
            if asset is None:
                if not symbol.endswith(".POLYMARKET"):
                    continue
            elif asset != "prediction":
                continue
            qty = str(row["qty"])
            if D(qty) > 0:
                held[symbol] = qty
        return held

    def markets(self):
        for offset in range(0, 1000, 100):
            page = self.get(GAMMA, "/markets", active="true", closed="false",
                            order="volume24hr", ascending="false", limit=100,
                            offset=offset)
            yield from page
            if len(page) < 100:
                break


def symbol_for(slug, token, side):
    suffix = f"_{side}.POLYMARKET"
    name = re.sub("[^A-Z0-9]+", "_", slug.upper()).strip("_")
    room = 64 - len(suffix)
    if len(name) > room:
        digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()
        name = name[:room - 9].rstrip("_") + "_" + digest[:8].upper()
    return name + suffix


def pair(value):
    if isinstance(value, str):
        value = json.loads(value, parse_float=D)
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Expected a YES/NO pair")
    return value


@dataclass(frozen=True)
class Quote:
    slug: str
    symbol: str
    price: Decimal | None
    volume: Decimal | None
    end: datetime | None


def number(value):
    try:
        value = D(str(value))
        return value if value.is_finite() else None
    except InvalidOperation:
        return None


def end_time(value):
    if not isinstance(value, str):
        return None
    try:
        end = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return end if end.tzinfo else None
    except ValueError:
        return None


def token_pair(market):
    for field in ("clobTokenIds", "positionIds"):
        try:
            tokens = pair(market.get(field))
        except ValueError:
            continue
        if all(t is not None and t != "" for t in tokens):
            return tokens
    return None


def quotes(markets):
    result = {}
    for market in markets:
        if not isinstance(market, dict):
            continue
        slug = market.get("slug")
        tokens = token_pair(market)
        if not isinstance(slug, str) or not slug or not tokens:
            continue
        # Retain both symbol-to-slug mappings even if one price is missing.
        try:
            prices = pair(market.get("outcomePrices"))
        except ValueError:
            prices = (None, None)
        end = end_time(market.get("endDate"))
        volume = number(market.get("volume24hr"))
        for side, token, raw in zip(("YES", "NO"), tokens, prices):
            price = number(raw)
            if price is not None and not 0 <= price <= 1:
                price = None
            symbol = symbol_for(slug, token, side)
            result[symbol] = Quote(slug, symbol, price, volume, end)
    return result


def should_exit(quote, braked):
    if braked:
        return True
    if quote is None or quote.price is None:
        return False
    return quote.price >= LOCK or quote.price <= BROKEN


def picks(book, allowed, held, cooldowns, now):
    occupied = {book[s].slug for s in held if s in book}
    candidates = [q for q in book.values()
                  if q.symbol in allowed and q.symbol not in held and q.slug not in occupied
                  and cooldowns.get(q.symbol, 0) <= now
                  and q.price is not None and q.volume is not None and q.end is not None
                  and MIN_TERM <= q.end.timestamp() - now <= MAX_TERM]
    candidates.sort(key=lambda q: (min(q.price, D("0.97")), q.volume), reverse=True)
    selected = []
    for low, high, floor in (PRIMARY, RELAXED, FALLBACK):
        for q in candidates:
            if q.slug not in occupied and low <= q.price <= high and q.volume >= floor:
                selected.append(q)
                occupied.add(q.slug)
        if len(held) + len(selected) >= TARGET:
            break
    return selected


def valid_timestamp(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def load_state(path, dry):
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        state = {"seq": int(time.time()), "last_buy_batch_at": None,
                 "braked": False, "cooldowns": {}}
        if not dry:
            save_state(path, state)
        return state

    # Only a missing file starts a new sequence. Never guess a lost brake flag.
    last = state["last_buy_batch_at"]
    if (type(state["seq"]) is not int or state["seq"] < 0
            or type(state["braked"]) is not bool
            or (last is not None and not valid_timestamp(last))
            or not isinstance(state["cooldowns"], dict)
            or not all(valid_timestamp(t) for t in state["cooldowns"].values())):
        raise ValueError("Invalid trading state")
    now = time.time()
    state["cooldowns"] = {s: t for s, t in state["cooldowns"].items() if t > now}
    return state


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                                         delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(state, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def batch_size(state, count, equity, long_value, now):
    if state["braked"] or long_value > MAX_LONG * equity:
        return 0
    last = state["last_buy_batch_at"]
    if last is not None and now - last < BATCH_GAP:
        return 0
    return max(0, min(TARGET - count, TARGET if last is None else TOP_UP))


def submit(client, path, state, side, symbol, **size):
    if time.time() >= STOP:
        return False
    seq = state["seq"]
    state["seq"] += 1
    # Reserve the id and batch timestamp together, even on a dropped response.
    if side == "buy":
        state["last_buy_batch_at"] = time.time()
    save_state(path, state)
    tag = f"mf1.{client.commit}.{seq}"
    order = dict(symbol=symbol, side=side, type="market", asset_class="prediction",
                 time_in_force="gtc", client_order_id=tag, **size)
    if time.time() >= STOP:
        return False
    try:
        client.request(PAPER, "/v1/orders", order)
    except Rejected as exc:
        log(f"{side} {symbol} {tag} refused HTTP {exc}")
        if side == "buy":
            state["cooldowns"][symbol] = time.time() + COOLDOWN
            save_state(path, state)
        return False
    log(f"{side} {symbol} {tag} accepted")
    return True


def cycle(client, path, dry, summary):
    state = load_state(path, dry)
    account = client.get(PAPER, "/v1/account")
    equity = D(account["equity"])
    summary["equity"] = equity
    held = client.positions()
    summary["held"] = len(held)
    if time.time() >= STOP:
        if dry:
            client.instruments()
            list(client.markets())
        return
    if held and equity < BRAKE and not state["braked"]:
        state["braked"] = True
        if not dry:
            save_state(path, state)
    book = quotes(client.markets()) if dry or not state["braked"] else {}
    for symbol, qty in held.items():
        if should_exit(book.get(symbol), state["braked"]):
            if dry:
                print(f"SELL {symbol} qty={qty}")
                summary["sells"] += 1
            elif submit(client, path, state, "sell", symbol, qty=qty):
                summary["sells"] += 1

    # An accepted sell may still be open. Reuse its slot only after a new snapshot.
    limit = batch_size(state, len(held), equity, D(account["long_market_value"]), time.time())
    allowed = client.instruments() if dry or limit else set()
    now = time.time()
    if not limit or now >= STOP:
        return
    choices = picks(book, allowed, held, state["cooldowns"], now)
    amount = str(slice_size(equity))
    for q in choices:
        if summary["buys"] >= limit or time.time() >= STOP:
            break
        if dry:
            print(f"BUY {q.symbol} price={q.price} volume={q.volume} "
                  f"end={q.end.isoformat()} notional={amount}")
            summary["buys"] += 1
        elif submit(client, path, state, "buy", q.symbol, notional=amount):
            summary["buys"] += 1


def run(client, path, poll, dry):
    while dry or time.time() < EXIT:
        summary = dict(equity="?", held="?", buys=0, sells=0)
        try:
            cycle(client, path, dry, summary)
        except Exception as exc:
            # Exceptions may contain sensitive headers. Never print their contents.
            code = f" HTTP {exc}" if isinstance(exc, Rejected) else ""
            log(f"Cycle failed: {type(exc).__name__}{code}")
            if dry:
                return 1
        log(("DRY RUN " if dry else "") + " ".join(f"{k}={v}" for k, v in summary.items()))
        if dry:
            return 0
        time.sleep(min(poll, max(0, EXIT - time.time())))
    return 0


def self_test():
    assert symbol_for("--will-it...rain_in-2026?", "123", "YES") == "WILL_IT_RAIN_IN_2026_YES.POLYMARKET"
    slug = "will-the-temperature-in-new-york-city-be-above-70-degrees-on-new-years-day"
    expected = "WILL_THE_TEMPERATURE_IN_NEW_YORK_CITY_BE_F3C76B32_NO.POLYMARKET"
    assert symbol_for(slug, "987654", "NO") == expected
    book = quotes([dict(slug=slug, clobTokenIds="[]", positionIds='["123","987654"]',
                        outcomePrices='[null,"0.995"]')])
    assert should_exit(book[expected], False)
    assert not should_exit(None, False) and should_exit(None, True)
    assert not picks(book, set(book), {}, {}, 0)

    end = datetime.fromtimestamp(MIN_TERM, UTC)
    tiers = [("primary", "0.90", 20000), ("relaxed", "0.85", 2000),
             ("upper", "0.995", 1000), ("lower", "0.80", 1000), ("thin", "0.95", 999)]
    book = {s: Quote(s, s, D(price), D(volume), end) for s, price, volume in tiers}
    held = {f"held-{i}" for i in range(TARGET - 2)}
    assert picks(book, set(book), held, {}, 0) == [book["primary"], book["relaxed"]]
    assert picks(book, set(book), set(), {}, 0) == [
        book["primary"], book["relaxed"], book["upper"], book["lower"]]

    state = dict(braked=False, last_buy_batch_at=None)
    assert batch_size(state, 0, 100000, 2000, 0) == TARGET
    assert batch_size(state, 0, 100000, 2001, 0) == 0
    state["last_buy_batch_at"] = 0
    assert batch_size(state, 1, 100000, 0, BATCH_GAP - 1) == 0
    assert batch_size(state, 1, 100000, 0, BATCH_GAP) == TOP_UP
    assert batch_size(state, TARGET - 1, 100000, 0, BATCH_GAP) == 1
    assert slice_size(D("100000")) == D("100.00") and slice_size(D("100")) == 50
    assert BROKEN < FALLBACK[0] <= RELAXED[0] <= PRIMARY[0] <= PRIMARY[1]
    assert PRIMARY[1] <= RELAXED[1] < FALLBACK[1] == LOCK
    assert TARGET >= MIN_HELD == 10 and TARGET * D("0.001") < MAX_LONG
    assert STOP < EXIT and 0 < TOP_UP < TARGET and COOLDOWN < BATCH_GAP
    print(f"Offline self-test passed. Paper slice ${slice_size(D('100000'))} at "
          f"$100000 equity (0.1%, $50 floor), target {TARGET} holdings.")
    for name, (low, high, floor) in (("Primary", PRIMARY), ("Relaxed", RELAXED),
                                     ("Fallback", FALLBACK)):
        print(f"{name} price {low}–{high}, minimum 24h volume ${floor:,}.")
    print(f">={TARGET} tagged buys planned with enough eligible markets, "
          f"{MIN_HELD} prediction fills required. All orders tagged (100% >= 80%).")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    key = os.environ.get("CT_API_KEY")
    if not key:
        parser.error("CT_API_KEY is required")
    commit = os.environ.get("RACE_COMMIT8", "")
    if not args.dry_run and not re.fullmatch("[0-9a-fA-F]{8}", commit):
        parser.error("RACE_COMMIT8 must be eight hex digits")
    try:
        client = Client(key, os.environ.get("PREDICTED_API_URL", "https://" + PAPER), commit)
        poll = max(60, int(os.environ.get("POLL_SEC", "600")))
    except ValueError:
        parser.error("Invalid PREDICTED_API_URL or POLL_SEC")
    return run(client, Path(os.environ.get("STATE_FILE", "bot-state.json")), poll, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
