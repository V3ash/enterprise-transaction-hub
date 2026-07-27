"""Create a small SQLite source used by the template's bounded local canary."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE approved_transactions_v1 (
    transaction_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    transaction_at TEXT NOT NULL,
    posted_at TEXT,
    updated_at TEXT NOT NULL,
    amount TEXT NOT NULL,
    currency TEXT NOT NULL,
    direction TEXT NOT NULL,
    description TEXT NOT NULL,
    merchant_name TEXT,
    merchant_category_code TEXT,
    correlation_id TEXT
)
"""

ROWS = (
    (
        "CORE-1001",
        "CUST-001",
        "ACC-001",
        "2026-07-21T06:15:00Z",
        "2026-07-21T06:16:00Z",
        "2026-07-21T06:20:00Z",
        "249.95",
        "ZAR",
        "DEBIT",
        "Weekly supermarket shop",
        "Example Market",
        "5411",
        "CORR-1001",
    ),
    (
        "CORE-1002",
        "CUST-001",
        "ACC-001",
        "2026-07-21T07:00:00Z",
        None,
        "2026-07-21T07:05:00Z",
        "12000.00",
        "ZAR",
        "CREDIT",
        "Salary",
        None,
        None,
        "CORR-1002",
    ),
    (
        "CORE-INVALID",
        "CUST-001",
        "ACC-001",
        "2026-07-21T08:00:00Z",
        None,
        "2026-07-21T08:05:00Z",
        "0",
        "ZAR",
        "DEBIT",
        "Invalid canary row",
        None,
        None,
        "CORR-INVALID",
    ),
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    args.path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.path) as connection:
        connection.execute("DROP TABLE IF EXISTS approved_transactions_v1")
        connection.execute(SCHEMA)
        connection.executemany(
            "INSERT INTO approved_transactions_v1 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ROWS,
        )
        connection.commit()


if __name__ == "__main__":
    main()
