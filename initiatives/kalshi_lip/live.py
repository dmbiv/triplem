"""Kalshi liquidity-reward bot (Liquidity Incentive Program). Paper by default; live only by Danny's switch.

Every cycle (settings in live.yaml, re-read from main each cycle):
1. Re-rank a rotating slice of the incentivized markets from public order books, plus every market already
   quoted. Strategy from the shadow run: bid only the long-shot side, at most `cheap_max`, Target Size contracts.
2. Fund markets by estimated reward per collateral dollar until the budget is spent (no sports for Ohio, nothing
   closing within `min_hours_to_close`).
3. Paper mode: simulate those exact quotes against real trade prints and results, one simulated account per
   budget in `paper_budgets` (data/live_paper.yaml, public data only).
   Live mode: reconcile the account's own resting orders to the plan with post-only limit bids that expire by
   themselves (dead-man switch), and stop everything at the daily loss limit.

Live needs ALL of: secrets KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY, repository variable KALSHI_LIVE=true, and
`enabled: true` in live.yaml. Agents never set the secrets or the variable. With credentials present but the switch
off, the bot cancels the orders it placed (client_order_id starting with PREFIX) and paper-trades. It never touches
any other order. Public logs print counts only; account figures go to Danny's phone and the private Actions cache.

    python -m initiatives.kalshi_lip.live --once          # one cycle
    python -m initiatives.kalshi_lip.live --minutes 55    # loop for 55 minutes
    python -m initiatives.kalshi_lip.live --report        # rebuild data/live_paper.yaml from saved state
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from initiatives.kalshi_lip import collect
from initiatives.kalshi_lip.sim import Quote, apply_fills, plan_quote, settle, side_share

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SETTINGS = HERE / "live.yaml"
SETTINGS_REPO_PATH = "initiatives/kalshi_lip/live.yaml"
PAPER_STATE = DATA / "live_paper_state.json.gz"   # gitignored; kept in the Actions cache
PAPER_SUMMARY = DATA / "live_paper.yaml"           # committed (public data only)
LIVE_STATE = DATA / "live_state.json.gz"           # gitignored; private account figures, Actions cache only
PREFIX = "tmlip"
ET = ZoneInfo("America/New_York")
HOSTS = {"prod": "https://external-api.kalshi.com", "demo": "https://external-api.demo.kalshi.co"}
# Kalshi changelog (Jan 14, 2027 03:00 ET): external-api.kalshi.com rejects REST GETs; reads move to
# external-api-read.kalshi.com, writes stay. api.elections.kalshi.com still serves both, so it is the fallback.
READ_HOSTS = {"prod": ["https://external-api-read.kalshi.com", "https://api.elections.kalshi.com"]}
API = "/trade-api/v2"
UA = "triplem-lip/1.0"
CREATE_CHUNK = 9    # create costs 10 write tokens per order; Basic tier refills 100 tokens a second
CANCEL_CHUNK = 20   # batch cancel costs 2 tokens per order
CHEAP_MAX = {"cheap": 0.05, "cheap10": 0.10}
STALE_SECONDS = 3 * 3600  # drop ranked markets whose book was last seen longer ago than this

DEFAULTS = {"enabled": True, "strategy": "cheap10", "budget_usd": 250.0, "max_market_usd": 100.0,
            "max_daily_loss_usd": 50.0, "min_hours_to_close": 3.0, "skip_categories": ["Sports"], "skip_series": [],
            "interval_seconds": 300, "order_life_minutes": 30, "max_fill_multiple": 2.0, "scan_per_cycle": 400,
            "env": "prod", "daily_summary_hour_et": 21, "paper_budgets": [100, 250, 500, 1000]}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ------------------------------------------------------------------------------------------------ settings


def load_settings(text: str | None = None) -> dict:
    raw = yaml.safe_load(SETTINGS.read_text() if text is None else text) or {}
    s = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    if s["strategy"] not in CHEAP_MAX:
        raise ValueError(f"strategy must be one of {sorted(CHEAP_MAX)}")
    if s["env"] not in HOSTS:
        raise ValueError(f"env must be one of {sorted(HOSTS)}")
    for k in ("budget_usd", "max_market_usd", "max_daily_loss_usd", "min_hours_to_close", "interval_seconds",
              "order_life_minutes", "max_fill_multiple", "scan_per_cycle"):
        s[k] = float(s[k])
        if s[k] < 0:
            raise ValueError(f"{k} must not be negative")
    if s["interval_seconds"] < 30 or s["order_life_minutes"] * 60 < 3 * s["interval_seconds"]:
        raise ValueError("need interval_seconds >= 30 and order_life_minutes >= 3 cycles")
    s["enabled"] = s["enabled"] is True
    s["skip_categories"] = [str(c).lower() for c in s["skip_categories"] or []]
    s["skip_series"] = [str(c).upper() for c in s["skip_series"] or []]
    s["paper_budgets"] = sorted({float(b) for b in (s["paper_budgets"] or []) if float(b) > 0} | {s["budget_usd"]})
    return s


def fresh_settings(current: dict) -> dict:
    """Re-read live.yaml from the default branch (GitHub API) so a pushed change lands within one cycle.

    A file that no longer parses switches the bot off (enabled False): stopping is always the safe reading.
    """
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not (repo and token):
        return current
    ref = os.environ.get("GITHUB_REF_NAME") or "main"
    url = f"https://api.github.com/repos/{repo}/contents/{SETTINGS_REPO_PATH}?ref={urllib.parse.quote(ref)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": UA,
                                               "Accept": "application/vnd.github.raw+json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read().decode()
    except Exception:
        return current  # GitHub unreachable: keep what we have
    try:
        return load_settings(text)
    except Exception as e:
        log(f"live.yaml no longer parses ({type(e).__name__}); treating it as enabled: false")
        return {**current, "enabled": False, "settings_error": str(e)[:200]}


def mode(settings: dict, env=None) -> str:
    """paper (no credentials), live (credentials + KALSHI_LIVE=true + enabled), or stop (credentials, switch off)."""
    env = os.environ if env is None else env
    if not (env.get("KALSHI_API_KEY_ID") and env.get("KALSHI_PRIVATE_KEY")):
        return "paper"
    if str(env.get("KALSHI_LIVE", "")).strip().lower() == "true" and settings.get("enabled") is True:
        return "live"
    return "stop"


# ------------------------------------------------------------------------------------------- signed client


def load_key(pem: str):
    from cryptography.hazmat.primitives import serialization

    pem = pem.replace("\\n", "\n").strip() + "\n"  # secrets pasted with literal \n still load
    return serialization.load_pem_private_key(pem.encode(), password=None)


def sign(key, ts_ms: str, method: str, path: str) -> str:
    """Kalshi request signature: timestamp + METHOD + full path from root without the query string.

    RSA keys sign with RSA-PSS (SHA-256, MGF1 SHA-256, salt = digest length); Ed25519 keys sign the bytes directly.
    """
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ed25519, padding

    msg = (ts_ms + method.upper() + path.split("?", 1)[0]).encode()
    if isinstance(key, ed25519.Ed25519PrivateKey):
        sig = key.sign(msg)
    else:
        sig = key.sign(msg, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                       hashes.SHA256())
    return base64.b64encode(sig).decode()


class Unknown(Exception):
    """A write whose outcome is unknown (timeout, 408 or 5xx). Never retried blind: the next cycle reconciles."""


class ApiError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(f"HTTP {status}: {text[:300]}")
        self.status = status
        self.text = text


class Client:
    def __init__(self, key_id: str, key, env: str = "prod"):
        self.host = HOSTS[env]
        self.read_hosts = READ_HOSTS.get(env, [self.host])
        self.key_id = key_id
        self.key = key

    def call(self, method: str, path: str, params: dict | None = None, body=None):
        full = API + path
        q = "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}) if params else ""
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(5):
            ts_ms = str(int(time.time() * 1000))
            headers = {"KALSHI-ACCESS-KEY": self.key_id, "KALSHI-ACCESS-TIMESTAMP": ts_ms,
                       "KALSHI-ACCESS-SIGNATURE": sign(self.key, ts_ms, method, full),
                       "Accept": "application/json", "User-Agent": UA}
            if data is not None:
                headers["Content-Type"] = "application/json"
            host = self.read_hosts[attempt % len(self.read_hosts)] if method == "GET" else self.host
            req = urllib.request.Request(host + full + q, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")
                if e.code == 429:  # rejected before processing, so a retry cannot double an order
                    time.sleep(1 + attempt)
                    continue
                if e.code == 408 or e.code >= 500:
                    if method == "GET":
                        time.sleep(2 * (attempt + 1))
                        continue
                    raise Unknown(f"{method} {path} -> {e.code}") from e
                raise ApiError(e.code, text) from e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if method == "GET":
                    time.sleep(2 * (attempt + 1))
                    continue
                raise Unknown(f"{method} {path} -> {type(e).__name__}") from e
        raise ApiError(0, f"{method} {path}: retries exhausted")

    def pages(self, path: str, key: str, params: dict) -> list:
        out, cursor = [], None
        for _ in range(200):
            d = self.call("GET", path, {**params, "limit": 1000, "cursor": cursor}) or {}
            out += d.get(key) or []
            cursor = d.get("cursor") or d.get("next_cursor")
            if not cursor:
                break
        return out

    def balance(self) -> dict:
        d = self.call("GET", "/portfolio/balance")
        shards = {}
        for b in d.get("balance_breakdown") or []:
            try:
                shards[int(b["exchange_index"])] = float(b["balance"])
            except (KeyError, TypeError, ValueError):
                continue
        cash = collect.num(d.get("balance")) / 100
        return {"cash": cash, "equity": cash + collect.num(d.get("portfolio_value")) / 100,
                "shards": shards or {0: cash}}

    def resting(self) -> list[dict]:
        rows = self.pages("/portfolio/orders", "orders", {"status": "resting"})
        return [o for o in (parse_order(r) for r in rows) if o and o["coid"].startswith(PREFIX)]

    def positions(self) -> dict[str, dict]:
        out = {}
        for p in self.pages("/portfolio/positions", "market_positions", {"settlement_status": "unsettled"}):
            t = p.get("ticker")
            if t:
                out[t] = {"position": collect.num(p.get("position_fp")),
                          "exposure": collect.num(p.get("market_exposure_dollars"))}
        return out

    def fills_since(self, since: float) -> list[dict]:
        return self.pages("/portfolio/fills", "fills", {"min_ts": int(since)})

    def create(self, bodies: list[dict]) -> list[dict]:
        out = []
        for i in range(0, len(bodies), CREATE_CHUNK):
            d = self.call("POST", "/portfolio/events/orders/batched", body={"orders": bodies[i:i + CREATE_CHUNK]})
            out += (d or {}).get("orders") or []
            time.sleep(1.0)
        return out

    def cancel(self, orders: list[dict]) -> list[dict]:
        out = []
        for i in range(0, len(orders), CANCEL_CHUNK):
            chunk = [{"order_id": o["order_id"], "market_ticker": o["ticker"]} for o in orders[i:i + CANCEL_CHUNK]]
            d = self.call("DELETE", "/portfolio/events/orders/batched", body={"orders": chunk})
            out += (d or {}).get("orders") or []
            time.sleep(0.5)
        return out


# ------------------------------------------------------------------------------------- orders: pure helpers


def order_body(ticker: str, leg: str, price: float, count: float, expires: float, coid: str) -> dict:
    """A post-only bid on one leg. The v2 API quotes from the YES side: a NO bid at p is a YES ask at 1 - p."""
    side, px = ("bid", price) if leg == "yes" else ("ask", 1 - price)
    return {"ticker": ticker, "side": side, "count": f"{count:.2f}", "price": f"{px:.4f}",
            "time_in_force": "good_till_canceled", "post_only": True, "cancel_order_on_pause": True,
            "self_trade_prevention_type": "maker", "expiration_time": int(expires), "client_order_id": coid}


def _when(x) -> float | None:
    if x in (None, "", 0):
        return None
    if isinstance(x, int | float):
        return float(x) / (1000 if x > 1e11 else 1)
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse_order(o: dict) -> dict | None:
    """Normalize an order from GET /portfolio/orders to {order_id, coid, ticker, leg, price, remaining, expires}."""
    bs, osd = (o.get("book_side") or "").lower(), (o.get("outcome_side") or "").lower()
    side, action = (o.get("side") or "").lower(), (o.get("action") or "buy").lower()
    if bs in ("bid", "ask"):
        leg = "yes" if bs == "bid" else "no"
    elif osd in ("yes", "no"):
        leg = osd
    elif side in ("yes", "no"):
        leg = side if action == "buy" else ("no" if side == "yes" else "yes")
    else:
        return None
    yp, np_ = o.get("yes_price_dollars"), o.get("no_price_dollars")
    if leg == "yes":
        price = collect.num(yp) if yp is not None else 1 - collect.num(np_)
    else:
        price = collect.num(np_) if np_ is not None else 1 - collect.num(yp)
    return {"order_id": o.get("order_id"), "coid": o.get("client_order_id") or "", "ticker": o.get("ticker"),
            "leg": leg, "price": round(price, 4), "remaining": collect.num(o.get("remaining_count_fp")),
            "expires": _when(o.get("expiration_time")), "shard": o.get("exchange_index")}


@dataclass
class Want:
    ticker: str
    leg: str
    price: float
    count: float


@dataclass
class Cand:
    ticker: str
    series: str
    shard: int
    target: float
    usd_day: float
    collateral: float
    quote: dict  # asdict(sim.Quote)
    seen: float


def select(cands: list[Cand], budget: float, max_market: float, used: float = 0.0,
           shard_room: dict | None = None) -> list[Cand]:
    """Fund markets by estimated reward per collateral dollar until the budget (less capital already in positions)
    is spent; with shard_room, a market also needs that much free balance on its exchange shard."""
    out, spent = [], used
    room = dict(shard_room) if shard_room is not None else None
    for c in sorted(cands, key=lambda c: -(c.usd_day / max(c.collateral, 0.01))):
        if c.usd_day <= 0 or c.collateral <= 0 or c.collateral > max_market + 1e-9:
            continue
        if spent + c.collateral > budget + 1e-9:
            continue
        if room is not None:
            if room.get(c.shard, 0.0) + 1e-9 < c.collateral:
                continue
            room[c.shard] -= c.collateral
        out.append(c)
        spent += c.collateral
    return out


def wants_for(sel: list[Cand], positions: dict, max_fill_multiple: float) -> list[Want]:
    """Bids for the selected markets; a side stops once the position there reaches max_fill_multiple x target."""
    out = []
    for c in sel:
        pos = (positions.get(c.ticker) or {}).get("position", 0.0)  # + YES contracts, - NO contracts
        q = c.quote
        if q.get("yes_price") is not None and pos < max_fill_multiple * c.target:
            out.append(Want(c.ticker, "yes", q["yes_price"], c.target))
        if q.get("no_price") is not None and -pos < max_fill_multiple * c.target:
            out.append(Want(c.ticker, "no", q["no_price"], c.target))
    return out


def capped(c: Cand, net: float, max_fill_multiple: float, book) -> dict | None:
    """Paper version of the live position cap: drop a side whose net position (+YES / -NO) reached the cap and
    rescore what is left on the cycle's book. None when nothing scoring is left."""
    q = dict(c.quote)
    if q.get("yes_price") is not None and net >= max_fill_multiple * c.target:
        q["yes_price"] = None
    if q.get("no_price") is not None and -net >= max_fill_multiple * c.target:
        q["no_price"] = None
    if q == c.quote:
        return q
    if (q["yes_price"] is None and q["no_price"] is None) or not book:
        return None
    yes, no, target = book
    sy, qy = side_share(yes, q["yes_price"], q["size"] if q["yes_price"] is not None else 0, target)
    sn, qn = side_share(no, q["no_price"], q["size"] if q["no_price"] is not None else 0, target)
    q["share"] = (sy + sn) / 2 if (qy and qn) else 0.0
    return q if q["share"] > 0 else None


