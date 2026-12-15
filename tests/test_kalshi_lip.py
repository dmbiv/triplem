"""Kalshi liquidity-reward simulator: scoring, quoting, fills, settlement, and one offline collector step."""
import json

from initiatives.kalshi_lip import collect, sim


def test_side_share_improving_owns_the_side():
    assert sim.side_share([(0.41, 5000)], 0.42, 1000, 1000) == (1.0, True)


def test_side_share_joining_a_full_level_scores_nothing():
    assert sim.side_share([(0.41, 5000)], 0.41, 1000, 1000) == (0.0, True)


def test_side_share_partial_queue():
    share, ok = sim.side_share([(0.41, 300)], 0.41, 1000, 1000)
    assert ok and abs(share - 0.7) < 1e-9


def test_side_short_of_target_excludes_snapshot():
    assert sim.side_share([(0.41, 300)], None, 0, 1000) == (0.0, False)


def test_discount_below_reference():
    # others: 200 at 0.50 sets the reference (target/5 = 200); our 1000 at 0.48 is two ticks below -> weight 0.25
    share, ok = sim.side_share([(0.50, 200)], 0.48, 1000, 1000)
    assert ok
    assert abs(share - (800 * 0.25) / (200 + 800 * 0.25)) < 1e-9


def test_plan_fair_improves_inside_midpoint():
    q = sim.plan_quote([(0.41, 5000)], [(0.55, 4000)], 1000, "fair")
    assert (q.yes_price, q.no_price, q.share) == (0.42, 0.56, 1.0)
    assert q.yes_price + q.no_price < 1  # never crosses itself


def test_plan_fair_skips_one_sided_book_wide_fills_it():
    assert sim.plan_quote([(0.99, 4000)], [], 1000, "fair") is None
    q = sim.plan_quote([(0.99, 4000)], [], 1000, "wide")
    assert q.yes_price is None and q.no_price == 0.01 and q.share == 0.5


def test_fills_through_and_at_price():
    q = sim.Quote(0.42, 0.56, 0, 300, 1000, 1.0, "")
    pos = sim.Position()
    trades = [{"count": 400, "yes_price": 0.40, "no_price": 0.60, "taker": "no", "t": 1},   # through our YES bid
              {"count": 500, "yes_price": 0.44, "no_price": 0.56, "taker": "yes", "t": 2}]  # at our NO bid, 300 ahead
    left_y, left_n = sim.apply_fills(q, trades, pos)
    assert pos.yes == 400 and abs(pos.yes_cost - 168) < 1e-9
    assert pos.no == 200 and left_n == 800 and left_y == 600


def test_settlement():
    pos = sim.Position(yes=400, yes_cost=168, no=200, no_cost=112)
    assert abs(sim.settle(pos, "yes") - (400 - 280)) < 1e-9
    assert abs(sim.settle(pos, "no") - (200 - 280)) < 1e-9


def test_collector_step_offline(monkeypatch, tmp_path):
    monkeypatch.setattr(collect, "DATA", tmp_path)
    monkeypatch.setattr(collect, "STATE", tmp_path / "state.json.gz")
    monkeypatch.setattr(collect, "SUMMARY", tmp_path / "summary.yaml")
    monkeypatch.setattr(collect, "RUNS", tmp_path / "runs.jsonl")
    clock = {"now": 1_800_000_000.0}
    monkeypatch.setattr(collect.time, "time", lambda: clock["now"])
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    prog = {"incentive_type": "liquidity", "paid_out": False, "market_ticker": "KXTEST-1", "series_ticker": "KXTEST",
            "start_date": "2027-01-01T00:00:00Z", "end_date": "2027-02-01T00:00:00Z",
            "period_reward": 31 * 100 * 10000, "target_size_fp": "1000.00"}  # $100 a day for 31 days

    def fake_get(path, params=None, tries=5):
        if path == "/incentive_programs":
            return {"incentive_programs": [prog]}
        if path == "/markets":
            return {"markets": [{"ticker": "KXTEST-1", "status": "active", "result": ""}]}
        if path.endswith("/orderbook"):
            return {"orderbook_fp": {"yes_dollars": [["0.4100", "5000.00"]], "no_dollars": [["0.5500", "4000.00"]]}}
        if path == "/markets/trades":
            return {"trades": [], "cursor": ""}
        return None

    monkeypatch.setattr(collect, "get", fake_get)
    st = collect.load_state()
    assert collect.step(st)
    assert st["quotes"]["fair"]["KXTEST-1"]["share"] == 1.0
    clock["now"] += 3600  # one hour later, no trades: full share of one hour of a $100/day pool
    assert collect.step(st)
    assert abs(st["books"]["fair"]["rewards"] - 100 / 24) < 1e-6
    collect.report(st)
    assert (tmp_path / "summary.yaml").exists()
    assert json.loads((tmp_path / "runs.jsonl").read_text().splitlines()[-1])["fair_quotes"] == 1


