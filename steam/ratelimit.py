"""A simple async sliding-window rate limiter.

Steam's Web API tolerates bursts but throttles sustained traffic, so we cap
ourselves at ``max_calls`` per rolling ``period`` seconds. ``acquire()`` blocks
(cooperatively) until a slot is free, so callers never have to think about it —
they just ``await`` before each request.

The window is a deque of monotonic timestamps; a single lock serializes
acquisition so concurrent library fetches share one global budget rather than
each racing ahead.
"""
from __future__ import annotations

import asyncio
import collections
import time


class AsyncRateLimiter:
    def __init__(self, max_calls: int, period: float):
        if max_calls < 1:
            raise ValueError("max_calls must be >= 1")
        self.max_calls = max_calls
        self.period = period
        self._calls: collections.deque[float] = collections.deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                # Drop timestamps that have aged out of the window.
                while self._calls and now - self._calls[0] >= self.period:
                    self._calls.popleft()

                if len(self._calls) < self.max_calls:
                    self._calls.append(now)
                    return

                # Window is full; wait until the oldest call ages out.
                sleep_for = self.period - (now - self._calls[0])
                await asyncio.sleep(sleep_for)
