"""Lakeflow Spark Declarative Pipeline for the transaction lakehouse.

This file is evaluated by Databricks in a pipeline context. Keep dataset
functions side-effect free: Lakeflow evaluates them during planning as well as
during updates.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark import pipelines as dp
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

spark: SparkSession = globals()["spark"]


SOURCE_A_PATH = spark.conf.get("transaction_hub.source_a_path")
SOURCE_B_PATH = spark.conf.get("transaction_hub.source_b_path")
CATALOG = spark.conf.get("transaction_hub.catalog")
BRONZE_SCHEMA = spark.conf.get("transaction_hub.bronze_schema")
SILVER_SCHEMA = spark.conf.get("transaction_hub.silver_schema")
GOLD_SCHEMA = spark.conf.get("transaction_hub.gold_schema")
QUARANTINE_SCHEMA = spark.conf.get("transaction_hub.quarantine_schema")
RULE_VERSION = "2026.07.1"

BRONZE_SOURCE_A = f"{CATALOG}.{BRONZE_SCHEMA}.bronze_source_a"
BRONZE_SOURCE_B = f"{CATALOG}.{BRONZE_SCHEMA}.bronze_source_b"
SILVER_TRANSACTIONS = f"{CATALOG}.{SILVER_SCHEMA}.silver_transactions"
SILVER_QUARANTINE = f"{CATALOG}.{QUARANTINE_SCHEMA}.silver_transactions_quarantine"
GOLD_TRANSACTIONS = f"{CATALOG}.{GOLD_SCHEMA}.gold_transactions"
GOLD_DUPLICATES = f"{CATALOG}.{GOLD_SCHEMA}.gold_transaction_duplicates"
GOLD_DAILY_SPEND = f"{CATALOG}.{GOLD_SCHEMA}.gold_customer_daily_spend"
GOLD_DAILY_FLOW = f"{CATALOG}.{GOLD_SCHEMA}.gold_account_daily_net_flow"

SILVER_EXPECTATIONS = {
    "transaction_id_present": "transaction_id IS NOT NULL",
    "source_transaction_id_present": "source_transaction_id IS NOT NULL",
    "source_transaction_id_length": "length(source_transaction_id) <= 128",
    "customer_id_present": "customer_id IS NOT NULL",
    "customer_id_length": "length(customer_id) <= 64",
    "account_id_present": "account_id IS NOT NULL",
    "valid_amount": "amount IS NOT NULL AND amount > 0",
    "valid_currency": "currency RLIKE '^[A-Z]{3}$'",
    "valid_direction": "direction IN ('DEBIT', 'CREDIT')",
    "occurred_at_present": "occurred_at IS NOT NULL",
    "occurred_at_reasonable": "occurred_at <= current_timestamp() + INTERVAL 1 DAY",
    "description_length": "length(description) <= 512",
    "merchant_name_length": "merchant_name IS NULL OR length(merchant_name) <= 256",
}

SOURCE_B_SCHEMA = StructType(
    [
        StructField("id", StringType()),
        StructField("customer_id", StringType()),
        StructField("account_ref", StringType()),
        StructField("timestamp", StringType()),
        StructField("signed_amount", StringType()),
        StructField("currency", StringType()),
        StructField("counterparty", StringType()),
        StructField("merchant_category_code", StringType()),
        StructField("narrative", StringType()),
        StructField("_rescued_data", StringType()),
    ]
)


def _clean_text(column):
    return F.when(F.length(F.trim(column)) > 0, F.trim(column))


def _category_columns(description, merchant_name, mcc, direction):
    text = F.lower(F.concat_ws(" ", description, merchant_name))

    def mentions(*keywords: str):
        escaped = [keyword.replace(" ", r"\s+") for keyword in keywords]
        return text.rlike(r"(^|\W)(" + "|".join(escaped) + r")($|\W)")

    salary = (direction == "CREDIT") & mentions("salary", "payroll", "wages", "bonus")
    fees = mentions("service fee", "bank fee", "monthly fee", "overdraft fee")
    cash = mcc.isin("6010", "6011") | mentions("atm", "cash withdrawal", "cash deposit")
    transfer = mentions("transfer", "eft", "instant payment", "payment to")
    groceries = mcc.isin("5411", "5422", "5441", "5451", "5462", "5499") | mentions(
        "grocery", "supermarket", "checkers", "pick n pay", "woolworths food"
    )
    dining = mcc.isin("5812", "5813", "5814") | mentions(
        "restaurant", "cafe", "coffee", "takeaway", "uber eats"
    )
    transport = mcc.isin("4111", "4121", "4784", "5541", "5542") | mentions(
        "uber", "bolt", "fuel", "petrol", "parking", "toll"
    )
    utilities = mcc.isin("4814", "4899", "4900") | mentions(
        "electricity", "water bill", "municipality", "internet", "mobile"
    )
    housing = mentions("rent", "mortgage", "home loan", "body corporate")
    healthcare = mcc.isin("5912", "8011", "8021", "8062") | mentions(
        "pharmacy", "doctor", "clinic", "hospital", "medical"
    )
    travel = mcc.isin("3000", "4511", "7011") | mentions(
        "airline", "flight", "hotel", "airways"
    )
    entertainment = mcc.isin("5735", "5815", "7832", "7922") | mentions(
        "netflix", "spotify", "cinema", "gaming", "theatre"
    )

    ordered = (
        (salary, "INCOME", "income.salary"),
        (fees, "FEES", "fees.bank"),
        (cash, "CASH", "cash.atm"),
        (transfer, "TRANSFER", "transfer.account"),
        (groceries, "GROCERIES", "groceries.mcc"),
        (dining, "DINING", "dining.mcc"),
        (transport, "TRANSPORT", "transport.mcc"),
        (utilities, "UTILITIES", "utilities.recurring"),
        (housing, "HOUSING", "housing.recurring"),
        (healthcare, "HEALTHCARE", "healthcare.mcc"),
        (travel, "TRAVEL", "travel.mcc"),
        (entertainment, "ENTERTAINMENT", "entertainment.mcc"),
    )
    category = F.lit("OTHER")
    rule_id = F.lit("fallback.other")
    for condition, category_value, rule_value in reversed(ordered):
        category = F.when(condition, F.lit(category_value)).otherwise(category)
        rule_id = F.when(condition, F.lit(rule_value)).otherwise(rule_id)
    return category, rule_id


def _validation_errors():
    candidates = F.array(
        F.when(
            F.col("source_transaction_id").isNull(),
            F.lit("source_transaction_id_required"),
        ),
        F.when(
            F.length(F.col("source_transaction_id")) > 128,
            F.lit("source_transaction_id_too_long"),
        ),
        F.when(F.col("customer_id").isNull(), F.lit("customer_id_required")),
        F.when(F.length(F.col("customer_id")) > 64, F.lit("customer_id_too_long")),
        F.when(F.col("account_id").isNull(), F.lit("account_id_required")),
        F.when(F.col("occurred_at").isNull(), F.lit("occurred_at_invalid")),
        F.when(
            F.col("occurred_at") > F.current_timestamp() + F.expr("INTERVAL 1 DAY"),
            F.lit("occurred_at_in_future"),
        ),
        F.when(
            F.col("amount").isNull() | (F.col("amount") <= 0), F.lit("amount_invalid")
        ),
        F.when(
            F.col("currency").isNull() | ~F.col("currency").rlike("^[A-Z]{3}$"),
            F.lit("currency_invalid"),
        ),
        F.when(
            F.col("direction").isNull() | ~F.col("direction").isin("DEBIT", "CREDIT"),
            F.lit("direction_invalid"),
        ),
        F.when(F.col("description").isNull(), F.lit("description_required")),
        F.when(F.length(F.col("description")) > 512, F.lit("description_too_long")),
        F.when(F.length(F.col("merchant_name")) > 256, F.lit("merchant_name_too_long")),
        F.when(
            F.col("merchant_category_code").isNotNull()
            & ~F.col("merchant_category_code").rlike(r"^\d{4}$"),
            F.lit("merchant_category_code_invalid"),
        ),
        F.when(
            F.col("_rescued_data").isNotNull(), F.lit("schema_rescued_data_present")
        ),
    )
    return F.filter(candidates, lambda issue: issue.isNotNull())


def _finish_canonical(frame: DataFrame) -> DataFrame:
    category, rule_id = _category_columns(
        F.col("description"),
        F.col("merchant_name"),
        F.col("merchant_category_code"),
        F.col("direction"),
    )
    canonical_hash = F.sha2(
        F.concat_ws(
            "|",
            F.lit("transaction-hub-v1"),
            F.col("source_system"),
            F.col("source_transaction_id"),
        ),
        256,
    )
    # Deterministic UUIDv8, equivalent to normalization._canonical_id.
    canonical_id = F.concat(
        F.substring(canonical_hash, 1, 8),
        F.lit("-"),
        F.substring(canonical_hash, 9, 4),
        F.lit("-8"),
        F.substring(canonical_hash, 14, 3),
        F.lit("-a"),
        F.substring(canonical_hash, 18, 3),
        F.lit("-"),
        F.substring(canonical_hash, 21, 12),
    )
    merchant_identity = F.regexp_replace(
        F.lower(F.coalesce(F.col("merchant_name"), F.col("description"))),
        "[^a-z0-9]+",
        "",
    )
    semantic_fingerprint = F.sha2(
        F.concat_ws(
            "|",
            F.col("customer_id"),
            F.col("account_id"),
            F.format_string("%.2f", F.col("amount")),
            F.col("currency"),
            F.col("direction"),
            merchant_identity,
        ),
        256,
    )
    return (
        frame.withColumn("transaction_id", canonical_id)
        .withColumn("category", category)
        .withColumn("category_rule_id", rule_id)
        .withColumn("category_rule_version", F.lit(RULE_VERSION))
        .withColumn("semantic_fingerprint", semantic_fingerprint)
        .withColumn("validation_errors", _validation_errors())
        .withColumn("is_valid", F.size(F.col("validation_errors")) == 0)
    )


@dp.table(
    name=BRONZE_SOURCE_A,
    comment="Immutable JSON-Line events from mock source A with ingestion metadata.",
    table_properties={
        "quality": "bronze",
        "pipelines.autoOptimize.managed": "true",
        "delta.enableChangeDataFeed": "true",
    },
)
@dp.expect("raw_payload_present", "raw_payload IS NOT NULL AND length(raw_payload) > 0")
def bronze_source_a():
    return (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "text")
        .option("cloudFiles.includeExistingFiles", "true")
        .load(SOURCE_A_PATH)
        .select(
            F.col("value").alias("raw_payload"),
            F.col("_metadata.file_path").alias("source_file"),
            F.col("_metadata.file_modification_time").alias("source_modified_at"),
            F.current_timestamp().alias("ingested_at"),
        )
    )


@dp.table(
    name=BRONZE_SOURCE_B,
    comment="Immutable CSV rows from mock source B with rescued schema data.",
    table_properties={
        "quality": "bronze",
        "pipelines.autoOptimize.managed": "true",
        "delta.enableChangeDataFeed": "true",
    },
)
@dp.expect("source_id_present", "id IS NOT NULL")
def bronze_source_b():
    source_columns = [
        field.name for field in SOURCE_B_SCHEMA if field.name != "_rescued_data"
    ]
    frame = (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "csv")
        .option("header", "true")
        .option("rescuedDataColumn", "_rescued_data")
        .option("cloudFiles.includeExistingFiles", "true")
        .schema(SOURCE_B_SCHEMA)
        .load(SOURCE_B_PATH)
    )
    return frame.select(
        "*",
        F.to_json(F.struct(*[F.col(name) for name in source_columns])).alias(
            "raw_payload"
        ),
        F.col("_metadata.file_path").alias("source_file"),
        F.col("_metadata.file_modification_time").alias("source_modified_at"),
        F.current_timestamp().alias("ingested_at"),
    )


def _normalize_source_a(frame: DataFrame) -> DataFrame:
    raw = F.col("raw_payload")
    signed_amount = F.get_json_object(raw, "$.amount.value").cast("decimal(20,4)")
    direction_raw = F.upper(F.trim(F.get_json_object(raw, "$.direction")))
    return frame.select(
        F.lit("source_a").alias("source_system"),
        _clean_text(F.get_json_object(raw, "$.transaction_id")).alias(
            "source_transaction_id"
        ),
        _clean_text(F.get_json_object(raw, "$.customer_id")).alias("customer_id"),
        _clean_text(F.get_json_object(raw, "$.account_id")).alias("account_id"),
        F.to_timestamp(F.get_json_object(raw, "$.booked_at")).alias("occurred_at"),
        F.to_timestamp(F.get_json_object(raw, "$.posted_at")).alias("posted_at"),
        F.abs(signed_amount).alias("amount"),
        F.upper(_clean_text(F.get_json_object(raw, "$.amount.currency"))).alias(
            "currency"
        ),
        F.when(direction_raw.isin("DEBIT", "DBIT", "D"), F.lit("DEBIT"))
        .when(direction_raw.isin("CREDIT", "CRDT", "C"), F.lit("CREDIT"))
        .alias("direction"),
        _clean_text(F.get_json_object(raw, "$.description")).alias("description"),
        _clean_text(F.get_json_object(raw, "$.merchant.name")).alias("merchant_name"),
        _clean_text(F.get_json_object(raw, "$.merchant.mcc")).alias(
            "merchant_category_code"
        ),
        F.sha2(raw, 256).alias("source_payload_hash"),
        "raw_payload",
        "source_file",
        "ingested_at",
        F.lit(None).cast("string").alias("_rescued_data"),
    )


def _normalize_source_b(frame: DataFrame) -> DataFrame:
    signed_amount = F.col("signed_amount").cast("decimal(20,4)")
    return frame.select(
        F.lit("source_b").alias("source_system"),
        _clean_text(F.col("id")).alias("source_transaction_id"),
        _clean_text(F.col("customer_id")).alias("customer_id"),
        _clean_text(F.col("account_ref")).alias("account_id"),
        F.to_timestamp(F.col("timestamp")).alias("occurred_at"),
        F.lit(None).cast("timestamp").alias("posted_at"),
        F.abs(signed_amount).alias("amount"),
        F.upper(_clean_text(F.col("currency"))).alias("currency"),
        F.when(signed_amount < 0, F.lit("DEBIT"))
        .when(signed_amount > 0, F.lit("CREDIT"))
        .alias("direction"),
        F.coalesce(
            _clean_text(F.col("narrative")), _clean_text(F.col("counterparty"))
        ).alias("description"),
        _clean_text(F.col("counterparty")).alias("merchant_name"),
        _clean_text(F.col("merchant_category_code")).alias("merchant_category_code"),
        F.sha2(F.col("raw_payload"), 256).alias("source_payload_hash"),
        "raw_payload",
        "source_file",
        "ingested_at",
        "_rescued_data",
    )


@dp.temporary_view(name="parsed_transactions")
def parsed_transactions():
    source_a = _normalize_source_a(spark.readStream.table(BRONZE_SOURCE_A))
    source_b = _normalize_source_b(spark.readStream.table(BRONZE_SOURCE_B))
    return _finish_canonical(source_a.unionByName(source_b))


@dp.table(
    name=SILVER_QUARANTINE,
    comment="Invalid canonical candidates retained with field-level reasons for remediation.",
    table_properties={"quality": "quarantine", "delta.enableChangeDataFeed": "true"},
)
@dp.expect("has_validation_errors", "size(validation_errors) > 0")
def silver_transactions_quarantine():
    return spark.readStream.table("parsed_transactions").filter(~F.col("is_valid"))


@dp.table(
    name=SILVER_TRANSACTIONS,
    comment="Validated canonical transactions before semantic deduplication.",
    table_properties={
        "quality": "silver",
        "delta.enableChangeDataFeed": "true",
        "delta.autoOptimize.optimizeWrite": "true",
    },
    cluster_by=["customer_id", "occurred_at"],
)
@dp.expect_all_or_drop(SILVER_EXPECTATIONS)
def silver_transactions():
    return (
        spark.readStream.table("parsed_transactions")
        .filter(F.col("is_valid"))
        .drop("is_valid", "validation_errors", "_rescued_data")
    )


def _source_priority():
    return (
        F.when(F.col("source_system") == "source_a", F.lit(0))
        .when(F.col("source_system") == "source_b", F.lit(1))
        .otherwise(F.lit(9))
    )


def _exact_ranked_transactions() -> DataFrame:
    window = Window.partitionBy("transaction_id").orderBy(
        F.col("ingested_at").asc(),
        F.col("source_payload_hash").asc(),
    )
    return (
        spark.read.table(SILVER_TRANSACTIONS)
        .withColumn("exact_duplicate_rank", F.row_number().over(window))
        .withColumn(
            "exact_survivor_transaction_id", F.first("transaction_id").over(window)
        )
    )


def _semantic_ranked_transactions() -> DataFrame:
    exact_survivors = (
        _exact_ranked_transactions()
        .filter(F.col("exact_duplicate_rank") == 1)
        .drop("exact_duplicate_rank", "exact_survivor_transaction_id")
    )
    sessions = (
        exact_survivors.groupBy(
            "semantic_fingerprint",
            F.session_window("occurred_at", "5 minutes").alias("dedupe_session"),
        )
        .count()
        .drop("count")
    )
    transaction = exact_survivors.alias("transaction")
    session = sessions.alias("session")
    assigned = transaction.join(
        session,
        (
            F.col("transaction.semantic_fingerprint")
            == F.col("session.semantic_fingerprint")
        )
        & (
            F.col("transaction.occurred_at")
            >= F.col("session.dedupe_session").getField("start")
        )
        & (
            F.col("transaction.occurred_at")
            < F.col("session.dedupe_session").getField("end")
        ),
        "inner",
    ).select("transaction.*", F.col("session.dedupe_session").alias("dedupe_session"))
    deduplication_key = F.sha2(
        F.concat_ws(
            "|",
            F.col("semantic_fingerprint"),
            F.col("dedupe_session").getField("start").cast("string"),
        ),
        256,
    )
    window = Window.partitionBy(
        "semantic_fingerprint", F.col("dedupe_session").getField("start")
    ).orderBy(
        _source_priority(),
        F.col("ingested_at").asc(),
        F.col("transaction_id").asc(),
    )
    return (
        assigned.withColumn("deduplication_key", deduplication_key)
        .withColumn("duplicate_rank", F.row_number().over(window))
        .withColumn("survivor_transaction_id", F.first("transaction_id").over(window))
    )


@dp.materialized_view(
    name=GOLD_TRANSACTIONS,
    comment="Deduplicated, query-ready customer transactions.",
    table_properties={"quality": "gold", "delta.enableChangeDataFeed": "true"},
    cluster_by=["customer_id", "occurred_at"],
)
@dp.expect_or_fail("one_survivor_per_key", "duplicate_rank = 1")
def gold_transactions():
    return (
        _semantic_ranked_transactions()
        .filter(F.col("duplicate_rank") == 1)
        .drop(
            "raw_payload", "dedupe_session", "duplicate_rank", "survivor_transaction_id"
        )
    )


@dp.materialized_view(
    name=GOLD_DUPLICATES,
    comment="Auditable duplicate records and the canonical survivor selected for each.",
    table_properties={"quality": "gold_audit"},
)
def gold_transaction_duplicates():
    exact = (
        _exact_ranked_transactions()
        .filter(F.col("exact_duplicate_rank") > 1)
        .select(
            "transaction_id",
            F.col("exact_survivor_transaction_id").alias("survivor_transaction_id"),
            "source_system",
            "source_transaction_id",
            F.col("transaction_id").alias("deduplication_key"),
            "occurred_at",
            "ingested_at",
            F.lit("exact_source_id").alias("duplicate_reason"),
        )
    )
    semantic = (
        _semantic_ranked_transactions()
        .filter(F.col("duplicate_rank") > 1)
        .select(
            "transaction_id",
            "survivor_transaction_id",
            "source_system",
            "source_transaction_id",
            "deduplication_key",
            "occurred_at",
            "ingested_at",
            F.lit("semantic_fingerprint_within_5_minute_session").alias(
                "duplicate_reason"
            ),
        )
    )
    return exact.unionByName(semantic)


@dp.materialized_view(
    name=GOLD_DAILY_SPEND,
    comment="Daily debit spend by customer, currency, and explainable category.",
    table_properties={"quality": "gold"},
    cluster_by=["customer_id", "spend_date"],
)
@dp.expect_or_fail("non_negative_spend", "total_amount >= 0")
def gold_customer_daily_spend():
    return (
        spark.read.table(GOLD_TRANSACTIONS)
        .filter(F.col("direction") == "DEBIT")
        .groupBy(
            "customer_id",
            F.to_date("occurred_at").alias("spend_date"),
            "currency",
            "category",
        )
        .agg(
            F.sum("amount").cast("decimal(20,4)").alias("total_amount"),
            F.count("transaction_id").alias("transaction_count"),
            F.max("occurred_at").alias("latest_transaction_at"),
        )
    )


@dp.materialized_view(
    name=GOLD_DAILY_FLOW,
    comment="Daily debit, credit, and net movement for each customer account.",
    table_properties={"quality": "gold"},
    cluster_by=["account_id", "flow_date"],
)
def gold_account_daily_net_flow():
    signed_amount = F.when(F.col("direction") == "DEBIT", -F.col("amount")).otherwise(
        F.col("amount")
    )
    return (
        spark.read.table(GOLD_TRANSACTIONS)
        .groupBy(
            "customer_id",
            "account_id",
            F.to_date("occurred_at").alias("flow_date"),
            "currency",
        )
        .agg(
            F.sum(
                F.when(F.col("direction") == "DEBIT", F.col("amount")).otherwise(
                    F.lit(0)
                )
            )
            .cast("decimal(20,4)")
            .alias("debit_amount"),
            F.sum(
                F.when(F.col("direction") == "CREDIT", F.col("amount")).otherwise(
                    F.lit(0)
                )
            )
            .cast("decimal(20,4)")
            .alias("credit_amount"),
            F.sum(signed_amount).cast("decimal(20,4)").alias("net_amount"),
            F.count("transaction_id").alias("transaction_count"),
        )
    )