def test_plan_quote_cheap_takes_only_the_long_shot_side():
    from initiatives.kalshi_lip.sim import plan_quote
    # near-certain NO: YES bid 1c (300), NO bid 97c (5000); target 1000
    yes = [(0.01, 300.0)]
    no = [(0.97, 5000.0)]
    q = plan_quote(yes, no, 1000, "cheap")
    assert q is not None and q.yes_price == 0.02 and q.no_price is None
    assert 0.4 < q.share <= 0.5  # we own the YES side; the NO side belongs to others


def test_plan_quote_cheap_never_crosses():
    from initiatives.kalshi_lip.sim import plan_quote
    q = plan_quote([(0.01, 5000.0)], [(0.98, 5000.0)], 1000, "cheap")
    # YES may not go above 1c without crossing the 98c NO bid, so it joins at 1c behind 5000
    assert q is None or q.yes_price == 0.01


def test_collector_credits_average_of_start_and_end_share(monkeypatch, tmp_path):
    """If someone outbids our quote during the interval, we only get credit for the average share."""
    monkeypatch.setattr(collect, "DATA", tmp_path)
    monkeypatch.setattr(collect, "STATE", tmp_path / "state.json.gz")
    monkeypatch.setattr(collect, "SUMMARY", tmp_path / "summary.yaml")
    monkeypatch.setattr(collect, "RUNS", tmp_path / "runs.jsonl")
    clock = {"now": 1_800_000_000.0}
    monkeypatch.setattr(collect.time, "time", lambda: clock["now"])
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    prog = {"incentive_type": "liquidity", "paid_out": False, "market_ticker": "KXTEST-1", "series_ticker": "KXTEST",
            "start_date": "2027-01-01T00:00:00Z", "end_date": "2027-02-01T00:00:00Z",
            "period_reward": 31 * 100 * 10000, "target_size_fp": "1000.00"}
    book = {"yes": [["0.4100", "5000.00"]], "no": [["0.5500", "4000.00"]]}

    def fake_get(path, params=None, tries=5):
        if path == "/incentive_programs":
            return {"incentive_programs": [prog]}
        if path == "/markets":
            return {"markets": [{"ticker": "KXTEST-1", "status": "active", "result": ""}]}
        if path.endswith("/orderbook"):
            return {"orderbook_fp": {"yes_dollars": book["yes"], "no_dollars": book["no"]}}
        if path == "/markets/trades":
            return {"trades": [], "cursor": ""}
        return None

    monkeypatch.setattr(collect, "get", fake_get)
    st = collect.load_state()
    assert collect.step(st)
    q = st["quotes"]["fair"]["KXTEST-1"]
    assert q["share"] == 1.0 and q["yes_price"] == 0.42 and q["no_price"] == 0.56
    # by the next run another trader sits at 43c YES with 1000 (full target): our 42c YES bid scores 0.5x on 0 of
    # the first 1000 contracts, so our YES side share is 0 and the market share falls from 1.0 to 0.5
    book["yes"] = [["0.4100", "5000.00"], ["0.4300", "1000.00"]]
    clock["now"] += 3600
    assert collect.step(st)
    assert abs(st["books"]["fair"]["rewards"] - 100 / 24 * 0.75) < 1e-6


def test_maker_fee_rounds_up_and_lands_in_cost():
    from initiatives.kalshi_lip import sim
    assert sim.maker_fee(0.0, 1000, 0.5) == 0.0
    assert sim.maker_fee(0.0175, 1000, 0.5) == 4.38  # 0.0175 x 1000 x 0.25 = 4.375 -> 4.38
    q = sim.Quote(0.50, None, 0.0, 0.0, 1000, 1.0, "x")
    pos = sim.Position()
    sim.apply_fills(q, [{"count": 100, "yes_price": 0.49, "no_price": 0.51, "taker": "no", "t": 1}], pos, 0.0175)
    assert pos.yes == 100 and abs(pos.yes_cost - (50.0 + 0.44)) < 1e-9  # 0.0175 x 100 x 0.25 = 0.4375 -> 0.44


