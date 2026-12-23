import time
from collections import OrderedDict, deque
from collections.abc import Callable

Clock = Callable[[], float]


class SlidingWindow:
    """At most `limit` hits per `window` seconds for each key."""

    def __init__(self, limit: int, window: float, clock: Clock = time.monotonic) -> None:
        self._limit = limit
        self._window = window
        self._clock = clock
        self._hits: dict[int, deque[float]] = {}

    def acquire(self, key: int) -> float:
        """Register a hit. Return 0 if admitted, otherwise seconds until the next slot."""
        now = self._clock()
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            return self._window - (now - hits[0])
        hits.append(now)
        return 0.0


class Cooldown:
    """Minimum interval between events per key. Tracks at most `capacity` most recent keys."""

    def __init__(self, interval: float, capacity: int = 4096, clock: Clock = time.monotonic) -> None:
        self._interval = interval
        self._capacity = capacity
        self._clock = clock
        self._last: OrderedDict[str | int, float] = OrderedDict()

    def remaining(self, key: str | int) -> float:
        last = self._last.get(key)
        return 0.0 if last is None else max(0.0, self._interval - (self._clock() - last))

    def start(self, key: str | int) -> None:
        self._last[key] = self._clock()
        self._last.move_to_end(key)
        if len(self._last) > self._capacity:
            self._last.popitem(last=False)
