"""Generate deterministic source-A JSON Lines and source-B CSV fixtures.

Usage:
    python tools/generate_mock_data.py --output ./work/landing --count 50 --include-invalid
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random


MERCHANTS = (
    ("Checkers Sandton", "5411", "Weekly supermarket shop"),
    ("Bean There Coffee", "5814", "Coffee with client"),
    ("Gautrain", "4111", "Train fare"),
    ("City Power", "4900", "Prepaid electricity"),
    ("Dis-Chem Pharmacy", "5912", "Pharmacy purchase"),
    ("Netflix", "5815", "Monthly streaming subscription"),
)


def _source_a_record(
    index: int, occurred_at: datetime, rng: random.Random
) -> dict[str, object]:
    merchant, mcc, description = MERCHANTS[index % len(MERCHANTS)]
    amount = f"{rng.uniform(25, 1_500):.2f}"
    return {
        "transaction_id": f"A-{index:06d}",
        "customer_id": f"CUST-{index % 8:03d}",
        "account_id": f"ACC-{index % 12:03d}",
        "booked_at": occurred_at.isoformat().replace("+00:00", "Z"),
        "amount": {"value": amount, "currency": "ZAR"},
        "direction": "DEBIT",
        "merchant": {"name": merchant, "mcc": mcc},
        "description": description,
    }


def _source_b_record(
    index: int, occurred_at: datetime, rng: random.Random
) -> dict[str, str]:
    merchant, mcc, description = MERCHANTS[(index + 2) % len(MERCHANTS)]
    amount = f"-{rng.uniform(25, 1_500):.2f}"
    return {
        "id": f"B-{index:06d}",
        "customer_id": f"CUST-{index % 8:03d}",
        "account_ref": f"ACC-{index % 12:03d}",
        "timestamp": occurred_at.isoformat().replace("+00:00", "Z"),
        "signed_amount": amount,
        "currency": "ZAR",
        "counterparty": merchant,
        "merchant_category_code": mcc,
        "narrative": description,
    }


def generate(
    output: Path, count: int, seed: int, include_invalid: bool
) -> tuple[Path, Path]:
    if count < 1:
        raise ValueError("count must be at least 1")
    rng = random.Random(seed)
    start = datetime(2026, 7, 1, 6, 0, tzinfo=timezone.utc)
    source_a = [
        _source_a_record(i, start + timedelta(minutes=17 * i), rng)
        for i in range(count)
    ]
    source_b = [
        _source_b_record(i, start + timedelta(minutes=19 * i), rng)
        for i in range(count)
    ]

    # One deliberate cross-source duplicate proves semantic deduplication in Gold.
    source_b[0].update(
        {
            "customer_id": str(source_a[0]["customer_id"]),
            "account_ref": str(source_a[0]["account_id"]),
            "timestamp": str(source_a[0]["booked_at"]),
            "signed_amount": f"-{source_a[0]['amount']['value']}",  # type: ignore[index]
            "counterparty": str(source_a[0]["merchant"]["name"]),  # type: ignore[index]
            "merchant_category_code": str(source_a[0]["merchant"]["mcc"]),  # type: ignore[index]
            "narrative": str(source_a[0]["description"]),
        }
    )
    if include_invalid:
        source_a.append(
            {
                "transaction_id": "A-INVALID",
                "customer_id": "",
                "account_id": "ACC-INVALID",
                "booked_at": "not-a-timestamp",
                "amount": {"value": "0", "currency": "RAND"},
                "direction": "UNKNOWN",
                "merchant": {"name": "Unknown", "mcc": "ABC"},
                "description": "Deliberate quarantine fixture",
            }
        )

    source_a_dir = output / "source_a"
    source_b_dir = output / "source_b"
    source_a_dir.mkdir(parents=True, exist_ok=True)
    source_b_dir.mkdir(parents=True, exist_ok=True)
    source_a_path = source_a_dir / "transactions.jsonl"
    source_b_path = source_b_dir / "transactions.csv"

    with source_a_path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in source_a:
            handle.write(
                json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
            )
    with source_b_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(source_b[0]))
        writer.writeheader()
        writer.writerows(source_b)
    return source_a_path, source_b_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, default=25, help="records per source")
    parser.add_argument("--seed", type=int, default=730)
    parser.add_argument("--include-invalid", action="store_true")
    args = parser.parse_args()
    source_a, source_b = generate(
        args.output, args.count, args.seed, args.include_invalid
    )
    print(f"source_a={source_a}")
    print(f"source_b={source_b}")


if __name__ == "__main__":
    main()
