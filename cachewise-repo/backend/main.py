"""
CacheWise API
-------------
Exposes the CacheWise middleware over a small REST API so the dashboard
(frontend/index.html) — or any other client — can trigger simulated
traffic and read live cache metrics.

Run with:
    uvicorn main:app --reload --port 8000

Then open frontend/index.html in a browser (it talks to
http://localhost:8000 by default — see API_URL in that file).
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from cache_engine import CacheWiseMiddleware
from traffic_simulator import generate_traffic_batch, fake_db_fetch

app = FastAPI(title="CacheWise API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # fine for a hackathon demo — tighten for production
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = CacheWiseMiddleware()


@app.post("/simulate/traffic")
def simulate_traffic(requests: int = 300, num_products: int = 200):
    """Fire a batch of simulated e-commerce requests through the middleware."""
    keys = generate_traffic_batch(num_products=num_products, num_requests=requests)
    for key in keys:
        engine.request(key, fake_db_fetch)
    engine.sweep_expired()
    return stats()


@app.get("/stats")
def stats():
    return {
        "total_requests": engine.total_requests,
        "hits": engine.hits,
        "misses": engine.misses,
        "evictions": engine.evictions,
        "hit_rate_pct": round(engine.hit_rate() * 100, 2),
        "cost_savings_usd": round(engine.cost_savings_usd(), 4),
        "active_cached_keys": len(engine.store),
    }


@app.get("/cache/optimized-view")
def optimized_view():
    """The 'Optimized Cache View' from the pitch deck — current keys, TTL, score."""
    return engine.optimized_cache_view()


@app.get("/cache/raw-log")
def raw_log(limit: int = 30):
    """The 'Raw Traffic View' from the pitch deck — recent requests, hit or miss."""
    return engine.raw_traffic_view(limit=limit)


@app.post("/reset")
def reset():
    global engine
    engine = CacheWiseMiddleware()
    return {"status": "reset"}


@app.get("/")
def root():
    return {"message": "CacheWise API is running. Visit /docs for the interactive API explorer."}