def test_plan_quote_cheap10_reaches_further():
    from initiatives.kalshi_lip.sim import plan_quote
    yes, no = [(0.07, 300.0)], [(0.90, 5000.0)]
    assert plan_quote(yes, no, 1000, "cheap") is None          # 8c is above the 5c cap
    q = plan_quote(yes, no, 1000, "cheap10")
    assert q is not None and q.yes_price == 0.08 and q.no_price is None


def test_budget_curve_funds_best_return_first():
    from initiatives.kalshi_lip.collect import budget_curve
    ranked = [("A", 10.0, 100.0), ("B", 5.0, 100.0), ("C", 1.0, 1000.0)]
    out = budget_curve(ranked, [100, 250])
    assert out["$100"]["usd_per_day"] == 10.0
    assert out["$250"]["usd_per_day"] == 15.05


def test_series_category_unknown_is_blank(monkeypatch):
    import initiatives.kalshi_lip.collect as c
    monkeypatch.setattr(c, "get", lambda *a, **k: None)
    st = {}
    assert c.series_category(st, "KXFOO") == ""
    assert st["series_cat"]["KXFOO"] == ""


def test_gemini_static_skips_short_crypto_and_sports_and_funds_best_first():
    from initiatives.kalshi_lip.static_gemini import budget_curve, calm_events, estimate
    ev = [{"daily_pool": 500, "makers": 0, "category": "Bitcoin", "recurring_minutes": 5},
          {"daily_pool": 50, "makers": 0, "category": "International", "recurring_minutes": None},
          {"daily_pool": 50, "makers": 9, "category": "Presidential", "recurring_minutes": None},
          {"daily_pool": 50, "makers": 1, "category": "Pro Football", "recurring_minutes": None}]
    calm = calm_events(ev)
    assert [e["category"] for e in calm] == ["International", "Presidential"]
    assert estimate(calm, 100, 100)["gross_usd_per_day"] == 50 + 50 * 100 / 1000
    first = budget_curve(calm, (100,))[0]
    assert first["events_quoted"] == 1 and first["gross_usd_per_day"] == 50


def test_gemini_books_scores_join_best_and_shares_pool_across_contracts():
    from initiatives.kalshi_lip.gemini_books import contract_scores, event_plan
    cfg = {"min_spread_floor": "0.001", "spread_penalty_exponent": "2", "max_spread_cents": 10}
    sc = contract_scores({"bids": [["0.40", "300"]], "asks": [["0.44", "300"]]}, cfg)
    assert sc["mid"] == 0.42 and sc["bid"] == 0.40 and sc["ask"] == 0.44
    assert abs(sc["ours"] / sc["others"] - 100 / 300) < 1e-9          # same distance, a third of the size
    assert contract_scores({"bids": [], "asks": [["0.99", "10"]]}, cfg) is None      # nothing to anchor on: skip
    wide = contract_scores({"bids": [["0.01", "20"]], "asks": [["0.99", "10"]]}, cfg, last=0.06)
    assert wide["bid"] == 0.04 and wide["ask"] == 0.08 and wide["mid"] == 0.06
    assert wide["others"] > 0                                           # the 0.01 bid is within 10c of the new mid
    plan = event_plan(50.0, [{"symbol": "A", **sc}, {"symbol": "B", **wide}])
    assert plan[0]["contract"] == "B" and 0 < plan[0]["share"] < 1


def test_out_of_sample_ranks_before_and_scores_after():
    from initiatives.kalshi_lip import collect as c
    h = 3600.0
    st = {"started": 0.0, "last_ts": 24 * h, "split": {"ts": 12 * h, "books": {}}, "books": {}}
    # series A earned $12 in the first 12h on $100 of capital, then lost $6 in the next 12h; B earned $3 then $3
    st["split"]["books"]["cheap"] = {"reward_by": {"A": 12.0, "B": 3.0}, "realized_by": {},
                                     "dh": {"A-1": 100 * 12, "B-1": 100 * 12}}
    st["books"]["cheap"] = {"reward_by": {"A": 6.0, "B": 6.0}, "realized_by": {},
                            "dollar_hours_by": {"A-1": 100 * 24, "B-1": 100 * 24}}
    o = c.out_of_sample(st, "cheap", budgets=[100, 200])
    assert o["ranked_on_hours"] == 12.0 and o["scored_on_hours"] == 12.0
    assert o["curve"]["$100"]["usd_per_day"] == -12.0   # A ranked first on the first half, lost $6 in 12h
    assert o["curve"]["$200"]["usd_per_day"] == -6.0    # plus B's +$3 in 12h
