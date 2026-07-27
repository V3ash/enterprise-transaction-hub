#!/usr/bin/env python3
"""Generate deterministic, synthetic transactions for both mock sources.

The records are intentionally different at each source boundary so that the
normalization layer has meaningful work to do. No real customer data is used.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5


@dataclass(frozen=True)
class Merchant:
    name: str
    mcc: str
    low: int
    high: int
    narrative: str


MERCHANTS = (
    Merchant("Fresh Market", "5411", 12, 180, "Weekly groceries"),
    Merchant("City Coffee", "5814", 3, 18, "Card purchase"),
    Merchant("Metro Rail", "4111", 8, 75, "Monthly commute"),
    Merchant("Power Utility", "4900", 40, 260, "Electricity account"),
    Merchant("Cloud Books", "5942", 9, 95, "Online purchase"),
    Merchant("Corner Pharmacy", "5912", 6, 140, "Health purchase"),
)


def _money(rng: random.Random, merchant: Merchant) -> Decimal:
    cents = rng.randint(merchant.low * 100, merchant.high * 100)
    return (Decimal(cents) / Decimal(100)).quantize(Decimal("0.01"))


def generate(count: int, seed: int, anchor: datetime) -> tuple[list[dict], list[dict]]:
    rng = random.Random(seed)
    source_a: list[dict] = []
    source_b: list[dict] = []

    for index in range(count):
        merchant = rng.choice(MERCHANTS)
        customer = f"cust-{(index % 5) + 1:03d}"
        timestamp = anchor - timedelta(hours=index * 3 + rng.randint(0, 2))
        amount = _money(rng, merchant)
        transaction_id = str(uuid5(NAMESPACE_URL, f"txhub:a:{seed}:{index}"))

        source_a.append(
            {
                "transaction_id": transaction_id,
                "customer_id": customer,
                "account_id": f"acct-{(index % 7) + 1:03d}",
                "booked_at": timestamp.isoformat().replace("+00:00", "Z"),
                "amount": {"value": str(amount), "currency": "ZAR"},
                "direction": "DEBIT",
                "merchant": {"name": merchant.name, "mcc": merchant.mcc},
                "description": merchant.narrative,
            }
        )

        b_timestamp = timestamp - timedelta(minutes=17)
        source_b.append(
            {
                "id": str(uuid5(NAMESPACE_URL, f"txhub:b:{seed}:{index}")),
                "account_ref": f"acct-{(index % 7) + 1:03d}",
                "customer_id": customer,
                "timestamp": b_timestamp.isoformat().replace("+00:00", "Z"),
                "signed_amount": f"-{amount}",
                "currency": "ZAR",
                "counterparty": merchant.name,
                "merchant_category_code": merchant.mcc,
                "narrative": merchant.narrative,
            }
        )

    # Include a deterministic source replay to exercise idempotent deduplication.
    if source_a:
        source_a.append(dict(source_a[0]))
    return source_a, source_b


def write_data(output: Path, source_a: list[dict], source_b: list[dict]) -> None:
    a_dir = output / "source-a"
    b_dir = output / "source-b"
    a_dir.mkdir(parents=True, exist_ok=True)
    b_dir.mkdir(parents=True, exist_ok=True)

    with (a_dir / "transactions.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for record in source_a:
            stream.write(json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n")

    with (b_dir / "transactions.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(source_b[0].keys()))
        writer.writeheader()
        writer.writerows(source_b)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=20260720)
    parser.add_argument(
        "--anchor",
        type=datetime.fromisoformat,
        default=datetime(2026, 7, 20, 6, 0, tzinfo=UTC),
        help="ISO-8601 timestamp used as the newest event time",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "sample-data",
    )
    args = parser.parse_args()

    if args.count < 1:
        parser.error("--count must be at least 1")
    anchor = args.anchor if args.anchor.tzinfo else args.anchor.replace(tzinfo=UTC)
    source_a, source_b = generate(args.count, args.seed, anchor.astimezone(UTC))
    write_data(args.output, source_a, source_b)
    print(f"Wrote {len(source_a)} Source A and {len(source_b)} Source B records to {args.output}")


if __name__ == "__main__":
    main()
