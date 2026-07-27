"""Command-line entry point for manifest validation and a bounded SQLite canary."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path

from .database import DbApiKeysetReader
from .filesystem import FileBatchSink, FileCheckpointStore
from .manifest import ManifestError, load_manifest
from .mapping import ManifestRowMapper
from .models import json_value
from .runtime import AdapterRunner


def _environment(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"required environment variable is not set: {name}")
    return value


def _sqlite_read_only(path: str, timeout_seconds: int) -> sqlite3.Connection:
    database_uri = Path(path).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(
        database_uri,
        uri=True,
        timeout=float(timeout_seconds),
    )
    connection.execute("PRAGMA query_only = ON")
    return connection


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="transaction-source-adapter")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="validate an onboarding manifest")
    validate.add_argument("--manifest", required=True, type=Path)
    run = subparsers.add_parser("run-once", help="run one finite SQLite extraction canary")
    run.add_argument("--manifest", required=True, type=Path)
    run.add_argument(
        "--allow-disabled",
        action="store_true",
        help="allow a local canary while activation.enabled is false",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
        if args.command == "validate":
            print(
                json.dumps(
                    {
                        "valid": True,
                        "adapter_id": manifest.adapter_id,
                        "source_system": manifest.source_system,
                        "enabled": manifest.enabled,
                    },
                    sort_keys=True,
                )
            )
            return 0
        if not manifest.enabled and not args.allow_disabled:
            raise RuntimeError(
                "source is disabled; use a protected change to activate it or "
                "--allow-disabled for a local canary"
            )
        if manifest.engine != "sqlite":
            raise RuntimeError(
                "the bundled canary supports SQLite only; add the approved driver "
                "and a dialect-specific reader before using a live database"
            )
        database_path = _environment(manifest.connection_env)
        landing_path = _environment(manifest.landing_path_env)
        checkpoint_path = _environment(manifest.checkpoint_path_env)
        reader = DbApiKeysetReader(
            connection_factory=lambda: _sqlite_read_only(
                database_path, manifest.query_timeout_seconds
            ),
            approved_object=manifest.approved_object,
            selected_columns=manifest.selected_columns,
            watermark_column=manifest.watermark_column,
            tie_breaker_column=manifest.tie_breaker_column,
        )
        report = AdapterRunner(
            manifest=manifest,
            reader=reader,
            mapper=ManifestRowMapper(manifest),
            sink=FileBatchSink(landing_path),
            checkpoints=FileCheckpointStore(checkpoint_path),
        ).run_once()
        print(json.dumps(json_value(asdict(report)), sort_keys=True))
        return 0 if report.quality_passed else 2
    except (ManifestError, RuntimeError, ValueError) as exc:
        print(f"source adapter failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
