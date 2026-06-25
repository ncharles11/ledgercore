from __future__ import annotations

import datetime
from abc import ABC, abstractmethod


class Clock(ABC):
    """Injectable time source — makes time-dependent logic and cron jobs testable.

    The system clock implementation lives in ``infrastructure/clock.py``;
    tests inject a ``FakeClock`` with a fixed datetime.
    """

    @abstractmethod
    def now(self) -> datetime.datetime:
        """Current UTC datetime."""

    @abstractmethod
    def today(self) -> datetime.date:
        """Current UTC date (convenience shorthand for ``now().date()``)."""
