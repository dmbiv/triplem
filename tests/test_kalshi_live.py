"""Kalshi liquidity-reward bot: signing, switch logic, order mapping, planning, reconciliation, and offline cycles."""
import base64
import json

import pytest

from initiatives.kalshi_lip import collect, live

crypto = pytest.importorskip("cryptography")


# ------------------------------------------------------------------------------------------------ signing


def test_rsa_pss_signature_verifies_and_ignores_the_query():
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    loaded = live.load_key(pem.replace("\n", "\\n"))  # a secret pasted with literal \n still loads
    sig = live.sign(loaded, "1700000000000", "get", "/trade-api/v2/portfolio/orders?status=resting")
    key.public_key().verify(base64.b64decode(sig), b"1700000000000GET/trade-api/v2/portfolio/orders",
                            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                            hashes.SHA256())


def test_ed25519_signature_verifies():
    from cryptography.hazmat.primitives.asymmetric import ed25519

    key = ed25519.Ed25519PrivateKey.generate()
    sig = live.sign(key, "1", "POST", "/trade-api/v2/portfolio/events/orders/batched")
    key.public_key().verify(base64.b64decode(sig), b"1POST/trade-api/v2/portfolio/events/orders/batched")


# ------------------------------------------------------------------------------------------- the switch


def test_live_needs_credentials_switch_and_enabled():
    on = {"enabled": True}
    creds = {"KALSHI_API_KEY_ID": "k", "KALSHI_PRIVATE_KEY": "p"}
    assert live.mode(on, {}) == "paper"
    assert live.mode(on, {"KALSHI_LIVE": "true"}) == "paper"  # switch without credentials does nothing
    assert live.mode(on, creds) == "stop"
    assert live.mode(on, {**creds, "KALSHI_LIVE": "TRUE "}) == "live"
    assert live.mode({"enabled": False}, {**creds, "KALSHI_LIVE": "true"}) == "stop"
    assert live.mode({"enabled": "yes"}, {**creds, "KALSHI_LIVE": "true"}) == "stop"  # only a real true counts


def test_settings_validate_and_include_the_live_budget():
    s = live.load_settings("strategy: cheap\nbudget_usd: 300\npaper_budgets: [100]\n")
    assert s["paper_budgets"] == [100.0, 300.0]
    assert s["skip_categories"] == ["sports"]
    with pytest.raises(ValueError):
        live.load_settings("strategy: yolo\n")
    with pytest.raises(ValueError):
        live.load_settings("interval_seconds: 300\norder_life_minutes: 10\n")  # orders would expire mid-plan
    assert live.load_settings(live.SETTINGS.read_text())["strategy"] in live.CHEAP_MAX


