-- Run once against Azure Database for PostgreSQL using the migration identity.
-- Databricks writes to the *_ingest views; triggers make every retry idempotent.

CREATE SCHEMA IF NOT EXISTS serving;

DO $$
BEGIN
    IF to_regclass('public.transactions') IS NULL THEN
        RAISE EXCEPTION 'Apply the query-api Alembic migration before the serving projection';
    END IF;
    IF to_regclass('public.projection_status') IS NULL THEN
        RAISE EXCEPTION 'Apply the projection-status Alembic migration before the serving projection';
    END IF;
END
$$;

CREATE OR REPLACE VIEW serving.transaction_ingest AS
SELECT
    id,
    customer_id,
    source,
    source_transaction_id,
    posted_at,
    description,
    merchant,
    amount,
    currency,
    category,
    direction,
    ingestion_batch_id,
    created_at
FROM public.transactions
WHERE false;

CREATE OR REPLACE FUNCTION serving.merge_transaction()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, serving
AS $$
BEGIN
    INSERT INTO public.transactions (
        id, customer_id, source, source_transaction_id, posted_at, description,
        merchant, amount, currency, category, direction, ingestion_batch_id, created_at
    ) VALUES (
        NEW.id, NEW.customer_id, NEW.source, NEW.source_transaction_id, NEW.posted_at,
        NEW.description, NEW.merchant, NEW.amount, NEW.currency, NEW.category,
        NEW.direction, NEW.ingestion_batch_id, NEW.created_at
    )
    ON CONFLICT (source, source_transaction_id) DO UPDATE SET
        customer_id = EXCLUDED.customer_id,
        posted_at = EXCLUDED.posted_at,
        description = EXCLUDED.description,
        merchant = EXCLUDED.merchant,
        amount = EXCLUDED.amount,
        currency = EXCLUDED.currency,
        category = EXCLUDED.category,
        direction = EXCLUDED.direction,
        ingestion_batch_id = EXCLUDED.ingestion_batch_id,
        created_at = LEAST(public.transactions.created_at, EXCLUDED.created_at);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS transaction_ingest_trigger ON serving.transaction_ingest;
CREATE TRIGGER transaction_ingest_trigger
INSTEAD OF INSERT ON serving.transaction_ingest
FOR EACH ROW EXECUTE FUNCTION serving.merge_transaction();

CREATE TABLE IF NOT EXISTS serving.customer_daily_spend (
    customer_id text NOT NULL,
    spend_date date NOT NULL,
    currency char(3) NOT NULL,
    category text NOT NULL,
    total_amount numeric(20, 4) NOT NULL CHECK (total_amount >= 0),
    transaction_count bigint NOT NULL CHECK (transaction_count >= 0),
    latest_transaction_at timestamptz,
    projected_at timestamptz NOT NULL DEFAULT transaction_timestamp(),
    PRIMARY KEY (customer_id, spend_date, currency, category)
);

CREATE OR REPLACE VIEW serving.customer_daily_spend_ingest AS
SELECT
    customer_id,
    spend_date,
    currency,
    category,
    total_amount,
    transaction_count,
    latest_transaction_at
FROM serving.customer_daily_spend
WHERE false;

CREATE OR REPLACE FUNCTION serving.merge_customer_daily_spend()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, serving
AS $$
BEGIN
    INSERT INTO serving.customer_daily_spend (
        customer_id, spend_date, currency, category, total_amount,
        transaction_count, latest_transaction_at
    ) VALUES (
        NEW.customer_id, NEW.spend_date, NEW.currency, NEW.category, NEW.total_amount,
        NEW.transaction_count, NEW.latest_transaction_at
    )
    ON CONFLICT (customer_id, spend_date, currency, category) DO UPDATE SET
        total_amount = EXCLUDED.total_amount,
        transaction_count = EXCLUDED.transaction_count,
        latest_transaction_at = EXCLUDED.latest_transaction_at,
        projected_at = transaction_timestamp();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS customer_daily_spend_ingest_trigger
    ON serving.customer_daily_spend_ingest;
CREATE TRIGGER customer_daily_spend_ingest_trigger
INSTEAD OF INSERT ON serving.customer_daily_spend_ingest
FOR EACH ROW EXECUTE FUNCTION serving.merge_customer_daily_spend();

CREATE OR REPLACE VIEW serving.projection_status_ingest AS
SELECT
    name,
    projected_at,
    data_from,
    data_to,
    source_version
FROM public.projection_status
WHERE false;

CREATE OR REPLACE FUNCTION serving.merge_projection_status()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, serving
AS $$
BEGIN
    INSERT INTO public.projection_status (
        name, projected_at, data_from, data_to, source_version
    ) VALUES (
        NEW.name, NEW.projected_at, NEW.data_from, NEW.data_to, NEW.source_version
    )
    ON CONFLICT (name) DO UPDATE SET
        projected_at = EXCLUDED.projected_at,
        data_from = EXCLUDED.data_from,
        data_to = EXCLUDED.data_to,
        source_version = EXCLUDED.source_version;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS projection_status_ingest_trigger
    ON serving.projection_status_ingest;
CREATE TRIGGER projection_status_ingest_trigger
INSTEAD OF INSERT ON serving.projection_status_ingest
FOR EACH ROW EXECUTE FUNCTION serving.merge_projection_status();

REVOKE EXECUTE ON FUNCTION serving.merge_transaction() FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION serving.merge_customer_daily_spend() FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION serving.merge_projection_status() FROM PUBLIC;
