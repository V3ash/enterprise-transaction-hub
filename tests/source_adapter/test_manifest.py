from __future__ import annotations

import json
from pathlib import Path

import pytest

from transaction_source_adapter import ManifestError, load_manifest


def test_example_manifest_is_disabled_safe_and_complete(manifest) -> None:
    assert manifest.manifest_version == 1
    assert manifest.source_system == "sample_core_banking"
    assert manifest.enabled is False
    assert manifest.connection_env == "TXHUB_SOURCE_DATABASE_PATH"
    assert manifest.owners.keys() == {"business", "database", "data", "devops"}
    assert manifest.selected_columns[0:2] == ("updated_at", "transaction_id")
    assert len(manifest.selected_columns) == len(set(manifest.selected_columns))


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        (("source", "password", "do-not-store-me"), "must be an environment"),
        (("source", "approved_object", "safe; DROP TABLE x"), "allowlisted"),
        (("delivery", "landing_path_env", "not-an-env"), "uppercase environment"),
        (("activation", "enabled", "yes"), "must be true or false"),
    ],
)
def test_manifest_rejects_unsafe_configuration(
    manifest_path: Path,
    tmp_path: Path,
    mutation: tuple[str, str, object],
    expected: str,
) -> None:
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    section, key, value = mutation
    document[section][key] = value
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ManifestError, match=expected):
        load_manifest(path)


def test_manifest_rejects_literal_database_url(manifest_path: Path, tmp_path: Path) -> None:
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    document["source"]["connection_env"] = "postgresql://user:password@example/db"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ManifestError, match="connection string"):
        load_manifest(path)


@pytest.mark.parametrize("secret_key", ("client_secret", "api_key", "private_key"))
def test_manifest_rejects_unrecognized_secret_fields(
    manifest_path: Path, tmp_path: Path, secret_key: str
) -> None:
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    document["source"][secret_key] = "literal-secret-material"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ManifestError, match="environment or vault reference"):
        load_manifest(path)


def test_manifest_rejects_every_unknown_field(manifest_path: Path, tmp_path: Path) -> None:
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    document["controls"]["unreviewed_switch"] = True
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ManifestError, match="controls contains unsupported fields"):
        load_manifest(path)
