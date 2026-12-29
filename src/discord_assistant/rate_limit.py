import asyncio
from collections import OrderedDict, deque
from time import monotonic

from .errors import ServiceError


class RateLimiter:
    """Bounded, per-user sliding window for the single API worker."""

    def __init__(self, limit, max_keys=10000):
        self.limit, self.max_keys = limit, max_keys
        self.buckets = OrderedDict()
        self.lock = asyncio.Lock()

    async def check(self, key):
        now = monotonic()
        async with self.lock:
            bucket = self.buckets.get(key)
            if bucket is None:
                if len(self.buckets) >= self.max_keys:
                    oldest = next(iter(self.buckets.values()))
                    if oldest and now - oldest[-1] < 60:
                        raise ServiceError(429, "overloaded", "Service is busy. Try again shortly.")
                    self.buckets.popitem(last=False)
                bucket = self.buckets[key] = deque()
            self.buckets.move_to_end(key)
            while bucket and now - bucket[0] >= 60:
                bucket.popleft()
            if len(bucket) >= self.limit:
                raise ServiceError(429, "rate_limited", "Too many requests. Try again in a minute.")
            bucket.append(now)
