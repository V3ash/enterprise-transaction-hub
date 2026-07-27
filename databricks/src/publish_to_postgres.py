"""Publish Gold projections to PostgreSQL through a governed UC JDBC connection.

The PostgreSQL ingest relations are views with INSTEAD OF INSERT triggers (see
``sql/postgres_serving_schema.sql``). Spark therefore performs scalable batched
inserts while PostgreSQL applies atomic ``ON CONFLICT`` merge semantics.
"""

from __future__ import annotations

import argparse
import re
from typing import TYPE_CHECKING

from pyspark.sql import functions as F

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

spark: SparkSession = globals()["spark"]


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _identifier(value: str, name: str) -> str:
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{name} must be a simple SQL identifier")
    return value


def _source_table(catalog: str, schema: str, table: str) -> str:
    return ".".join(
        f"`{_identifier(part, 'table identifier')}`"
        for part in (catalog, schema, table)
    )


def _publish(frame, *, connection: str, relation: str) -> None:
    (
        frame.write.format("jdbc")
        .option("databricks.connection", connection)
        .option("dbtable", relation)
        .option("batchsize", "5000")
        .option("isolationLevel", "READ_COMMITTED")
        .mode("append")
        .save()
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--connection", required=True)
    parser.add_argument("--postgres-schema", default="serving")
    args = parser.parse_args()

    catalog = _identifier(args.catalog, "catalog")
    schema = _identifier(args.schema, "schema")
    postgres_schema = _identifier(args.postgres_schema, "postgres schema")
    if not args.connection.strip():
        raise ValueError("connection is required")

    transactions = spark.read.table(
        _source_table(catalog, schema, "gold_transactions")
    ).select(
        F.col("transaction_id").alias("id"),
        "customer_id",
        F.col("source_system").alias("source"),
        "source_transaction_id",
        F.coalesce(F.col("posted_at"), F.col("occurred_at")).alias("posted_at"),
        F.substring(F.col("description"), 1, 512).alias("description"),
        F.substring(F.col("merchant_name"), 1, 256).alias("merchant"),
        F.col("amount").cast("decimal(19,4)").alias("amount"),
        "currency",
        F.initcap(F.lower(F.col("category"))).alias("category"),
        F.lower(F.col("direction")).alias("direction"),
        F.when(
            F.col("source_file").isNotNull(), F.sha2(F.col("source_file"), 256)
        ).alias("ingestion_batch_id"),
        F.col("ingested_at").alias("created_at"),
    )
    daily_spend = spark.read.table(
        _source_table(catalog, schema, "gold_customer_daily_spend")
    ).select(
        "customer_id",
        "spend_date",
        "currency",
        "category",
        F.col("total_amount").cast("decimal(20,4)").alias("total_amount"),
        "transaction_count",
        "latest_transaction_at",
    )
    projection_status = transactions.agg(
        F.min("posted_at").alias("data_from"),
        F.max("posted_at").alias("data_to"),
    ).select(
        F.lit("transactions").alias("name"),
        F.current_timestamp().alias("projected_at"),
        "data_from",
        "data_to",
        F.lit(None).cast("string").alias("source_version"),
    )

    # The ingest views own atomic upsert semantics, so retries are idempotent.
    _publish(
        transactions,
        connection=args.connection,
        relation=f"{postgres_schema}.transaction_ingest",
    )
    _publish(
        daily_spend,
        connection=args.connection,
        relation=f"{postgres_schema}.customer_daily_spend_ingest",
    )
    # Publish the watermark last. The API remains stale if either data write fails.
    _publish(
        projection_status,
        connection=args.connection,
        relation=f"{postgres_schema}.projection_status_ingest",
    )


if __name__ == "__main__":
    main()
