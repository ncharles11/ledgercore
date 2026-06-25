from __future__ import annotations

import datetime

from ledgercore.application.ports.clock import Clock


class SystemClock(Clock):
    """Wall-clock adapter using system UTC time."""

    def now(self) -> datetime.datetime:
        return datetime.datetime.now(datetime.timezone.utc)

    def today(self) -> datetime.date:
        return self.now().date()
