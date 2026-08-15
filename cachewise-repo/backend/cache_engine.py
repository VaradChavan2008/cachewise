"""
CacheWise Core Engine
----------------------
Implements the traffic-aware access scoring and dynamic TTL logic
described in the CacheWise hackathon proposal.

Core idea: instead of caching everything with one fixed TTL, every key's
TTL is computed from a blend of:
  - Frequency  : how often the key has been requested recently
  - Recency    : how recently the key was last requested
  - Burst state: a sudden short-term spike in requests (e.g. a flash
                 sale) temporarily extends the TTL so we don't evict
                 something that's about to get hot.

This file has no external dependencies (no real Redis) so it's easy to
read, test, and demo. Swap `CacheWiseMiddleware.store` for a real Redis
client in production — the scoring/TTL logic stays the same.
"""

import time
import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional


# ---- Tunable parameters -------------------------------------------------

MIN_TTL = 5            # seconds — "evict almost instantly" (cold keys)
MID_TTL = 60            # seconds — moderately popular keys
MAX_TTL = 600           # seconds — hot keys stay cached long

FREQUENCY_WINDOW = 120         # seconds — how far back we count "recent" hits
RECENCY_HALF_LIFE = 30         # seconds — recency score halves every N seconds

BURST_WINDOW = 10              # seconds — short window used to detect bursts
BURST_MULTIPLIER = 3           # recent-rate vs baseline-rate to trigger burst mode
BURST_TTL_BONUS = 120          # extra seconds granted while a key is bursting

DB_QUERY_COST_USD = 0.0006             # assumed cost of one primary-DB read
MEMORY_COST_PER_KEY_PER_SEC = 0.0000015  # assumed ElastiCache cost per cached key/sec


@dataclass
class KeyStats:
    """Rolling access history for a single cache key."""

    access_times: List[float] = field(default_factory=list)

    def record_access(self, now: float) -> None:
        self.access_times.append(now)
        cutoff = now - FREQUENCY_WINDOW
        self.access_times = [t for t in self.access_times if t >= cutoff]

    def frequency(self, now: float) -> int:
        cutoff = now - FREQUENCY_WINDOW
        return sum(1 for t in self.access_times if t >= cutoff)

    def recency_score(self, now: float) -> float:
        if not self.access_times:
            return 0.0
        age = max(0.0, now - self.access_times[-1])
        return math.exp(-age / RECENCY_HALF_LIFE)

    def is_bursting(self, now: float) -> bool:
        """Detect a sudden spike in access rate (e.g. a flash sale)."""
        recent = sum(1 for t in self.access_times if t >= now - BURST_WINDOW)
        if recent < 3:
            return False
        baseline_count = max(1, self.frequency(now) - recent)
        baseline_rate = baseline_count / max(1, FREQUENCY_WINDOW - BURST_WINDOW)
        recent_rate = recent / BURST_WINDOW
        return recent_rate > baseline_rate * BURST_MULTIPLIER


class AccessScorer:
    """Turns raw access history into a 0-1 popularity score per key."""

    def score(self, stats: KeyStats, now: float) -> float:
        freq = stats.frequency(now)
        freq_score = min(1.0, freq / 20.0)  # soft cap so viral keys don't blow the scale
        rec_score = stats.recency_score(now)
        # frequency matters slightly more than pure recency
        return 0.6 * freq_score + 0.4 * rec_score


class TTLPredictor:
    """Maps an access-pattern score (+ burst state) to a TTL in seconds."""

    def __init__(self, scorer: Optional[AccessScorer] = None):
        self.scorer = scorer or AccessScorer()

    def predict(self, stats: KeyStats, now: float) -> int:
        score = self.scorer.score(stats, now)

        if score >= 0.66:
            ttl = MAX_TTL
        elif score >= 0.3:
            ttl = MID_TTL
        else:
            ttl = MIN_TTL

        if stats.is_bursting(now):
            ttl += BURST_TTL_BONUS

        return ttl


class CacheEntry:
    def __init__(self, key: str, value: str, ttl: int, now: float, score: float):
        self.key = key
        self.value = value
        self.ttl = ttl
        self.cached_at = now
        self.expires_at = now + ttl
        self.score = score

    def is_expired(self, now: float) -> bool:
        return now >= self.expires_at


class CacheWiseMiddleware:
    """
    The core middleware: sits between the "application" and the "cache
    store" (simulated here in-memory — swap in a real Redis client for
    production use without changing the scoring/TTL logic).
    """

    def __init__(self):
        self.stats: Dict[str, KeyStats] = {}
        self.store: Dict[str, CacheEntry] = {}
        self.ttl_predictor = TTLPredictor()
        self.scorer = self.ttl_predictor.scorer

        self.total_requests = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.raw_log: List[dict] = []  # recent raw requests, for the "Raw Traffic View"

    def request(self, key: str, fetch_from_db: Callable[[str], str]) -> dict:
        """
        Simulate handling one incoming request for `key`.
        `fetch_from_db` is only called on a cache miss.
        """
        now = time.time()
        self.total_requests += 1

        stats = self.stats.setdefault(key, KeyStats())
        stats.record_access(now)

        entry = self.store.get(key)
        hit = entry is not None and not entry.is_expired(now)

        if hit:
            self.hits += 1
        else:
            if entry is not None:
                self.evictions += 1  # existed but expired
                del self.store[key]
            self.misses += 1
            value = fetch_from_db(key)

            score = self.scorer.score(stats, now)
            ttl = self.ttl_predictor.predict(stats, now)
            self.store[key] = CacheEntry(key, value, ttl, now, score)

        log_entry = {"key": key, "hit": hit, "timestamp": now}
        self.raw_log.append(log_entry)
        self.raw_log = self.raw_log[-200:]  # bound memory usage

        return log_entry

    def sweep_expired(self) -> int:
        """Actively evict expired keys (a real Redis does this itself)."""
        now = time.time()
        expired = [k for k, e in self.store.items() if e.is_expired(now)]
        for k in expired:
            del self.store[k]
        self.evictions += len(expired)
        return len(expired)

    # ---- metrics used by the dashboard ----------------------------------

    def hit_rate(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return self.hits / self.total_requests

    def cost_savings_usd(self) -> float:
        """
        Every cache hit avoided one primary-DB read. We net that against
        the (small) memory cost of holding keys in the cache.
        """
        db_savings = self.hits * DB_QUERY_COST_USD
        now = time.time()
        memory_cost = sum(
            MEMORY_COST_PER_KEY_PER_SEC * max(0.0, now - e.cached_at)
            for e in self.store.values()
        )
        return max(0.0, db_savings - memory_cost)

    def optimized_cache_view(self) -> List[dict]:
        now = time.time()
        rows = [
            {
                "key": e.key,
                "ttl_seconds": e.ttl,
                "seconds_remaining": max(0, int(e.expires_at - now)),
                "score": round(e.score, 3),
            }
            for e in self.store.values()
        ]
        return sorted(rows, key=lambda r: r["score"], reverse=True)

    def raw_traffic_view(self, limit: int = 30) -> List[dict]:
        return list(reversed(self.raw_log[-limit:]))
