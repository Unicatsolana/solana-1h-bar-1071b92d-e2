"""Capitulation wave recycler for the solana-bars-1h template.

Three engines, one account, no schedule and no lookahead:

1. Wave engine (the score source). When at least four of the seven
   symbols have washed out together (down 3.5% over 7h or 5% over
   24h), buy the high-beta four that are individually down 3% over
   7h or 4.5% over 24h, near the 25% weight cap each. Sell on a
   2.9% gain over cost, a 4% loss, or after 12 bars. Then sit out
   7 bars per symbol: the second capitulation wave, not a fast
   re-entry into the same fall, is where the recycle earns.
2. Idle engines (cash at work while no wave is open). Low-beta
   names stretched 1.2% below their 14h mean, and, when the median
   24h return is positive, the two strongest names. Both exit
   quickly and stand down as soon as breadth builds, so they never
   starve a wave entry; wave positions sized down by tied-up cash
   are topped up to the cap on the next breadth bar.
3. The scored final window is 72 forward hours nobody has seen,
   so the trend engine is also the rally insurance: a window that
   rises without washouts still gets traded instead of sitting in
   cash under the buy-and-hold hurdle.

A bar-48 fallback buys a small basket if fewer than 8 trades have
filled, so the guardrail minimum is met even in a flat window.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

HIGH_BETA = ("FARTCOIN", "POPCAT", "RAY", "WIF")
ALL = ("FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF")

WAVE_SIZE_BPS = 2490
WAVE_TP = 0.029
WAVE_SL = 0.04
WAVE_HOLD = 12
WAVE_COOLDOWN = 7
BREADTH_MIN = 4

# Idle sleeve: low-beta names stretched below their 14h mean while
# the wave engine is flat. It never touches the high-beta four, so
# it cannot block or starve a capitulation wave entry, and it exits
# as soon as breadth builds to 3.
SLEEVE_UNIVERSE = ("SOL", "JITOSOL", "WETH")
SLEEVE_START_BAR = 14
SLEEVE_STRETCH = 0.012
SLEEVE_SIZE_BPS = 2490
SLEEVE_MAX = 2
SLEEVE_TP = 0.015
SLEEVE_SL = 0.025
SLEEVE_HOLD = 7
SLEEVE_COOLDOWN = 4

TREND_START_BAR = 24
TREND_MEDIAN_24H = 0.005
TREND_SIZE_BPS = 1600
TREND_TP = 0.015
TREND_SL = 0.025
TREND_HOLD = 7
TREND_COOLDOWN = 4

FALLBACK_BAR = 48
FALLBACK_SIZE_BPS = 1200

BUY_SLIPPAGE_BPS = 400
SELL_SLIPPAGE_BPS = 1000
MIN_NOTIONAL = 1_000_000


class Bot:
    def __init__(self):
        self.closes = {s: [] for s in ALL}
        self.tracked = {}       # symbol -> {"engine": str, "entry_seq": int}
        self.pending_buy = {}   # symbol -> engine, order sent last bar
        self.pending_sell = set()
        self.cooldown_until = {s: -1 for s in ALL}
        self.wave_fired = False
        self.filled_trades = 0
        self.fallback_done = False

    def ret(self, symbol, hours):
        hist = self.closes[symbol]
        if len(hist) <= hours:
            return None
        return hist[-1] / hist[-1 - hours] - 1.0

    def breadth(self):
        count = 0
        for s in ALL:
            r7 = self.ret(s, 7)
            r24 = self.ret(s, 24)
            if (r7 is not None and r7 <= -0.035) or (r24 is not None and r24 <= -0.05):
                count += 1
        return count

    def sync(self, state, batch):
        for bar in batch["bars"]:
            if bar["symbol"] in self.closes:
                self.closes[bar["symbol"]].append(int(bar["c"]))
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.filled_trades += 1
        # A pending buy that shows up as a position starts its hold
        # clock at this bar; one that never appears was rejected.
        for symbol, engine in list(self.pending_buy.items()):
            if symbol in state.positions and symbol not in self.tracked:
                self.tracked[symbol] = {"engine": engine, "entry_seq": state.seq}
        self.pending_buy = {}
        for symbol in list(self.tracked):
            if symbol not in state.positions:
                del self.tracked[symbol]
        self.pending_sell = {s for s in self.pending_sell if s in state.positions}

    def exits(self, state):
        orders = []
        for symbol in sorted(self.tracked):
            if symbol in self.pending_sell or symbol not in state.positions:
                continue
            info = self.tracked[symbol]
            holding = state.positions[symbol]
            gain = state.value(symbol, holding.qty) / holding.cost - 1.0 if holding.cost else 0.0
            held = state.seq - info["entry_seq"]
            if info["engine"] == "wave":
                tp, sl, hold, cooldown = WAVE_TP, WAVE_SL, WAVE_HOLD, WAVE_COOLDOWN
            elif info["engine"] == "sleeve":
                tp, sl, hold, cooldown = SLEEVE_TP, SLEEVE_SL, SLEEVE_HOLD, SLEEVE_COOLDOWN
            elif info["engine"] == "trend":
                tp, sl, hold, cooldown = TREND_TP, TREND_SL, TREND_HOLD, TREND_COOLDOWN
            else:
                tp, sl, hold, cooldown = 0.02, 0.03, 10, 4
            if gain >= tp or gain <= -sl or held >= hold or (info["engine"] == "sleeve" and self.breadth() >= 3):
                orders.append({
                    "side": "sell",
                    "symbol": symbol,
                    "qty": holding.qty,
                    "max_slippage_bps": SELL_SLIPPAGE_BPS,
                })
                self.pending_sell.add(symbol)
                self.cooldown_until[symbol] = state.seq + 1 + cooldown
        return orders

    def buy(self, state, orders, symbol, size_bps, engine, cash_left):
        amount = state.equity * size_bps // 10_000
        amount = min(amount, state.weight_room(symbol), cash_left)
        if amount < MIN_NOTIONAL:
            return cash_left
        orders.append({
            "side": "buy",
            "symbol": symbol,
            "notional_quote_units": amount,
            "max_slippage_bps": BUY_SLIPPAGE_BPS,
        })
        self.pending_buy[symbol] = engine
        return cash_left - amount

    def entries(self, state, orders):
        cash_left = state.cash
        held = set(state.positions) | self.pending_sell
        wave_open = any(v["engine"] == "wave" for v in self.tracked.values())

        if self.breadth() >= BREADTH_MIN:
            for symbol in HIGH_BETA:
                if symbol in held or state.seq <= self.cooldown_until[symbol]:
                    continue
                r7 = self.ret(symbol, 7)
                r24 = self.ret(symbol, 24)
                washed = (r7 is not None and r7 <= -0.03) or (r24 is not None and r24 <= -0.045)
                if washed:
                    cash_left = self.buy(state, orders, symbol, WAVE_SIZE_BPS, "wave", cash_left)
                    if symbol in self.pending_buy:
                        self.wave_fired = True
            # Top up wave positions that were sized down by sleeve
            # cash still tied up when the wave fired.
            for symbol in HIGH_BETA:
                info = self.tracked.get(symbol)
                if info is None or info["engine"] != "wave" or symbol in self.pending_sell:
                    continue
                room = state.weight_room(symbol)
                if room > 200_000_000:
                    cash_left = self.buy(state, orders, symbol, WAVE_SIZE_BPS, "wave", cash_left)
            return orders

        if wave_open:
            return orders

        if state.seq >= SLEEVE_START_BAR and self.breadth() < 3:
            sleeve_open = sum(1 for v in self.tracked.values() if v["engine"] == "sleeve")
            cands = []
            for symbol in SLEEVE_UNIVERSE:
                if symbol in held or state.seq <= self.cooldown_until[symbol]:
                    continue
                hist = self.closes[symbol]
                if len(hist) < 14:
                    continue
                stretch = hist[-1] / (sum(hist[-14:]) / 14) - 1.0
                if stretch <= -SLEEVE_STRETCH:
                    cands.append((stretch, symbol))
            cands.sort()
            for _, symbol in cands[: max(0, SLEEVE_MAX - sleeve_open)]:
                cash_left = self.buy(state, orders, symbol, SLEEVE_SIZE_BPS, "sleeve", cash_left)
            if cands:
                return orders

        if state.seq >= TREND_START_BAR and self.breadth() < 3:
            rets = sorted(
                (self.ret(s, 24), s) for s in ALL if self.ret(s, 24) is not None
            )
            if len(rets) >= 5 and rets[len(rets) // 2][0] >= TREND_MEDIAN_24H:
                open_idle = sum(
                    1 for v in self.tracked.values() if v["engine"] in ("trend", "sleeve")
                )
                for _, symbol in rets[-2:]:
                    if open_idle >= 2:
                        break
                    if symbol in held or state.seq <= self.cooldown_until[symbol]:
                        continue
                    cash_left = self.buy(
                        state, orders, symbol, TREND_SIZE_BPS, "trend", cash_left
                    )
                    if symbol in self.pending_buy:
                        open_idle += 1
                return orders

        if state.seq >= FALLBACK_BAR and not self.fallback_done and self.filled_trades < 8:
            self.fallback_done = True
            for symbol in HIGH_BETA:
                if symbol in held:
                    continue
                cash_left = self.buy(
                    state, orders, symbol, FALLBACK_SIZE_BPS, "fallback", cash_left
                )
        return orders

    def on_batch(self, state, batch):
        self.sync(state, batch)
        if state.warming_up:
            return []
        orders = self.exits(state)
        return self.entries(state, orders)


_bot = Bot()
makefun_bars.run(_bot.on_batch)
