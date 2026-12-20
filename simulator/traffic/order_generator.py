"""Deterministic seeded synthetic order generator for the Order-to-Cash slice."""

import argparse
import random
from typing import Any

import httpx

SYNTHETIC_CUSTOMERS = [
    "CUST-APEX-MFG",
    "CUST-BOREAL-ENG",
    "CUST-HELIX-AUTO",
    "CUST-KESTREL-IND",
    "CUST-ORION-ROBOTICS",
]

SKU_POOL = [
    "NS-HYD-100",
    "NS-SRV-210",
    "NS-SNS-305",
    "NS-PLC-420",
    "NS-CPL-512",
]


def build_order_payload(rng: random.Random, *, force_decline: bool = False) -> dict[str, Any]:
    customer = rng.choice(SYNTHETIC_CUSTOMERS)
    if force_decline:
        customer = f"{customer}-DECLINE"
    num_lines = rng.randint(1, 3)
    chosen_skus = rng.sample(SKU_POOL, k=num_lines)
    items = [{"sku": sku, "quantity": rng.randint(1, 4)} for sku in chosen_skus]
    return {"customer_ref": customer, "currency": "USD", "items": items}


def generate_orders(
    *,
    gateway_url: str = "http://127.0.0.1:8101",
    count: int = 5,
    seed: int = 42,
    include_decline: bool = True,
) -> list[dict[str, Any]]:
    """Submit reproducible synthetic orders through the real API Gateway HTTP interface."""
    rng = random.Random(seed)
    results: list[dict[str, Any]] = []
    with httpx.Client(timeout=15.0) as client:
        for i in range(count):
            force_decline = include_decline and count >= 3 and i == count - 1
            payload = build_order_payload(rng, force_decline=force_decline)
            resp = client.post(f"{gateway_url.rstrip('/')}/orders", json=payload)
            results.append({"status_code": resp.status_code, "body": resp.json()})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate seeded synthetic Northstar orders.")
    parser.add_argument("--gateway-url", default="http://127.0.0.1:8101")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-decline", action="store_true")
    args = parser.parse_args()

    results = generate_orders(
        gateway_url=args.gateway_url,
        count=args.count,
        seed=args.seed,
        include_decline=not args.no_decline,
    )
    ok = sum(1 for r in results if r["status_code"] == 201)
    print(
        f"Generated {len(results)} synthetic orders "
        f"({ok} completed, {len(results) - ok} rejected/compensated)."
    )


if __name__ == "__main__":
    main()
