"""Pure simulation logic for quoting Kalshi markets under the Liquidity Incentive Program (LIP).

No network and no LLM. collect.py feeds it real order books, real trade prints and real settlements.

Kalshi's scoring (help article + CFTC filing effective 2026-10-28), per one-second snapshot and per side:
- Walk down the bids from the best price, adding size until Target Size is reached; orders past that point
  do not count. If a side never reaches Target Size, the whole snapshot is excluded (nobody is paid).
- The Reference Price is the first level where cumulative size reaches one fifth of Target Size.
- An order at or above the Reference Price scores size x 1.0; below it, size x 0.5 ** ticks_below.
- A user's side score is their share of that side's scored size; snapshot score = yes share + no share.
- Payout = (user's total snapshot score / everyone's) x pool x (counted snapshots / all snapshots).
So with both sides qualifying, a user's slice of the pool for an interval is (yes_share + no_share) / 2.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

TICK = 0.01
DISCOUNT = 0.5


def r2(x: float) -> float:
    return round(x + 1e-12, 2)


def side_share(levels: list[tuple[float, float]], our_price: float | None, our_qty: float,
               target: float, discount: float = DISCOUNT) -> tuple[float, bool]:
    """Our share of one side's score and whether the side reaches Target Size.

    levels: other participants' bids on this side, best (highest) first, as (price, qty).
    We sit behind every existing order at the same price (conservative queue position).
    """
    book: list[tuple[float, float, bool]] = []  # (price, qty, ours)
    placed = our_price is None or our_qty <= 0
    for p, q in levels:
        if not placed and our_price > p + 1e-9:
            book.append((our_price, our_qty, True))
            placed = True
        book.append((p, q, False))
        if not placed and abs(our_price - p) < 1e-9:
            book.append((our_price, our_qty, True))  # joins behind the existing size at this price
            placed = True
    if not placed:
        book.append((our_price, our_qty, True))
    total = sum(q for _, q, _ in book)
    if total + 1e-9 < target:
        return 0.0, False
    ref = None
    cum = 0.0
    for p, q, _ in book:
        cum += q
        if cum + 1e-9 >= target / 5:
            ref = p
            break
    cum = 0.0
    ours = tot = 0.0
    for p, q, mine in book:
        if cum >= target - 1e-9:
            break
        take = min(q, target - cum)
        cum += take
        ticks = max(0, round((ref - p) / TICK)) if ref is not None else 0
        w = 1.0 if p >= ref - 1e-9 else discount ** ticks
        tot += take * w
        if mine:
            ours += take * w
    return (ours / tot if tot > 0 else 0.0), True


@dataclass
class Quote:
    yes_price: float | None
    no_price: float | None
    yes_queue: float  # contracts ahead of us at our YES price when posted
    no_queue: float
    size: float
    share: float  # our slice of the pool while this quote rests: (yes_share + no_share) / 2, or 0 if excluded
    how: str


def plan_quote(yes: list[tuple[float, float]], no: list[tuple[float, float]], target: float,
               mode: str = "fair") -> Quote | None:
    """Choose our two bids for one market.

    fair: never bid through the book's midpoint (keep at least one tick of edge), improve the best bid by one
          tick when that keeps the edge, otherwise join it; skip markets with an empty side.
    wide: like fair, but also fill empty sides at 1c (Kalshi's formula has no spread limit).
    cheap: quote only sides priced at or under CHEAP_MAX (the long-shot side), so resting collateral and the
           worst loss per fill stay a few cents per contract; this is the low-capital way to start.
    """
    if mode == "cheap":
        return plan_cheap(yes, no, target)
    if mode == "cheap10":
        return plan_cheap(yes, no, target, 0.10)
    by = yes[0][0] if yes else None
    bn = no[0][0] if no else None

    def pick(best: float, fair_cap: float, other_price: float) -> float | None:
        cap = min(r2(1 - other_price - TICK), fair_cap)  # never cross the other side, never pay past fair
        if r2(best + TICK) <= cap + 1e-9:
            return r2(best + TICK)
        if best <= cap + 1e-9:
            return best
        return None  # the best bid is already through our fair cap: leave this side alone

    if by is None or bn is None:
        if mode != "wide":
            return None
        # Fill only the empty side(s) at 1c; the other side must already hold Target Size for anyone to be paid.
        py = TICK if by is None else None
        pn = TICK if bn is None else None
    else:
        mid = (by + (1 - bn)) / 2
        fy = r2(math.floor((mid - TICK) / TICK + 1e-9) * TICK)
        fn = r2(math.floor((1 - mid - TICK) / TICK + 1e-9) * TICK)
        py = pick(by, fy, bn)
        pn = pick(bn, fn, py if py is not None else by)
    if py is None and pn is None:
        return None
    sy, qy = side_share(yes, py, target if py else 0, target)
    sn, qn = side_share(no, pn, target if pn else 0, target)
    share = (sy + sn) / 2 if (qy and qn) else 0.0
    yq = sum(q for p, q in yes if py is not None and abs(p - py) < 1e-9)
    nq = sum(q for p, q in no if pn is not None and abs(p - pn) < 1e-9)
    how = f"YES {'none' if py is None else f'{py:.2f}'} / NO {'none' if pn is None else f'{pn:.2f}'}"
    return Quote(py, pn, yq, nq, target, share, how)


CHEAP_MAX = 0.05


def plan_cheap(yes: list[tuple[float, float]], no: list[tuple[float, float]], target: float,
               cheap_max: float = CHEAP_MAX) -> Quote | None:
    by = yes[0][0] if yes else None
    bn = no[0][0] if no else None

    def pick(best: float | None, other: float | None) -> float | None:
        cap = cheap_max if other is None else min(cheap_max, r2(1 - other - TICK))
        if best is None:
            return TICK if cap + 1e-9 >= TICK else None
        if r2(best + TICK) <= cap + 1e-9:
            return r2(best + TICK)
        if best <= cap + 1e-9:
            return best
        return None

    py = pick(by, bn)
    pn = pick(bn, py if py is not None else by)
    if py is None and pn is None:
        return None
    sy, qy = side_share(yes, py, target if py else 0, target)
    sn, qn = side_share(no, pn, target if pn else 0, target)
    share = (sy + sn) / 2 if (qy and qn) else 0.0
    if share <= 0:
        return None
    yq = sum(q for p, q in yes if py is not None and abs(p - py) < 1e-9)
    nq = sum(q for p, q in no if pn is not None and abs(p - pn) < 1e-9)
    how = f"YES {'none' if py is None else f'{py:.2f}'} / NO {'none' if pn is None else f'{pn:.2f}'}"
    return Quote(py, pn, yq, nq, target, share, how)


@dataclass
class Position:
    yes: float = 0.0
    yes_cost: float = 0.0
    no: float = 0.0
    no_cost: float = 0.0
    fills: int = 0

    def capital(self) -> float:
        # Kalshi nets a YES/NO pair in one market into $1 that is paid back, so only the unpaired part ties cash.
        pairs = min(self.yes, self.no)
        avg_y = self.yes_cost / self.yes if self.yes else 0.0
        avg_n = self.no_cost / self.no if self.no else 0.0
        return (self.yes - pairs) * avg_y + (self.no - pairs) * avg_n

    def value(self, yes_prob: float) -> float:
        return self.yes * yes_prob + self.no * (1 - yes_prob)

    def cost(self) -> float:
        return self.yes_cost + self.no_cost


def maker_fee(rate: float, qty: float, price: float) -> float:
    """Kalshi maker fee on a fill: round up(rate x C x P x (1 - P)) to the cent; rate is 0 on most series."""
    if rate <= 0 or qty <= 0:
        return 0.0
    return math.ceil(rate * qty * price * (1 - price) * 100 - 1e-9) / 100


def apply_fills(q: Quote, trades: list[dict], pos: Position, fee_rate: float = 0.0) -> tuple[float, float]:
    """Fill our resting bids from real trade prints that would have reached them.

    A taker positioned for NO (taker_outcome_side == 'no') sells into YES bids at yes_price; a taker positioned
    for YES sells into NO bids at no_price. A print strictly through our price fills us (we were better than
    the level it hit); a print at our price first consumes the size that was queued ahead of us.
    Returns the remaining resting (yes, no) size after the fills.
    """
    left_y = q.size if q.yes_price is not None else 0.0
    left_n = q.size if q.no_price is not None else 0.0
    ahead_y, ahead_n = q.yes_queue, q.no_queue
    for t in trades:
        n = t["count"]
        if t["taker"] == "no" and left_y > 0:
            p = t["yes_price"]
            if p < q.yes_price - 1e-9:
                f = min(left_y, n)
            elif abs(p - q.yes_price) < 1e-9:
                use = min(ahead_y, n)
                ahead_y -= use
                f = min(left_y, n - use)
            else:
                f = 0.0
            if f > 0:
                left_y -= f
                pos.yes += f
                pos.yes_cost += f * q.yes_price + maker_fee(fee_rate, f, q.yes_price)
                pos.fills += 1
        elif t["taker"] == "yes" and left_n > 0:
            p = t["no_price"]
            if p < q.no_price - 1e-9:
                f = min(left_n, n)
            elif abs(p - q.no_price) < 1e-9:
                use = min(ahead_n, n)
                ahead_n -= use
                f = min(left_n, n - use)
            else:
                f = 0.0
            if f > 0:
                left_n -= f
                pos.no += f
                pos.no_cost += f * q.no_price + maker_fee(fee_rate, f, q.no_price)
                pos.fills += 1
    return left_y, left_n


def settle(pos: Position, result: str) -> float:
    """Payout at settlement minus cost; result is 'yes' or 'no'."""
    pay = pos.yes if result == "yes" else pos.no if result == "no" else 0.5 * (pos.yes + pos.no)
    return pay - pos.cost()


@dataclass
class Book:
    """Running totals for one strategy."""
    rewards: float = 0.0
    realized: float = 0.0
    settled_markets: int = 0
    positions: dict = field(default_factory=dict)
    reward_by: dict = field(default_factory=dict)
    realized_by: dict = field(default_factory=dict)
    capital_by: dict = field(default_factory=dict)  # ticker -> time-weighted capital (dollar-hours)
