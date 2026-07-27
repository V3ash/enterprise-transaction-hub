#!/usr/bin/env python3
"""Apply the idempotent PostgreSQL serving projection objects.

The database URL is read from QUERY_API_DATABASE_URL so credentials do not
appear in process arguments or Azure Pipeline logs.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import psycopg
from psycopg import sql

API_ROLE = "txhub_api"
PUBLISHER_ROLE = "txhub_publisher"


def psycopg_dsn(sqlalchemy_url: str) -> str:
    prefix = "postgresql+psycopg://"
    if not sqlalchemy_url.startswith(prefix):
        raise ValueError("QUERY_API_DATABASE_URL must use postgresql+psycopg://")
    return "postgresql://" + sqlalchemy_url.removeprefix(prefix)


def ensure_login_role(
    connection: psycopg.Connection[tuple[object, ...]],
    *,
    role_name: str,
    password: str,
) -> None:
    exists = connection.execute(
        "SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = %s",
        (role_name,),
    ).fetchone()
    action = "ALTER" if exists else "CREATE"
    connection.execute(
        sql.SQL(f"{action} ROLE {{}} WITH LOGIN PASSWORD {{}}").format(
            sql.Identifier(role_name),
            sql.Literal(password),
        )
    )


def apply_least_privilege_grants(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    database_name = connection.info.dbname
    for role_name in (API_ROLE, PUBLISHER_ROLE):
        connection.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(database_name),
                sql.Identifier(role_name),
            )
        )

    connection.execute(sql.SQL("REVOKE ALL ON public.transactions FROM {}").format(
        sql.Identifier(API_ROLE)
    ))
    connection.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(
        sql.Identifier(API_ROLE)
    ))
    connection.execute(sql.SQL("GRANT SELECT ON public.transactions TO {}").format(
        sql.Identifier(API_ROLE)
    ))
    connection.execute(sql.SQL("GRANT SELECT ON public.projection_status TO {}").format(
        sql.Identifier(API_ROLE)
    ))

    connection.execute(sql.SQL("REVOKE ALL ON SCHEMA serving FROM {}").format(
        sql.Identifier(PUBLISHER_ROLE)
    ))
    connection.execute(sql.SQL("GRANT USAGE ON SCHEMA serving TO {}").format(
        sql.Identifier(PUBLISHER_ROLE)
    ))
    connection.execute(
        sql.SQL(
            "GRANT SELECT, INSERT ON serving.transaction_ingest, "
            "serving.customer_daily_spend_ingest, serving.projection_status_ingest TO {}"
        ).format(sql.Identifier(PUBLISHER_ROLE))
    )


def main() -> None:
    default_sql = (
        Path(__file__).resolve().parents[1]
        / "databricks"
        / "sql"
        / "postgres_serving_schema.sql"
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sql-file", type=Path, default=default_sql)
    args = parser.parse_args()

    database_url = os.environ.get("QUERY_API_DATABASE_URL")
    if not database_url:
        parser.error("QUERY_API_DATABASE_URL is required")
    api_role_password = os.environ.get("QUERY_API_ROLE_PASSWORD")
    if not api_role_password:
        parser.error("QUERY_API_ROLE_PASSWORD is required")
    publisher_role_password = os.environ.get("PUBLISHER_ROLE_PASSWORD")
    if not publisher_role_password:
        parser.error("PUBLISHER_ROLE_PASSWORD is required")
    sql = args.sql_file.read_text(encoding="utf-8")

    with psycopg.connect(psycopg_dsn(database_url)) as connection:
        # No parameters means psycopg uses the simple-query protocol, which is
        # required for this reviewed, multi-statement migration file.
        connection.execute(sql, prepare=False)
        ensure_login_role(
            connection,
            role_name=API_ROLE,
            password=api_role_password,
        )
        ensure_login_role(
            connection,
            role_name=PUBLISHER_ROLE,
            password=publisher_role_password,
        )
        apply_least_privilege_grants(connection)
    print("Serving projection schema applied successfully.")


if __name__ == "__main__":
    main()
