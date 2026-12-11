"""Flow-velocity scalper for the pump.fun 6h paper sprint (pumpfun-replay/v2).

Idea: a fresh launch that is going to keep moving usually shows it in the
first handful of slots as *breadth* -- several distinct wallets buying, the
creator putting real SOL in (but not so much that they own the float), and
almost nobody selling yet.  This bot watches every launch's opening flow,
scores that breadth, and only buys launches whose opening tape looks like a
crowd arriving rather than one wallet painting the curve.

Entries are decided inside a launch's first ENTRY_WINDOW_SLOTS slots, while
the price is still close to launch; after that the coin is left alone for
good (one decision per coin, no rebuys, so every fill also counts toward the
distinct-coin guardrail).  Stake follows the score but the harness order cap
(1% of real reserves) binds first, so size tracks liquidity.  Exits are
mechanical: take profit, stop loss, a trailing give-back once well in
profit, a hard time stop, or an immediate exit if the creator sells.

If the distinct-coin count falls behind the pace needed for the 20-coin
round-trip guardrail over a 6-hour window, small filler buys on a looser
filter keep the guardrail reachable in a quiet window.  Sixteen parameter
variants were graded on the kit's dev window; the shipped set (decide in
the first 10 slots, at least 6 distinct buyers, score at least 6.5, base
stake 0.09 SOL, +30%/-6% exits, 35-slot time stop) was the least negative
of them there (-0.134 SOL, 91 round trips, 2.46% max drawdown), which is
a variance ticket on the fresh final window, not a proven edge.
Deterministic: no clock, no randomness, no network, no files.  Paper
money only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry gates -----------------------------------------------------------
ENTRY_WINDOW_SLOTS = 10
MIN_BUYERS = 6
CREATOR_MIN = int(0.3 * SOL)   # creator skin in the game, lower bound
CREATOR_MAX = int(4.0 * SOL)   # ... and upper bound (float domination)
RESERVE_MIN = int(3 * SOL)     # real SOL reserves band
RESERVE_MAX = int(45 * SOL)
MAX_SELL_RATIO = 0.20          # sell flow vs buy flow
RUNUP_MIN = 1.02               # price vs launch price
RUNUP_MAX = 1.60
MIN_SCORE = 6.5
BASE_STAKE = int(0.09 * SOL)
STAKE_PER_POINT = int(0.012 * SOL)
MIN_BUY = int(0.011 * SOL)     # clears the 0.01 SOL round-trip floor

# --- exits -----------------------------------------------------------------
TAKE_PROFIT = 1.30
STOP_LOSS = 0.94
TRAIL_ARM = 1.15               # trailing exit arms above this multiple
TRAIL_GIVEBACK = 0.94          # exit if price falls to 94% of peak
TIME_STOP_SLOTS = 35

# --- guardrail pacing ------------------------------------------------------
# The final window is 6 hours; at roughly 2.5 slots a second that is about
# 54k slots, so filler pacing is measured against that horizon even though
# the dev window runs longer.
WINDOW_SLOTS = 54_000          # ~6 hours of slots
TARGET_COINS = 28
FILLER_STAKE = int(0.013 * SOL)
FILLER_MIN_BUYERS = 2
FILLER_RESERVE_MIN = int(1.2 * SOL)
FILLER_MAX_SELL_RATIO = 0.45
FILLER_RUNUP_MAX = 2.2

SLIPPAGE_BPS = 3_000


class Launch:
    __slots__ = ("creator", "born_slot", "launch_price", "buyers",
                 "buy_sol", "sell_sol", "creator_buy", "creator_sold",
                 "decided")

    def __init__(self, creator, born_slot, launch_price):
        self.creator = creator
        self.born_slot = born_slot
        self.launch_price = launch_price
        self.buyers = set()
        self.buy_sol = 0
        self.sell_sol = 0
        self.creator_buy = 0
        self.creator_sold = False
        self.decided = False


launches = {}
held_since = {}      # mint -> slot we first saw the position
peak_ratio = {}      # mint -> best price/cost multiple seen
bought = set()       # mints ever bought (distinct-coin count)
first_slot = None


def _price(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def _score(launch, curve, runup, sell_ratio):
    score = 0.0
    score += min(len(launch.buyers), 10) * 0.7
    creator_sol = launch.creator_buy / SOL
    if 0.8 <= creator_sol <= 2.5:
        score += 2.0
    elif CREATOR_MIN <= launch.creator_buy <= CREATOR_MAX:
        score += 1.0
    reserve_sol = curve.real_quote_reserves / SOL
    if 6 <= reserve_sol <= 30:
        score += 1.5
    elif RESERVE_MIN <= curve.real_quote_reserves <= RESERVE_MAX:
        score += 0.5
    if sell_ratio <= 0.05:
        score += 1.5
    elif sell_ratio <= MAX_SELL_RATIO:
        score += 0.5
    if 1.10 <= runup <= 1.45:
        score += 1.5
    elif RUNUP_MIN <= runup <= RUNUP_MAX:
        score += 0.5
    return score


def on_batch(state, batch):
    global first_slot
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    orders = []
    order_cap = caps["max_orders_per_batch"]

    # --- fold this batch's events into launch flow stats ---
    for e in batch["events"]:
        mint = e["mint"]
        kind = e["event"]
        if kind == "CreateEvent":
            curve = state.curves.get(mint)
            launches[mint] = Launch(e.get("creator"), slot,
                                    _price(curve) if curve else 0.0)
        elif kind == "TradeEvent":
            launch = launches.get(mint)
            if launch is None:
                continue
            amount = int(e.get("quote_amount") or e.get("sol_amount") or 0)
            user = e.get("user")
            if e.get("is_buy"):
                launch.buy_sol += amount
                if user == launch.creator:
                    launch.creator_buy += amount
                elif user:
                    launch.buyers.add(user)
            else:
                launch.sell_sol += amount
                if user == launch.creator:
                    launch.creator_sold = True

    # --- exits first: free up position slots and cash ---
    selling = {p.order["mint"] for p in state.pending.values()
               if p.order["side"] == "sell"}
    for mint in sorted(state.positions):
        if mint in selling or len(orders) >= order_cap:
            continue
        holding = state.positions[mint]
        curve = state.curves.get(mint)
        if curve is None or curve.complete or holding.token_amount <= 0:
            continue
        if mint not in held_since:
            held_since[mint] = slot
            peak_ratio[mint] = 1.0
        cost_per_token = holding.cost_lamports / holding.token_amount
        ratio = _price(curve) / cost_per_token if cost_per_token > 0 else 1.0
        peak_ratio[mint] = max(peak_ratio.get(mint, 1.0), ratio)
        launch = launches.get(mint)
        creator_dump = bool(launch and launch.creator_sold)
        aged = slot - held_since[mint] >= TIME_STOP_SLOTS
        trailing = (peak_ratio[mint] >= TRAIL_ARM
                    and ratio <= peak_ratio[mint] * TRAIL_GIVEBACK)
        if (creator_dump or aged or trailing or ratio >= TAKE_PROFIT
                or ratio <= STOP_LOSS):
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SLIPPAGE_BPS})
            free -= tx
    for mint in list(held_since):
        if mint not in state.positions:
            held_since.pop(mint, None)
            peak_ratio.pop(mint, None)

    # --- entries ---
    slots_free = caps["max_open_positions"] - state.committed_position_count()
    # Positions we are exiting this batch still count as committed until the
    # fill lands, so slots_free stays conservative.
    elapsed = max(0, slot - first_slot)
    pace_needed = TARGET_COINS * min(1.0, elapsed / WINDOW_SLOTS)
    behind_pace = len(bought) < pace_needed

    candidates = []
    for mint, launch in launches.items():
        if launch.decided or mint in bought or mint in state.positions:
            continue
        age = slot - launch.born_slot
        if age > ENTRY_WINDOW_SLOTS:
            launch.decided = True
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete or launch.launch_price <= 0:
            continue
        if launch.creator_sold:
            launch.decided = True
            continue
        runup = _price(curve) / launch.launch_price
        sell_ratio = launch.sell_sol / launch.buy_sol if launch.buy_sol else 1.0
        quality = (
            len(launch.buyers) >= MIN_BUYERS
            and CREATOR_MIN <= launch.creator_buy <= CREATOR_MAX
            and RESERVE_MIN <= curve.real_quote_reserves <= RESERVE_MAX
            and sell_ratio <= MAX_SELL_RATIO
            and RUNUP_MIN <= runup <= RUNUP_MAX
        )
        if quality:
            score = _score(launch, curve, runup, sell_ratio)
            if score >= MIN_SCORE:
                candidates.append((score, mint, False))
                continue
        if behind_pace:
            filler_ok = (
                len(launch.buyers) >= FILLER_MIN_BUYERS
                and curve.real_quote_reserves >= FILLER_RESERVE_MIN
                and sell_ratio <= FILLER_MAX_SELL_RATIO
                and runup <= FILLER_RUNUP_MAX
            )
            if filler_ok:
                candidates.append((0.0, mint, True))

    # Best score first; mint as deterministic tie-break.  Quality before filler.
    candidates.sort(key=lambda c: (-c[0], c[1]))
    for score, mint, is_filler in candidates:
        if slots_free <= 0 or len(orders) >= order_cap:
            break
        cap = state.max_buy_lamports(mint)
        if is_filler:
            stake = min(cap, FILLER_STAKE)
        else:
            stake = min(cap, BASE_STAKE + int(score * STAKE_PER_POINT))
        if stake < MIN_BUY or free < stake + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": stake,
                       "max_slippage_bps": SLIPPAGE_BPS})
        launches[mint].decided = True
        bought.add(mint)
        free -= stake + tx
        slots_free -= 1

    # Prune stale launches so memory stays flat over a long window.
    if len(launches) > 4000:
        stale = [m for m, l in launches.items()
                 if slot - l.born_slot > 200 and m not in state.positions]
        for m in stale:
            launches.pop(m, None)

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
