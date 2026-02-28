"""
Example execution script.
"""

from backtester import BracketBacktester
from sma_crossover import SMACrossoverTrigger
from sma_rsi_trigger import SMARSITrigger

if __name__ == "__main__":
    trigger = SMACrossoverTrigger(fast_window=5, slow_window=50)
    # trigger = SMARSITrigger(fast_window=5, slow_window=50, rsi_period=14)

    BracketBacktester("AAPL").run(trigger)
