"""
Simulates realistic e-commerce traffic: a small set of "hot" product
pages receives most of the requests (a Zipf-like popularity skew),
while a long tail of product pages is rarely visited. This is exactly
the pattern CacheWise is designed to exploit — cache the hot set
aggressively, evict the cold tail fast.
"""

import random


def generate_traffic_batch(
    num_products: int = 200,
    num_requests: int = 500,
    hot_fraction: float = 0.1,
    hot_traffic_share: float = 0.85,
):
    """
    Returns a list of product keys simulating one batch of incoming
    traffic. `hot_fraction` of products receive `hot_traffic_share` of
    all requests — the rest of the requests are spread across the long
    tail of rarely-visited products.
    """
    products = [f"product:{i}" for i in range(num_products)]
    hot_count = max(1, int(num_products * hot_fraction))
    hot_products = products[:hot_count]
    cold_products = products[hot_count:] or products  # guard tiny catalogs

    requests = []
    for _ in range(num_requests):
        if random.random() < hot_traffic_share:
            requests.append(random.choice(hot_products))
        else:
            requests.append(random.choice(cold_products))
    return requests


def fake_db_fetch(key: str) -> str:
    """Stand-in for an expensive primary-database read."""
    return f"<rendered page for {key}>"
