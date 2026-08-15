# Architecture & Design Decisions

## Request flow

```
User Request
     │
     ▼
TTL Predictor (middleware)
     │
     ├─ cache HIT  → return cached value, no DB call
     │
     └─ cache MISS → fetch from Primary Database
                       → score the key (recency + frequency)
                       → assign a TTL
                       → store in Cache
```

The middleware is a transparent layer — the application code doesn't need to know
whether a given response came from cache or from the database.

## Scoring formula

For each key we track a rolling window (120s) of access timestamps. From that we
derive two signals:

- **Frequency score** — number of accesses in the window, capped and normalized
  to `[0, 1]`
- **Recency score** — `exp(-age / half_life)`, where `age` is seconds since the
  last access and `half_life = 30s`. This decays smoothly rather than using a
  hard cutoff.

```
score = 0.6 * frequency_score + 0.4 * recency_score
```

Frequency is weighted slightly higher than recency because a page that's been
hit 20 times in the last two minutes is more clearly "hot" than a page that was
hit once, ten seconds ago.

## TTL tiers

| Score range | TTL | Rationale |
|---|---|---|
| ≥ 0.66 | 600s | Clearly popular — keep it cached |
| 0.3 – 0.66 | 60s | Moderately active — worth a short cache window |
| < 0.3 | 5s | Rarely accessed — evict almost immediately |

## Burst detection (risk mitigation)

**Risk:** aggressive eviction could prematurely remove a product page right as
it starts trending (e.g. a flash sale just went live), causing avoidable cache
misses during exactly the traffic spike we most want to absorb.

**Mitigation:** we compare the request rate in a short 10-second window against
the key's baseline rate over the full 120-second window. If the short-window
rate is more than 3x the baseline (and there have been at least 3 recent
requests), the key is considered "bursting" and gets a temporary +120s TTL
bonus on top of its normal tier. Once the burst subsides, scoring reverts to
normal on the next access.

## Cost savings calculation

```
cost_savings = (cache_hits × assumed_cost_per_db_query)
             − (Σ memory_cost_per_key_per_second × time_cached)
```

This is intentionally simple for the prototype — the assumed per-query DB cost
and per-key memory cost are configurable constants at the top of
`cache_engine.py`. In a production system these would be pulled from your
actual cloud billing (e.g. AWS Cost Explorer for ElastiCache, RDS pricing for
the primary DB) rather than hardcoded.

## Swapping in a real cache store

`CacheWiseMiddleware.store` is currently a plain Python dict for easy local
demoing. To use real Redis:

1. Replace reads/writes to `self.store` with `redis_client.get(key)` /
   `redis_client.set(key, value, ex=ttl)`
2. Redis handles TTL expiry natively, so `sweep_expired()` becomes unnecessary
3. `KeyStats` (the access-history tracker) can stay in-process, or move to a
   separate lightweight store (e.g. Redis sorted sets) if you need it shared
   across multiple middleware instances

The scoring and TTL-prediction logic itself doesn't change.

## Future enhancements

- **Self-learning eviction** — adapt TTL tiers automatically based on observed
  cache-miss penalties, closing the feedback loop between eviction
  aggressiveness and database load
- **Multi-tier caching** — extend the same scoring model to an edge/CDN +
  regional + origin cache hierarchy
