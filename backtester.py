from __future__ import annotations

"""
BracketBacktester
-----------------

Professional bar-by-bar backtesting engine designed for:

• Research-grade strategy evaluation
• Modular trigger injection
• Deterministic bracket-order simulation
• Clean separation of signal logic and execution logic

Execution model:
----------------
1. Strategy generates entry signal at bar close.
2. Entry occurs at close of signal bar.
3. Stop-loss and take-profit are set immediately.
4. Exit evaluation begins from the NEXT bar.
5. If SL and TP are both touched within same bar → SL assumed first (worst-case deterministic rule).

This avoids lookahead bias while remaining computationally efficient.
"""

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol, Tuple
from datetime import datetime

import numpy as np
import pandas as pd
import yfinance as yf


# =====================================================================
# Strategy Interface (Protocol)
# =====================================================================

class EntryTrigger(Protocol):
    """
    Strategy interface.

    Each strategy must:
    - Precompute indicators in prepare()
    - Return (enter: bool, side: str, reason: str) per index
    """

    def prepare(self, data: pd.DataFrame) -> None:
        ...

    def should_enter(self, index: int) -> Tuple[bool, str, str]:
        ...


# =====================================================================
# Position Object
# =====================================================================

@dataclass
class Position:
    """
    Represents an open trade.

    Attributes
    ----------
    entry_index : int
        Index of entry bar.
    entry_time : np.datetime64
        Timestamp of entry.
    entry_price : float
        Entry execution price.
    qty : int
        Position size (currently fixed to 1).
    is_long : bool
        Direction flag.
    set_sl : float
        Stop-loss price.
    set_tp : float
        Take-profit price.
    reason : str
        Strategy explanation for entry.
    """
    entry_index: int
    entry_time: np.datetime64
    entry_price: float
    qty: int
    is_long: bool
    set_sl: float
    set_tp: float
    reason: str


# =====================================================================
# Backtester Engine
# =====================================================================

class BracketBacktester:
    """
    Modular bracket-order backtester.

    Features
    --------
    • Vectorised data loading
    • No iterrows()
    • O(N) complexity
    • Deterministic exit rule
    • Auto-logged results
    • Strategy name embedded in output filename
    """

    def __init__(
            self,
            ticker: str,
            interval: str = "1h",
            stop_loss_pct: float = 0.01,
            take_profit_pct: float = 0.03,
    ):
        """
        Parameters
        ----------
        ticker : str
            Asset symbol (e.g. 'AAPL').
        interval : str
            yfinance interval (e.g. '1h', '1d').
        stop_loss_pct : float
            Fractional stop-loss (0.01 = 1%).
        take_profit_pct : float
            Fractional take-profit (0.03 = 3%).
        """
        self.ticker = ticker.upper()
        self.interval = interval
        self.stop_loss_pct = float(stop_loss_pct)
        self.take_profit_pct = float(take_profit_pct)

        self._timestamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        self._base_dir = Path(__file__).resolve().parents[0] / "logs"
        self._base_dir.mkdir(exist_ok=True)

        self.log_path = None
        self.dataset_path = None

    # =================================================================
    # PUBLIC EXECUTION METHOD
    # =================================================================

    def run(self, trigger: EntryTrigger) -> None:
        """
        Execute backtest with injected strategy.
        """

        strategy_name = trigger.__class__.__name__
        prefix = f"{self._timestamp} - {self.ticker} - {self.interval} - {strategy_name}"

        self.log_path = self._base_dir / f"{prefix} - results.csv"
        self.dataset_path = self._base_dir / f"{prefix} - data.csv"

        df = self._load_data()
        if df.empty:
            return

        trigger.prepare(df)

        # Save raw dataset snapshot for reproducibility
        df.to_csv(self.dataset_path)

        highs = df["high"].to_numpy()
        lows = df["low"].to_numpy()
        closes = df["close"].to_numpy()
        times = df.index.to_numpy(dtype="datetime64[ns]")

        position: Optional[Position] = None

        for i in range(1, len(df)):

            # ---------------------------------------------------------
            # ENTRY LOGIC
            # ---------------------------------------------------------
            if not position:
                enter, side, reason = trigger.should_enter(i)

                if enter:
                    entry_price = closes[i]

                    # Direction multiplier simplifies long/short logic
                    direction = 1 if side == "LONG" else -1

                    sl = entry_price * (1 - direction * self.stop_loss_pct)
                    tp = entry_price * (1 + direction * self.take_profit_pct)

                    position = Position(entry_index=i, entry_time=times[i], entry_price=entry_price, qty=1, is_long=(side == "LONG"), set_sl=sl, set_tp=tp, reason=reason, )
                continue

            # ---------------------------------------------------------
            # EXIT LOGIC
            # ---------------------------------------------------------
            position = self._check_exit(i, highs, lows, times, position)

    # =================================================================
    # EXIT EVALUATION
    # =================================================================

    def _check_exit(
            self,
            i: int,
            highs: np.ndarray,
            lows: np.ndarray,
            times: np.ndarray,
            position: Optional[Position],
    ) -> Optional[Position]:
        """
        Evaluate SL/TP hit.

        Assumptions:
        - Exit checking starts AFTER entry bar.
        - If both SL and TP touched within same candle → SL assumed first.
        """

        if not position or i <= position.entry_index:
            return position

        high, low = highs[i], lows[i]
        is_long = position.is_long

        hit_sl = (low <= position.set_sl) if is_long else (high >= position.set_sl)
        hit_tp = (high >= position.set_tp) if is_long else (low <= position.set_tp)

        if not (hit_sl or hit_tp):
            return position

        # Deterministic worst-case rule
        exit_price = position.set_sl if hit_sl else position.set_tp

        outcome = ("SL_TP_SAME_BAR_SL_FIRST" if hit_sl and hit_tp else ("SL" if hit_sl else "TP"))

        pnl = (exit_price - position.entry_price if is_long else position.entry_price - exit_price) * position.qty

        self._log_trade(position, times[i], exit_price, pnl, outcome)

        return None

    # =================================================================
    # DATA LOADING
    # =================================================================

    def _load_data(self) -> pd.DataFrame:
        """
        Download and clean OHLCV data.
        """

        df = yf.download(self.ticker, period="max", interval=self.interval, auto_adjust=True, progress=False, )

        if df.empty:
            return df

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df = df.rename(
            columns={
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Volume": "volume",
            }
        )

        df = df[[c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]]

        df.index = pd.to_datetime(df.index)

        return df.sort_index()

    # =================================================================
    # LOGGING
    # =================================================================

    def _log_trade(self, position: Position, exit_time: np.datetime64, exit_price: float, pnl: float, outcome: str, ) -> None:
        """
        Append completed trade to CSV log.
        """

        row = {
            "ticker": self.ticker,
            "interval": self.interval,
            "side": "LONG" if position.is_long else "SHORT",
            "entry_time": str(position.entry_time),
            "exit_time": str(exit_time),
            "entry_price": position.entry_price,
            "exit_price": exit_price,
            "qty": position.qty,
            "set_sl": position.set_sl,
            "set_tp": position.set_tp,
            "pnl": pnl,
            "outcome": outcome,
            "reason": position.reason,
        }

        needs_header = not self.log_path.exists()

        with self.log_path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=row.keys())
            if needs_header:
                writer.writeheader()
            writer.writerow(row)
