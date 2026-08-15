# CacheWise: Predictive Cloud-Cost Caching Engine

**Hackathon problem statement:** Application Scaling — Smart Cache Eviction & Cost Savings

E-commerce sites cache thousands of product pages. Blindly caching everything costs
massive amounts of money in memory fees (like AWS ElastiCache), while caching too
little overloads the primary database.

CacheWise is a middleware layer that analyzes traffic patterns to dynamically adjust
cache TTLs (Time-to-Live). Popular items get long TTLs; rarely visited items are
evicted almost instantly — freeing memory for what actually matters, and cutting
database load during traffic spikes.

## How it works

```
User Request → TTL Predictor → Cache Store (Redis / in-memory)
                              ↓ (on cache miss)
                         Primary Database
```

Every incoming request is scored using a **recency + frequency** blend:

- **Frequency** — how many times a key was requested in the last 120 seconds
- **Recency** — an exponential decay score based on time since last access
- **Burst detection** — a sudden short-term spike in requests (e.g. a flash sale)
  temporarily extends a key's TTL instead of letting it get evicted mid-spike

That score maps to one of three TTL tiers (short / medium / long), so hot product
pages stay cached while cold ones are evicted almost immediately.

See [`docs/architecture.md`](docs/architecture.md) for more detail on the scoring
formula and design decisions.

## Repo structure

```
cachewise/
├── backend/
│   ├── cache_engine.py        # core scoring + TTL prediction logic
│   ├── traffic_simulator.py   # simulates skewed e-commerce traffic
│   ├── main.py                # FastAPI app exposing it all as a REST API
│   └── requirements.txt
├── frontend/
│   └── index.html             # single-file admin dashboard (vanilla JS + Chart.js)
├── docs/
│   └── architecture.md
└── README.md
```

## Running it locally

**1. Start the backend**

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

The interactive API docs are then available at `http://localhost:8000/docs`.

**2. Open the dashboard**

Just open `frontend/index.html` directly in a browser (no build step needed).
Click **"Simulate Traffic Batch"** to fire simulated e-commerce traffic through
the middleware and watch the hit rate, cost savings, and cache contents update
live.

> The dashboard talks to `http://localhost:8000` by default — change `API_URL`
> at the top of `frontend/index.html`'s `<script>` block if you run the backend
> elsewhere.

## Tech stack

| Layer | Technology | Role |
|---|---|---|
| Cache layer | Redis / AWS ElastiCache (in-memory dict in this prototype) | high-speed key-value caching |
| Access scoring | Custom recency-frequency hybrid (Python) | decides TTL per key |
| Orchestration | Python + FastAPI | middleware intercepting cache reads/writes |
| Frontend | Vanilla JS + Chart.js | real-time admin dashboard |

## Key dashboard metrics

- **Database Cost Savings ($)** — calculated in real time from the cache hit rate
  (every hit avoids one primary-database read)
- **Cache Hit Rate (%)** — live tracking of hits vs. total requests

## Team

CodeBlooded — Varad Chavan, Madhura Lad, Anish Achrekar, Rajat Gahlot
Shree L.R. Tiwari College

## References

1. Megiddo & Modha, *"ARC: A Self-Tuning, Low Overhead Replacement Cache,"* USENIX FAST 2003
2. O'Neil, O'Neil & Weikum, *"The LRU-K Page Replacement Algorithm for Database Disk Buffering,"* SIGMOD 1993

## Status

This is a hackathon prototype built to demonstrate the core scoring/TTL algorithm
and dashboard concept end-to-end. The cache store is currently in-memory for easy
local demoing — swapping in a real Redis client is a drop-in change (see
`docs/architecture.md`).

## License

MIT — see [LICENSE](LICENSE).