def test_unparseable_settings_switch_the_bot_off(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_TOKEN", "t")

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"strategy: [unclosed\n"

    monkeypatch.setattr(live.urllib.request, "urlopen", lambda *a, **k: R())
    s = live.fresh_settings({**live.DEFAULTS, "enabled": True})
    assert s["enabled"] is False


# ----------------------------------------------------------------------------------------- order mapping


def test_no_bid_goes_out_as_a_yes_ask():
    b = live.order_body("KX-1", "no", 0.07, 1000, 1_800_000_000, "tmlipabc")
    assert (b["side"], b["price"], b["count"], b["post_only"]) == ("ask", "0.9300", "1000.00", True)
    assert b["time_in_force"] == "good_till_canceled" and b["expiration_time"] == 1_800_000_000
    y = live.order_body("KX-1", "yes", 0.04, 1000, 1, "tmlipabc")
    assert (y["side"], y["price"]) == ("bid", "0.0400")


def test_parse_order_reads_new_and_legacy_fields():
    new = live.parse_order({"order_id": "1", "client_order_id": "tmlipx", "ticker": "KX-1", "book_side": "ask",
                            "outcome_side": "no", "yes_price_dollars": "0.9300", "no_price_dollars": "0.0700",
                            "remaining_count_fp": "600.00", "expiration_time": "2027-01-01T00:00:00Z"})
    assert (new["leg"], new["price"], new["remaining"]) == ("no", 0.07, 600.0)
    assert new["expires"] == 1798761600.0
    legacy = live.parse_order({"order_id": "2", "ticker": "KX-1", "side": "yes", "action": "sell",
                               "yes_price_dollars": "0.9000", "remaining_count_fp": "5"})
    assert (legacy["leg"], legacy["price"]) == ("no", 0.1)


# --------------------------------------------------------------------------------------------- planning


def cand(t, usd, coll, shard=0, yp=None, np_=0.05):
    q = {"yes_price": yp, "no_price": np_, "yes_queue": 0, "no_queue": 0, "size": 1000, "share": 1.0, "how": ""}
    return live.Cand(t, t.split("-")[0], shard, 1000.0, usd, coll, q, 0.0)


def test_select_funds_best_return_first_within_budget_market_cap_and_shard_room():
    cs = [cand("A-1", 10, 50), cand("B-1", 30, 100), cand("C-1", 5, 10), cand("D-1", 100, 150)]
    assert [c.ticker for c in live.select(cs, 160, 100)] == ["C-1", "B-1", "A-1"]  # D-1 is over the market cap
    assert [c.ticker for c in live.select(cs, 160, 100, used=100)] == ["C-1", "A-1"]
    cs2 = [cand("A-1", 10, 50, shard=1), cand("C-1", 5, 10, shard=0)]
    assert [c.ticker for c in live.select(cs2, 500, 100, shard_room={0: 20})] == ["C-1"]


def test_wants_stop_a_side_at_the_position_cap():
    c = cand("A-1", 10, 100, yp=0.04, np_=0.05)
    assert [(w.leg, w.price) for w in live.wants_for([c], {}, 2)] == [("yes", 0.04), ("no", 0.05)]
    assert [w.leg for w in live.wants_for([c], {"A-1": {"position": -2000}}, 2)] == ["yes"]
    assert [w.leg for w in live.wants_for([c], {"A-1": {"position": 2500}}, 2)] == ["no"]


def order(oid, t, leg, price, rem, expires):
    return {"order_id": oid, "coid": "tmlip" + oid, "ticker": t, "leg": leg, "price": price, "remaining": rem,
            "expires": expires}


def test_reconcile_keeps_tops_up_replaces_and_cancels():
    now = 1000.0
    wants = [live.Want("A-1", "no", 0.05, 1000), live.Want("B-1", "yes", 0.03, 1000),
             live.Want("C-1", "no", 0.02, 1000)]
    resting = [order("1", "A-1", "no", 0.05, 400.5, now + 3600),   # partly filled: keep, top up 599
               order("2", "B-1", "yes", 0.02, 1000, now + 3600),   # wrong price: replace
               order("3", "C-1", "no", 0.02, 1000, now + 60),      # about to expire: replace
               order("4", "D-1", "no", 0.05, 1000, now + 3600)]    # no longer wanted: cancel
    cancels, creates = live.reconcile(wants, resting, now, min_life=600)
    assert sorted(o["order_id"] for o in cancels) == ["2", "3", "4"]
    assert [(w.ticker, w.count) for w in creates] == [("A-1", 599.0), ("B-1", 1000.0), ("C-1", 1000.0)]
    # a full, fresh order at the right price is left alone
    cancels, creates = live.reconcile(wants[:1], [order("1", "A-1", "no", 0.05, 1000, now + 3600)], now, 600)
    assert cancels == [] and creates == []


def test_own_size_is_removed_from_the_book_before_planning():
    assert live.without_ours([(0.06, 1500.0), (0.05, 1000.0)], [(0.06, 1000.0), (0.05, 1000.0)]) == [(0.06, 500.0)]


# ------------------------------------------------------------------------------------------ offline cycles


PROG = {"incentive_type": "liquidity", "paid_out": False, "market_ticker": "KXTEST-1", "series_ticker": "KXTEST",
        "start_date": "2027-01-01T00:00:00Z", "end_date": "2027-02-01T00:00:00Z",
        "period_reward": 31 * 100 * 10000, "target_size_fp": "1000.00"}  # $100 a day for 31 days
NOW = 1_800_000_000.0  # 2027-01-15


def fake_public(path, params=None, tries=5):
    if path == "/incentive_programs":
        return {"incentive_programs": [PROG]}
    if path == "/markets":
        return {"markets": [{"ticker": "KXTEST-1", "status": "active", "result": "", "exchange_index": 0,
                             "close_time": "2027-02-01T00:00:00Z"}]}
    if path.startswith("/series/"):
        return {"series": {"category": "Economics"}}
    if path.endswith("/orderbook"):  # YES bid 0.93 x 5000, NO bid 0.04 x 4000: the long shot is NO
        return {"orderbook_fp": {"yes_dollars": [["0.9300", "5000.00"]], "no_dollars": [["0.0400", "4000.00"]]}}
    if path == "/markets/trades":
        return {"trades": [], "cursor": ""}
    return None


def test_paper_cycle_quotes_the_long_shot_and_accrues_rewards(monkeypatch):
    monkeypatch.setattr(collect, "get", fake_public)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    s = live.load_settings("strategy: cheap\nbudget_usd: 250\npaper_budgets: [10, 250]\n")
    st = live.blank_paper(s)
    live.paper_cycle(st, s, NOW)
    q = st["accounts"]["250"]["quotes"]["KXTEST-1"]
    assert (q["yes_price"], q["no_price"], q["share"]) == (None, 0.05, 0.5)  # owns the NO side; YES stays others'
    assert st["accounts"]["10"]["quotes"] == {}  # $50 of collateral does not fit a $10 account
    live.paper_cycle(st, s, NOW + 3600)  # an hour, no trades: half the $100/day pool for one hour
    assert abs(st["accounts"]["250"]["rewards"] - 100 / 24 / 2) < 1e-6
    rep = live.paper_report(st, s)
    assert rep["accounts"]["$250"]["net_per_day"] == pytest.approx(50.0, rel=1e-6)
    json.dumps(rep)


class FakeClient:
    def __init__(self, equity=1000.0):
        self.equity = equity
        self.orders = {}
        self.created, self.cancelled = [], []

    def balance(self):
        return {"cash": self.equity, "equity": self.equity, "shards": {0: self.equity}}

    def resting(self):
        return list(self.orders.values())

    def positions(self):
        return {}

    def fills_since(self, since):
        return []

    def create(self, bodies):
        out = []
        for b in bodies:
            oid = str(len(self.created))
            self.created.append(b)
            leg = "yes" if b["side"] == "bid" else "no"
            price = float(b["price"]) if leg == "yes" else round(1 - float(b["price"]), 4)
            self.orders[oid] = {"order_id": oid, "coid": b["client_order_id"], "ticker": b["ticker"], "leg": leg,
                                "price": price, "remaining": float(b["count"]), "expires": b["expiration_time"]}
            out.append({"order_id": oid, "client_order_id": b["client_order_id"], "error": None})
        return out

    def cancel(self, orders):
        for o in orders:
            self.cancelled.append(o["order_id"])
            self.orders.pop(o["order_id"], None)
        return [{"order_id": o["order_id"], "error": None} for o in orders]


def test_live_cycle_places_verifies_and_then_holds(monkeypatch):
    monkeypatch.setattr(collect, "get", fake_public)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    monkeypatch.setattr(live, "ping", lambda *a, **k: None)
    s = live.load_settings("strategy: cheap\nbudget_usd: 250\n")
    st, c = live.blank_live(), FakeClient()
    n = live.live_cycle(st, s, c, NOW)
    assert n["placed"] == 1 and st["verified"]
    b = c.created[0]
    assert (b["side"], b["price"], b["post_only"]) == ("ask", "0.9500", True)
    # next cycle: our own 1000 at NO 0.05 is in the book now; the plan must not outbid itself
    book = {"orderbook_fp": {"yes_dollars": [["0.9300", "5000.00"]],
                             "no_dollars": [["0.0400", "4000.00"], ["0.0500", "1000.00"]]}}
    monkeypatch.setattr(collect, "get", lambda p, params=None, tries=5: book if p.endswith("/orderbook")
                        else fake_public(p, params))
    n = live.live_cycle(st, s, c, NOW + 300)
    assert n["placed"] == 0 and n["cancelled"] == 0 and len(c.orders) == 1


def test_live_cycle_stops_at_the_daily_loss_limit(monkeypatch):
    monkeypatch.setattr(collect, "get", fake_public)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    pings = []
    monkeypatch.setattr(live, "ping", lambda *a, **k: pings.append(a[0]))
    s = live.load_settings("strategy: cheap\nmax_daily_loss_usd: 50\n")
    st, c = live.blank_live(), FakeClient(1000.0)
    live.live_cycle(st, s, c, NOW)
    assert len(c.orders) == 1
    c.equity = 940.0
    live.live_cycle(st, s, c, NOW + 300)
    assert c.orders == {} and st["halt_until"] > NOW + 300 and "Kalshi bot stopped" in pings
    assert live.live_cycle(st, s, c, NOW + 600)["placed"] == 0  # stays off until midnight ET


def test_verify_halts_for_good_on_a_leg_mismatch(monkeypatch):
    monkeypatch.setattr(live, "ping", lambda *a, **k: None)
    st, c = live.blank_live(), FakeClient()
    body = live.order_body("KX-1", "no", 0.05, 1000, NOW + 1800, "tmlipz")
    c.orders["9"] = {"order_id": "9", "coid": "tmlipz", "ticker": "KX-1", "leg": "yes", "price": 0.95,
                     "remaining": 1000.0, "expires": NOW + 1800}
    live.verify(st, c, [body], [{"order_id": "9", "client_order_id": "tmlipz"}], NOW)
    assert st["halted_for_good"] and c.orders == {}


def test_live_cycle_with_cash_on_the_wrong_shard_places_nothing_and_says_why(monkeypatch):
    monkeypatch.setattr(collect, "get", fake_public)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    pings = []
    monkeypatch.setattr(live, "ping", lambda *a, **k: pings.append((a[0], a[1])))
    s = live.load_settings("strategy: cheap\n")
    c = FakeClient(1000.0)
    c.balance = lambda: {"cash": 1000.0, "equity": 1000.0, "shards": {3: 1000.0}}
    st = live.blank_live()
    assert live.live_cycle(st, s, c, NOW)["placed"] == 0
    assert pings and pings[0][0] == "Kalshi bot is on but quoting nothing" and "exchange 3" in pings[0][1]
    live.live_cycle(st, s, c, NOW + 300)
    assert len(pings) == 1  # once a day


def test_live_cycle_cancels_and_waits_when_no_programs_are_listed(monkeypatch):
    monkeypatch.setattr(collect, "get", fake_public)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    pings = []
    monkeypatch.setattr(live, "ping", lambda *a, **k: pings.append(a[0]))
    s = live.load_settings("strategy: cheap\n")
    st, c = live.blank_live(), FakeClient()
    live.live_cycle(st, s, c, NOW)
    assert len(c.orders) == 1
    monkeypatch.setattr(collect, "get", lambda p, params=None, tries=5: {"incentive_programs": []}
                        if p == "/incentive_programs" else fake_public(p, params))
    for i in range(1, 5):
        live.live_cycle(st, s, c, NOW + 300 * i)
    assert c.orders == {} and pings.count("Kalshi bot paused: no reward programs listed") == 1


def test_paper_cap_drops_a_full_side_and_rescores():
    c = cand("A-1", 10, 100, yp=0.04, np_=0.05)
    assert live.capped(c, 0, 2, None) == c.quote
    book = ([(0.03, 2000.0)], [(0.04, 2000.0)], 1000.0)  # others' YES bids at 3c, NO bids at 4c
    q = live.capped(c, -2000, 2, book)  # 2,000 NO already held: stop bidding NO
    assert q["no_price"] is None and q["yes_price"] == 0.04 and q["share"] == 0.5
    assert live.capped(cand("B-1", 10, 50, np_=0.05), -2000, 2, book) is None


def test_bad_private_key_pings_and_stays_on_paper(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "DATA", tmp_path)
    monkeypatch.setattr(live, "PAPER_STATE", tmp_path / "p.json.gz")
    monkeypatch.setattr(live, "PAPER_SUMMARY", tmp_path / "p.yaml")
    monkeypatch.setattr(live, "LIVE_STATE", tmp_path / "l.json.gz")
    monkeypatch.setattr(collect, "get", fake_public)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("KALSHI_API_KEY_ID", "k")
    monkeypatch.setenv("KALSHI_PRIVATE_KEY", "not a key")
    monkeypatch.setenv("KALSHI_LIVE", "true")
    pings = []
    monkeypatch.setattr(live, "ping", lambda *a, **k: pings.append(a[0]))
    assert live.main(["--once"]) == 0
    assert pings == ["Kalshi bot can't read its key"] and (tmp_path / "p.yaml").exists()


def test_three_cycles_of_rejections_ping_once(monkeypatch):
    monkeypatch.setattr(collect, "get", fake_public)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    pings = []
    monkeypatch.setattr(live, "ping", lambda *a, **k: pings.append((a[0], a[1])))
    s = live.load_settings("strategy: cheap\n")
    c = FakeClient()
    c.create = lambda bodies: [{"order_id": None, "client_order_id": b["client_order_id"],
                                "error": {"code": "invalid_order", "message": "x"}} for b in bodies]
    st = live.blank_live()
    for i in range(4):
        live.live_cycle(st, s, c, NOW + 300 * i)
    assert [t for t, _ in pings] == ["Kalshi bot: every order rejected"] and "invalid_order" in pings[0][1]
    assert "KXTEST-1" in st["touched"]


def test_stop_mode_cancels_our_orders_and_flags_a_refused_key(monkeypatch):
    pings = []
    monkeypatch.setattr(live, "ping", lambda *a, **k: pings.append(a[0]))
    c = FakeClient()
    c.orders["1"] = {"order_id": "1", "coid": "tmlip1", "ticker": "KX-1", "leg": "no", "price": 0.05,
                     "remaining": 1000.0, "expires": NOW}
    st = live.blank_live()
    live.stop_cycle(st, c)
    assert c.orders == {} and pings == []

    def refused():
        raise live.ApiError(401, "unauthorized")

    c.resting = refused
    live.stop_cycle(st, c)
    live.stop_cycle(st, c)
    assert pings == ["Kalshi bot can't sign in"]


def test_pings_wait_out_quiet_hours_and_collapse_by_title(monkeypatch):
    from core import notify

    sent = []
    quiet = {"on": True}
    monkeypatch.setattr(notify, "in_quiet_hours", lambda now, spec=None: quiet["on"])
    monkeypatch.setattr(notify, "channel_name", lambda: "ntfy")
    monkeypatch.setitem(notify.SENDERS, "ntfy", lambda t, m, lvl: sent.append((t, m, lvl)))
    live.HELD.clear()
    live.ping("Kalshi bot stopped", "first", urgent=True)
    live.ping("Kalshi bot stopped", "second", urgent=True)
    live.flush_held()
    assert sent == [] and len(live.HELD) == 2
    quiet["on"] = False
    live.flush_held()
    assert sent == [("Kalshi bot stopped", "second", "urgent")] and live.HELD == []
