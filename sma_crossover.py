"""
SMA Crossover Strategy

Entry rule:
- Fast SMA crosses above slow SMA → LONG
- Fast SMA crosses below slow SMA → SHORT

All signals are generated at bar close.
"""

from dataclasses import dataclass
import numpy as np
import pandas as pd
from typing import Tuple
from backtester import EntryTrigger


@dataclass
class SMACrossoverTrigger(EntryTrigger):
    fast_window: int = 5
    slow_window: int = 50

    def __post_init__(self):
        if self.fast_window <= 0 or self.slow_window <= 0:
            raise ValueError("SMA windows must be positive")
        if self.fast_window >= self.slow_window:
            raise ValueError("fast_window must be < slow_window")

    def prepare(self, data: pd.DataFrame) -> None:
        """
        Precompute rolling averages once (O(N)).
        """
        closes = data["close"]
        self.fast = closes.rolling(self.fast_window).mean().to_numpy()
        self.slow = closes.rolling(self.slow_window).mean().to_numpy()

    def should_enter(self, index: int) -> Tuple[bool, str, str]:
        """
        Detect crossover event.
        """

        if index <= self.slow_window:
            return False, "", ""

        prev_fast = self.fast[index - 1]
        curr_fast = self.fast[index]
        prev_slow = self.slow[index - 1]
        curr_slow = self.slow[index]

        if np.isnan(prev_fast) or np.isnan(curr_fast) or np.isnan(prev_slow) or np.isnan(curr_slow):
            return False, "", ""

        crossed_up = prev_fast <= prev_slow and curr_fast > curr_slow
        crossed_down = prev_fast >= prev_slow and curr_fast < curr_slow

        if crossed_up:
            return True, "LONG", f"Bullish crossover at index {index}"

        if crossed_down:
            return True, "SHORT", f"Bearish crossover at index {index}"

        return False, "", ""