def reconcile(wants: list[Want], resting: list[dict], now: float, min_life: float) -> tuple[list[dict], list[Want]]:
    """Orders to cancel and bids to create so the resting book matches the plan.

    Keeps a resting order at the wanted price while it has more than min_life seconds left (queue position is
    worth keeping); cancels wrong prices, nearly expired orders, excess size and anything no longer wanted; tops up
    partly filled orders to the wanted count in whole contracts.
    """
    by = defaultdict(list)
    for o in resting:
        by[(o["ticker"], o["leg"])].append(o)
    cancels, creates = [], []
    for w in wants:
        have = 0.0
        for o in sorted(by.pop((w.ticker, w.leg), []), key=lambda o: -(o.get("expires") or 1e18)):
            fresh = o.get("expires") is None or o["expires"] > now + min_life
            if abs(o["price"] - w.price) < 1e-6 and fresh and have + 1e-9 < w.count:
                have += o["remaining"]
            else:
                cancels.append(o)
        need = math.floor(w.count - have + 1e-9)
        if need >= 1:
            creates.append(Want(w.ticker, w.leg, w.price, float(need)))
    for left in by.values():
        cancels.extend(left)
    return cancels, creates


def without_ours(levels: list[tuple[float, float]], ours: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Order-book levels with our own resting size taken out, so the plan never bids against itself."""
    mine = defaultdict(float)
    for p, q in ours:
        mine[round(p, 4)] += q
    out = []
    for p, q in levels:
        left = q - mine.pop(round(p, 4), 0.0)
        if left > 1e-9:
            out.append((p, left))
    return out


# --------------------------------------------------------------------------------------------- ranking


def pool_per_day(progs: list[dict], now: float) -> float:
    return sum(p["per_sec"] for p in progs if p["start"] <= now < p["end"]) * 86400


def rank(st: dict, settings: dict, progs: dict, now: float, keep: set[str], own: dict | None = None) -> dict:
    """Refresh the ranked candidates: a rotating slice of the programs (largest pools first) plus `keep`.

    own: ticker -> list of (leg, price, qty) resting orders of ours, removed from the books before planning.
    Returns ticker -> (yes, no, target) for every book read this cycle (paper rescoring uses them).
    """
    order = sorted(progs, key=lambda t: -pool_per_day(progs[t], now))
    n = int(settings["scan_per_cycle"])
    i = st.get("scan_pos", 0) % max(len(order), 1)
    chunk = (order[i:] + order[:i])[:n]
    st["scan_pos"] = i + n
    tickers = sorted(set(chunk) | (keep & set(progs)))
    markets = collect.fetch_markets(tickers)
    cands = st.setdefault("cands", {})
    books = {}
    for t in tickers:
        cands.pop(t, None)
        m = markets.get(t) or {}
        pr = progs[t]
        ser = pr[0]["series"]
        if m.get("status") not in ("active", "open"):
            continue
        close = _when(m.get("close_time"))
        if close and close < now + settings["min_hours_to_close"] * 3600:
            continue
        if ser.upper() in settings["skip_series"]:
            continue
        if settings["skip_categories"] and collect.series_category(st, ser).lower() in settings["skip_categories"]:
            continue
        d = collect.get(f"/markets/{urllib.parse.quote(t)}/orderbook", {"depth": 30})
        if not d:
            continue
        ob = d.get("orderbook_fp") or d.get("orderbook") or {}
        yes = collect.levels(ob.get("yes_dollars") or ob.get("yes"))
        no = collect.levels(ob.get("no_dollars") or ob.get("no"))
        if own and t in own:
            yes = without_ours(yes, [(p, q) for leg, p, q in own[t] if leg == "yes"])
            no = without_ours(no, [(p, q) for leg, p, q in own[t] if leg == "no"])
        target = max(p["target"] for p in pr)
        books[t] = (yes, no, target)
        q = plan_quote(yes, no, target, settings["strategy"])
        if not q or q.share <= 0:
            continue
        coll = target * ((q.yes_price or 0) + (q.no_price or 0))
        shard = m.get("exchange_index")
        cands[t] = asdict(Cand(t, ser, int(shard) if shard is not None else 0, target,
                               round(q.share * pool_per_day(pr, now), 4), round(coll, 2), asdict(q), now))
    for t in [t for t, c in cands.items() if c["seen"] < now - STALE_SECONDS or t not in progs]:
        del cands[t]
    return books


def cand_list(st: dict, fresh_since: float | None = None) -> list[Cand]:
    """Ranked candidates; with fresh_since, only those whose book was read at or after that time."""
    return [Cand(**c) for c in (st.get("cands") or {}).values() if fresh_since is None or c["seen"] >= fresh_since]


def shortlist(st: dict, budget: float, max_market: float) -> set[str]:
    """Markets worth re-reading this cycle: what twice the budget would fund from the last ranking."""
    return {c.ticker for c in select(cand_list(st), 2 * budget, max_market)}


# ------------------------------------------------------------------------------------------------- paper


def blank_paper(settings: dict) -> dict:
    return {"started": None, "last_ts": None, "cycles": 0, "scan_pos": 0, "cands": {}, "series_cat": {},
            "series_fees": {}, "programs_seen": {}, "accounts": {}}


def blank_account() -> dict:
    return {"quotes": {}, "positions": {}, "rewards": 0.0, "realized": 0.0, "dollar_hours": 0.0, "fills": 0,
            "settled": 0}


def paper_cycle(st: dict, settings: dict, now: float) -> None:
    progs = collect.fetch_programs()
    if not progs:
        log("no programs returned; skipping this cycle")
        return
    since = st["last_ts"]
    st["started"] = st["started"] or now
    accts = st["accounts"]
    for b in settings["paper_budgets"]:
        accts.setdefault(f"{b:g}", blank_account())
    held = set()
    for a in accts.values():
        held |= set(a["quotes"]) | set(a["positions"])
    trades = {}
    if since and held:
        trades, _pages, _trunc = collect.fetch_trades(since, now, held)
    seen = {**st.get("programs_seen", {}), **progs}
    basis = {}  # account -> ticker -> (quote, pool dollars x resting fraction)
    for name, a in accts.items():
        for t, qd in a["quotes"].items():
            q = Quote(**qd)
            pos = collect.pos_of(a["positions"].get(t))
            fills_before = pos.fills
            left_y, left_n = apply_fills(q, trades.get(t, []), pos, collect.maker_rate(st, t.split("-")[0]))
            if pos.fills > fills_before:
                a["positions"][t] = {**(a["positions"].get(t) or {}), **asdict(pos)}
                a["fills"] += pos.fills - fills_before
            pool, _ = collect.overlap_reward(seen.get(t), since, now)
            rest = [(q.size + left) / 2 / q.size for p, left in ((q.yes_price, left_y), (q.no_price, left_n))
                    if p is not None]
            frac = min(rest) if rest else 0.0
            a["rewards"] += q.share * pool * frac
            basis.setdefault(name, {})[t] = (q, pool * frac)
        cap = sum(Quote(**qd).size * ((qd["yes_price"] or 0) + (qd["no_price"] or 0)) for qd in a["quotes"].values())
        cap += sum(collect.pos_of(p).capital() for p in a["positions"].values())
        a["dollar_hours"] += cap * (now - since) / 3600 if since else 0.0
    if any(a["positions"] for a in accts.values()):
        mk = collect.fetch_markets({t for a in accts.values() for t in a["positions"]})
        for a in accts.values():
            for t in list(a["positions"]):
                m = mk.get(t) or {}
                res = (m.get("result") or "").lower()
                if m.get("status") in ("settled", "finalized", "determined") and res in ("yes", "no"):
                    a["realized"] += settle(collect.pos_of(a["positions"].pop(t)), res)
                    a["settled"] += 1
                elif m:
                    a["positions"][t]["mid"] = collect._mid(m)
    books = rank(st, settings, progs, now,
                 keep=held | shortlist(st, max(settings["paper_budgets"]), settings["max_market_usd"]))
    # credit the average of the start and end share: rescore last cycle's quotes on the books just read
    for name, per in basis.items():
        for t, (q, pf) in per.items():
            if t in books:
                yes, no, target = books[t]
                sy, qy = side_share(yes, q.yes_price, q.size if q.yes_price is not None else 0, target)
                sn, qn = side_share(no, q.no_price, q.size if q.no_price is not None else 0, target)
                end = (sy + sn) / 2 if (qy and qn) else 0.0
            else:
                end = 0.0
            accts[name]["rewards"] += pf * (end - q.share) / 2
    cands = cand_list(st, fresh_since=now)  # quote only on books read this cycle, as the live bot does
    for name, a in accts.items():
        used = sum(collect.pos_of(p).capital() for p in a["positions"].values())
        sel = select(cands, float(name), settings["max_market_usd"], used=used)
        a["quotes"] = {}
        for c in sel:
            pos = collect.pos_of(a["positions"].get(c.ticker))
            q = capped(c, pos.yes - pos.no, settings["max_fill_multiple"], books.get(c.ticker))
            if q:
                a["quotes"][c.ticker] = q
    st["programs_seen"] = {t: v for t, v in progs.items() if t in held or t in st["cands"]}
    st["last_ts"] = now
    st["cycles"] += 1


def paper_report(st: dict, settings: dict) -> dict:
    hours = ((st["last_ts"] or 0) - (st["started"] or 0)) / 3600 if st.get("started") else 0.0
    days = max(hours / 24, 1e-9)
    out = {"generated": datetime.now(UTC).isoformat(timespec="seconds"), "mode": "paper (public data, no orders)",
           "strategy": settings["strategy"], "cycle_minutes": round(settings["interval_seconds"] / 60, 1),
           "simulated_hours": round(hours, 1), "cycles": st["cycles"],
           "method": ("Exactly the live bot's market selection, chosen in advance each cycle (no hindsight). Quotes "
                      "sit behind all existing size at their price, fill from real trade prints, settle at real "
                      "results; rewards use Kalshi's LIP formula averaged over each cycle's start and end books. "
                      "Net counts unrealized losses but not unrealized gains."),
           "accounts": {}}
    cands = st.get("cands") or {}
    for name, a in sorted(st["accounts"].items(), key=lambda kv: float(kv[0])):
        unreal = 0.0
        for p in a["positions"].values():
            pos = collect.pos_of(p)
            unreal += pos.value(p.get("mid", 0.5)) - pos.cost()
        net = a["rewards"] + a["realized"] + min(0.0, unreal)
        quotes = a["quotes"]
        out["accounts"][f"${float(name):,.0f}"] = {
            "rewards": round(a["rewards"], 2), "realized_pnl": round(a["realized"], 2),
            "unrealized_pnl_at_mid": round(unreal, 2), "net_conservative": round(net, 2),
            "net_per_day": round(net / days, 2) if hours >= 1 else None,
            "avg_capital": round(a["dollar_hours"] / max(hours, 1e-9), 2) if hours else 0.0,
            "markets_quoted_now": len(quotes), "open_positions": len(a["positions"]), "fills": a["fills"],
            "settled_markets": a["settled"],
            "est_usd_per_day_now": round(sum((cands.get(t) or {}).get("usd_day", 0.0) for t in quotes), 2),
            "position_cost": round(sum(collect.pos_of(p).cost() for p in a["positions"].values()), 2),
            "positions": [
                {"ticker": t, "yes": round(p.get("yes", 0.0)), "no": round(p.get("no", 0.0)),
                 "cost": round(collect.pos_of(p).cost(), 2), "yes_mid": p.get("mid")}
                for t, p in sorted(a["positions"].items(), key=lambda kv: -collect.pos_of(kv[1]).cost())[:12]],
        }
    top = sorted(cands.values(), key=lambda c: -(c["usd_day"] / max(c["collateral"], 0.01)))[:15]
    out["best_markets_now"] = [{"ticker": c["ticker"], "usd_day": c["usd_day"], "collateral": c["collateral"],
                                "quote": c["quote"]["how"]} for c in top]
    out["ranked_markets"] = len(cands)
    return out


# -------------------------------------------------------------------------------------------------- live


HELD: list = []  # pings held through Danny's quiet hours (the bot has already acted; nothing needs him at 3am)


def ping(title: str, message: str, urgent: bool = False) -> None:
    """Straight to Danny's phone; never written to runs/ (the repo is public and these carry account figures)."""
    try:
        from core import notify

        if notify.in_quiet_hours(datetime.now(UTC)):
            HELD.append([title, message, urgent])
            return
        ch = notify.channel_name()
        if ch:
            notify.SENDERS[ch](title, message, "urgent" if urgent else "digest")
    except Exception as e:
        log(f"notification failed ({type(e).__name__})")


def flush_held() -> None:
    """Send what quiet hours held, oldest first, once they are over (one message per title, latest text)."""
    try:
        from core import notify

        if not HELD or notify.in_quiet_hours(datetime.now(UTC)):
            return
    except Exception:
        return
    latest = {}
    for title, message, urgent in HELD:
        latest[title] = (message, urgent or latest.get(title, ("", False))[1])
    HELD.clear()
    for title, (message, urgent) in latest.items():
        ping(title, message, urgent)


def blank_live() -> dict:
    return {"scan_pos": 0, "cands": {}, "series_cat": {}, "series_fees": {}, "touched": {}, "day": None,
            "day_start_equity": None, "halt_until": 0.0, "halt_reason": "", "halted_for_good": "", "errors": 0,
            "summary_sent": None, "went_live_ping": False, "verified": False}


def cancel_ours(client: Client) -> int:
    mine = client.resting()
    if mine:
        client.cancel(mine)
    return len(mine)


def next_midnight_et(now: float) -> float:
    d = datetime.fromtimestamp(now, ET).date() + timedelta(days=1)
    return datetime(d.year, d.month, d.day, tzinfo=ET).timestamp()


def halt(st: dict, client: Client, until: float, reason: str, for_good: bool = False, quiet: bool = False) -> None:
    try:
        cancel_ours(client)
    except Exception as e:  # orders still expire by themselves within order_life_minutes
        log(f"cancel during halt failed ({type(e).__name__})")
    st["halt_until"] = until
    st["halt_reason"] = reason
    if for_good:
        st["halted_for_good"] = reason
    if quiet:
        return
    ping("Kalshi bot stopped", f"{reason}\nIt cancelled its own orders"
         + (" and stays off until the code is fixed." if for_good else " and resumes "
            + datetime.fromtimestamp(until, ET).strftime("%a %-I:%M %p ET.")), urgent=True)


def live_cycle(st: dict, settings: dict, client: Client, now: float) -> dict:
    counts = {"placed": 0, "cancelled": 0, "rejected": 0, "markets": 0}
    if st["halted_for_good"]:
        counts["cancelled"] = cancel_ours(client)
        return counts
    if st["halt_until"] > now:
        counts["cancelled"] = cancel_ours(client)
        return counts
    bal = client.balance()
    day = datetime.fromtimestamp(now, ET).date().isoformat()
    if st["day"] != day:
        st["day"], st["day_start_equity"], st["summary_sent"] = day, bal["equity"], None
    loss = st["day_start_equity"] - bal["equity"]
    if loss >= settings["max_daily_loss_usd"] > 0:
        halt(st, client, next_midnight_et(now), f"Account value fell ${loss:,.2f} today (limit "
             f"${settings['max_daily_loss_usd']:,.0f}).")
        return counts
    resting = client.resting()
    positions = client.positions()
    progs = collect.fetch_programs()
    if not progs:  # program ended (terms run to Jan 1, 2027 unless renewed) or the API is down: never quote blind
        if resting:
            client.cancel(resting)
            counts["cancelled"] = len(resting)
        st["no_programs"] = st.get("no_programs", 0) + 1
        if st["no_programs"] >= 3 and st.get("no_programs_ping") != day:
            st["no_programs_ping"] = day
            ping("Kalshi bot paused: no reward programs listed", "Kalshi's API has listed no liquidity programs for "
                 "three cycles in a row (the program may have ended, or the API is down). The bot cancelled its "
                 "orders and checks again every cycle; it resumes by itself if programs come back.", urgent=True)
        return counts
    st["no_programs"] = 0
    own = defaultdict(list)
    for o in resting:
        own[o["ticker"]].append((o["leg"], o["price"], o["remaining"]))
    if isinstance(st["touched"], list):  # older state kept a plain list
        st["touched"] = {t: now for t in st["touched"]}
    touched = set(st["touched"])  # every market the bot has quoted: its positions count against the budget
    keep = set(own) | {t for t in touched if t in positions}
    rank(st, settings, progs, now, keep=keep | shortlist(st, settings["budget_usd"], settings["max_market_usd"]),
         own=own)
    used = sum(abs(positions[t]["exposure"]) for t in touched if t in positions)
    room = dict(bal["shards"])
    cands = {c.ticker: c for c in cand_list(st, fresh_since=now)}  # never quote off a stale book
    for o in resting:  # our resting collateral is about to be re-planned, so count it as free room
        shard = cands[o["ticker"]].shard if o["ticker"] in cands else int(o.get("shard") or 0)
        room[shard] = room.get(shard, 0.0) + o["price"] * o["remaining"]
    sel = select(list(cands.values()), settings["budget_usd"], settings["max_market_usd"], used=used,
                 shard_room=room)
    if not sel and st.get("idle_ping") != day:
        st["idle_ping"] = day
        if used >= settings["budget_usd"]:
            why = f"open positions already use the whole ${settings['budget_usd']:,.0f} budget."
        else:
            funded = ", ".join(f"exchange {k}: ${v:,.2f}" for k, v in sorted(bal["shards"].items()))
            why = (f"no market fits. Cash by exchange shard: {funded}. Almost every incentivized market trades on "
                   "exchange 0, so the money has to sit there.")
        ping("Kalshi bot is on but quoting nothing", "It is live, but " + why, urgent=True)
    wants = wants_for(sel, positions, settings["max_fill_multiple"])
    cancels, creates = reconcile(wants, resting, now, min_life=2 * settings["interval_seconds"])
    if cancels:
        res = client.cancel(cancels)
        counts["cancelled"] = sum(1 for r in res if not r.get("error"))
    expires = now + settings["order_life_minutes"] * 60
    bodies = [order_body(w.ticker, w.leg, w.price, w.count, expires, f"{PREFIX}{uuid.uuid4().hex[:20]}")
              for w in creates]
    if bodies:
        res = client.create(bodies)
        ok = [r for r in res if not r.get("error")]
        counts["placed"], counts["rejected"] = len(ok), len(res) - len(ok)
        codes = sorted({str((r.get("error") or {}).get("code")) for r in res if r.get("error")})
        if codes:
            log("rejections: " + ", ".join(codes))  # error codes only; nothing about the account
        st["reject_streak"] = st.get("reject_streak", 0) + 1 if res and not ok else 0
        if st["reject_streak"] >= 3 and st.get("reject_ping") != day:
            st["reject_ping"] = day
            ping("Kalshi bot: every order rejected", f"Three cycles in a row Kalshi rejected all of the bot's orders "
                 f"({', '.join(codes) or 'no code given'}). It keeps trying every cycle.", urgent=True)
        if not st["verified"] and ok:
            verify(st, client, bodies, ok, now)
    for w in wants:
        st["touched"][w.ticker] = now
    st["touched"] = {t: ts for t, ts in st["touched"].items() if t in positions or ts > now - 30 * 86400}
    counts["markets"] = len({w.ticker for w in wants})
    if not st["went_live_ping"] and counts["placed"]:
        st["went_live_ping"] = True
        ping("Kalshi bot is live", f"Quoting {counts['markets']} markets with up to "
             f"${settings['budget_usd']:,.0f} of collateral. Stop it any time: tell Claude 'stop the Kalshi bot', "
             "or set enabled: false in initiatives/kalshi_lip/live.yaml.", urgent=True)
    hour = datetime.fromtimestamp(now, ET).hour
    if hour >= settings["daily_summary_hour_et"] and st["summary_sent"] != day:
        st["summary_sent"] = day
        start = datetime.fromisoformat(day).replace(tzinfo=ET).timestamp()
        try:
            fills = [f for f in client.fills_since(start) if f.get("ticker") in set(st["touched"])]
        except Exception:
            fills = []
        ping("Kalshi bot today", f"Account value ${st['day_start_equity']:,.2f} -> ${bal['equity']:,.2f} "
             f"({bal['equity'] - st['day_start_equity']:+,.2f}) since midnight ET.\n"
             f"Quoting {counts['markets']} markets; {len(fills)} fills today.")
    return counts


def stop_cycle(st: dict, client: Client) -> None:
    """Credentials present, switch off: cancel the bot's own orders. Also proves the key works before Danny flips
    the switch (a rejected key pings once a day)."""
    try:
        n = cancel_ours(client)
        if n:
            log(f"switch is off: cancelled {n} of the bot's orders")
    except ApiError as e:
        log(f"switch is off; account check failed (HTTP {e.status})")
        day = datetime.now(ET).date().isoformat()
        if e.status in (401, 403) and st.get("auth_ping") != day:
            st["auth_ping"] = day
            ping("Kalshi bot can't sign in", f"Kalshi refused the API key (HTTP {e.status}). Check that "
                 "KALSHI_API_KEY_ID matches the key in KALSHI_PRIVATE_KEY and that the key is still active.",
                 urgent=True)
    except Exception as e:
        log(f"switch is off; account check failed ({type(e).__name__})")


def verify(st: dict, client: Client, bodies: list[dict], ok: list[dict], now: float) -> None:
    """First orders of a run: confirm the exchange shows each on the leg and price we meant (NO bids go out as
    YES asks). A mismatch means the order mapping is wrong, so everything stops until the code is fixed."""
    by_coid = {b["client_order_id"]: b for b in bodies}
    got = {o["coid"]: o for o in client.resting()}
    checked = 0
    for r in ok:
        b = by_coid.get(r.get("client_order_id") or "")
        o = got.get(r.get("client_order_id") or "")
        if not b or not o:
            continue  # filled or not yet visible; check the next one
        leg = "yes" if b["side"] == "bid" else "no"
        price = float(b["price"]) if leg == "yes" else 1 - float(b["price"])
        if o["leg"] != leg or abs(o["price"] - price) > 1e-6 or o["ticker"] != b["ticker"]:
            halt(st, client, now, f"Order check failed: sent {leg.upper()} {price:.2f} on {b['ticker']}, exchange "
                 f"shows {o['leg'].upper()} {o['price']:.2f}.", for_good=True)
            return
        checked += 1
    if checked:
        st["verified"] = True


# --------------------------------------------------------------------------------------------- plumbing


def load(path: Path, blank):
    if path.exists():
        with gzip.open(path, "rt") as f:
            st = json.load(f)
        for k, v in blank.items():
            st.setdefault(k, v)
        return st
    return blank


def save(path: Path, st: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt") as f:
        json.dump(st, f)
    tmp.replace(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--minutes", type=float, default=55)
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    settings = load_settings()
    paper = load(PAPER_STATE, blank_paper(settings))
    if a.report:
        PAPER_SUMMARY.write_text(yaml.safe_dump(paper_report(paper, settings), sort_keys=False, width=120))
        return 0
    live = load(LIVE_STATE, blank_live())
    HELD.extend(live.get("held_pings") or [])
    client = None
    if os.environ.get("KALSHI_API_KEY_ID") and os.environ.get("KALSHI_PRIVATE_KEY"):
        try:
            client = Client(os.environ["KALSHI_API_KEY_ID"], load_key(os.environ["KALSHI_PRIVATE_KEY"]),
                            settings["env"])
        except Exception as e:
            log(f"KALSHI_PRIVATE_KEY does not load ({type(e).__name__}); staying in paper mode")
            day = datetime.now(ET).date().isoformat()
            if live.get("key_ping") != day:
                live["key_ping"] = day
                ping("Kalshi bot can't read its key", "The KALSHI_PRIVATE_KEY secret doesn't load as a private key. "
                     "Paste the whole key file into the secret, BEGIN and END lines included. The bot stays in "
                     "paper mode until then.", urgent=True)
    end = time.time() + a.minutes * 60
    while True:
        t0 = time.time()
        settings = fresh_settings(settings)
        m = mode(settings) if client is not None else "paper"
        try:
            if m == "live":
                c = live_cycle(live, settings, client, t0)
                log(f"live cycle: {c['markets']} markets, placed {c['placed']}, cancelled {c['cancelled']}, "
                    f"rejected {c['rejected']}")
            else:
                if m == "stop":
                    stop_cycle(live, client)
                paper_cycle(paper, settings, t0)
                PAPER_SUMMARY.write_text(yaml.safe_dump(paper_report(paper, settings), sort_keys=False, width=120))
                log(f"paper cycle {paper['cycles']}: {len(paper['cands'])} ranked markets")
            live["errors"] = 0
        except Exception as e:
            live["errors"] = live.get("errors", 0) + 1
            log(f"{m} cycle failed: {type(e).__name__}")
            if m == "live" and live["errors"] >= 3:
                live["errors"] = 0
                what = f"{type(e).__name__} {getattr(e, 'status', '')}".strip()
                quiet = live.get("error_ping") == datetime.now(ET).date().isoformat()
                live["error_ping"] = datetime.now(ET).date().isoformat()
                halt(live, client, t0 + 3600, f"Three cycles in a row failed ({what}); pausing an hour.", quiet=quiet)
        flush_held()
        live["held_pings"] = list(HELD)
        if client is not None or HELD:
            save(LIVE_STATE, live)
        save(PAPER_STATE, paper)
        if a.once or time.time() + settings["interval_seconds"] > end:
            break
        time.sleep(max(0.0, settings["interval_seconds"] - (time.time() - t0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
