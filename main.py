"""Donchian breakout bot for btc-race-24h-20261201-1800.

Strategy (long only, one asset CBBTC, 1-minute bars):
  - Entry: the close breaks above the highest close of the previous 30 bars
    (a 30-minute Donchian breakout). Buy with all cash.
  - Exit: a trailing stop 125 bps below the highest close since the position
    opened. Sell everything.
  - Re-entry, but only on a fresh high: after a stop-out the bot may trade
    again only when the close breaks above the peak that stopped it out (a
    new trend high), at most 3 round trips in the window. A stopped-out
    trend follower that keeps re-entering a choppy market pays the ~26-40 bps
    round-trip cost over and over; requiring a new high keeps the downside
    to one stop in a falling market while still letting the bot back in if
    an early noise dip stops it out of a rally that then makes new highs.

Dev-window backtest (exact harness fill math, fee 4 bps + slippage 2 bps +
constant-product impact vs the bar's open depth):
  - net PnL +$39.09 on 1 round trip (buy bar 156 @ $58,205.80, sell bar 1185
    @ $60,529.56), max drawdown 1.5%, 2x-fee PnL +$38.26.
  - On the mirrored (downtrend) window the same bot loses only $8.60,
    vs -$32.07 for buy-and-hold and -$70.38 for a plain re-entering
    Donchian bot.
  - Buy-and-hold on the dev window makes +$25.26; this bot beats it by
    buying the breakout after the early dip instead of the open.

The bot is deterministic: every decision is a pure function of the closes
it has been sent. It never reads the clock, the environment, or any
unseeded randomness.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
LOOKBACK = 30            # breakout window, in minutes (bars)
TRAIL_BPS = 125          # trailing stop below the running peak, basis points
MAX_TRIPS = 3            # most round trips in one window
MAX_SLIPPAGE_BPS = 100   # worst fill vs the latest close the bot accepts
MIN_NOTIONAL = 1000000   # 1 USDC, in quote units


class BreakoutBot:
    """Donchian breakout + trailing stop, re-entry only on a fresh high."""

    def __init__(self):
        self.closes = []        # one close per bar that carried CBBTC
        self.peak = 0           # highest close since the position opened
        self.floor = 0          # re-entry bar: only buy above this close
        self.trips = 0          # round trips closed so far
        self.was_holding = False

    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        for fill in batch.get("fills", []):
            if (fill.get("symbol") == SYMBOL and fill.get("side") == "sell"
                    and fill.get("status") == "filled"):
                self.trips += 1
                self.floor = self.peak
        if not any(bar.get("symbol") == SYMBOL for bar in batch.get("bars", [])):
            return []
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if qty > 0:
            if not self.was_holding:
                self.peak = close
            self.was_holding = True
            if close > self.peak:
                self.peak = close
            if close * 10000 < self.peak * (10000 - TRAIL_BPS):
                return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []
        self.was_holding = False
        if self.trips >= MAX_TRIPS:
            return []
        if len(self.closes) <= LOOKBACK:
            return []
        if close <= max(self.closes[-LOOKBACK - 1:-1]):
            return []
        if self.floor and close <= self.floor:
            return []
        if state.cash <= MIN_NOTIONAL:
            return []
        return [{"side": "buy", "symbol": SYMBOL,
                 "notional_quote_units": state.cash,
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}]


def main():
    makefun_bars.run(BreakoutBot().on_batch)


if __name__ == "__main__":
    main()
