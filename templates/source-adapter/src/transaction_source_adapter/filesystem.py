"""Local immutable landing and checkpoint implementations for tests and canaries."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .models import (
    KeysetCursor,
    PublishReceipt,
    RejectedRecord,
    SourceEnvelope,
    VersionedCheckpoint,
    canonical_json,
)


class LandingIntegrityError(RuntimeError):
    """An immutable batch path exists with unexpected content."""


class CheckpointConflictError(RuntimeError):
    """Another runner advanced the checkpoint or state is inconsistent."""


def _lines(values: Sequence[dict[str, Any]]) -> bytes:
    if not values:
        return b""
    return ("\n".join(canonical_json(value) for value in values) + "\n").encode("utf-8")


class FileBatchSink:
    """Publish deterministic JSON Lines batches for a local, single-runner canary.

    Production must atomically claim each start cursor and use ADLS conditional-create semantics.
    """

    def __init__(self, root: str | Path):
        self._root = Path(root)

    def publish(
        self,
        *,
        source_system: str,
        schema_version: int,
        batch_id: str,
        start_cursor: KeysetCursor,
        end_cursor: KeysetCursor,
        accepted: Sequence[SourceEnvelope],
        rejected: Sequence[RejectedRecord],
    ) -> PublishReceipt:
        accepted_bytes = _lines([value.as_dict() for value in accepted])
        rejected_bytes = _lines([value.as_dict() for value in rejected])
        content_sha256 = hashlib.sha256(
            accepted_bytes + b"\x00" + rejected_bytes
        ).hexdigest()
        extract_date = end_cursor.changed_at.date().isoformat()
        source_root = self._root / f"source={source_system}"
        final = (
            source_root
            / f"extract_date={extract_date}"
            / f"batch_id={batch_id}"
        )
        manifest = {
            "manifest_version": 1,
            "batch_id": batch_id,
            "source_system": source_system,
            "schema_version": schema_version,
            "start_cursor": start_cursor.as_dict(),
            "end_cursor": end_cursor.as_dict(),
            "accepted_count": len(accepted),
            "rejected_count": len(rejected),
            "content_sha256": content_sha256,
        }
        if source_root.exists():
            for other_path in source_root.glob("extract_date=*/batch_id=*/manifest.json"):
                if other_path.parent == final:
                    continue
                try:
                    other = json.loads(other_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise LandingIntegrityError(
                        f"existing batch manifest is unreadable: {other_path}"
                    ) from exc
                if (
                    other.get("schema_version") == schema_version
                    and other.get("start_cursor") == start_cursor.as_dict()
                ):
                    raise LandingIntegrityError(
                        "competing immutable batch already claims start cursor "
                        f"{start_cursor.as_dict()}: {other_path.parent}"
                    )
        if final.exists():
            existing_path = final / "manifest.json"
            try:
                entries = {item.name: item for item in final.iterdir()}
                expected_entries = {"accepted.jsonl", "rejected.jsonl", "manifest.json"}
                if set(entries) != expected_entries or not all(
                    item.is_file() for item in entries.values()
                ):
                    raise LandingIntegrityError(
                        f"existing batch has unexpected or missing files: {final}"
                    )
                existing = json.loads(existing_path.read_text(encoding="utf-8"))
                existing_accepted = (final / "accepted.jsonl").read_bytes()
                existing_rejected = (final / "rejected.jsonl").read_bytes()
            except (OSError, json.JSONDecodeError) as exc:
                raise LandingIntegrityError(
                    f"existing batch is unreadable: {final}"
                ) from exc
            existing_content_sha256 = hashlib.sha256(
                existing_accepted + b"\x00" + existing_rejected
            ).hexdigest()
            if (
                existing != manifest
                or existing_content_sha256 != content_sha256
                or existing.get("content_sha256") != existing_content_sha256
            ):
                raise LandingIntegrityError(
                    f"immutable batch collision at {final}; landed or source data may have changed"
                )
            return PublishReceipt(
                batch_id=batch_id,
                location=str(final),
                content_sha256=content_sha256,
                accepted_count=len(accepted),
                rejected_count=len(rejected),
            )

        final.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".batch-", dir=final.parent))
        try:
            (temporary / "accepted.jsonl").write_bytes(accepted_bytes)
            (temporary / "rejected.jsonl").write_bytes(rejected_bytes)
            (temporary / "manifest.json").write_text(
                canonical_json(manifest) + "\n", encoding="utf-8"
            )
            temporary.rename(final)
        except FileExistsError:
            if final.exists():
                shutil.rmtree(temporary)
                return self.publish(
                    source_system=source_system,
                    schema_version=schema_version,
                    batch_id=batch_id,
                    start_cursor=start_cursor,
                    end_cursor=end_cursor,
                    accepted=accepted,
                    rejected=rejected,
                )
            raise
        except Exception:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
        return PublishReceipt(
            batch_id=batch_id,
            location=str(final),
            content_sha256=content_sha256,
            accepted_count=len(accepted),
            rejected_count=len(rejected),
        )


class FileCheckpointStore:
    """Atomic single-runner checkpoint store for local use.

    A bank deployment must replace this with a durable store that provides a lease
    and compare-and-set through an ETag or equivalent concurrency token.
    """

    def __init__(self, path: str | Path):
        self._path = Path(path)

    def load(self, initial_cursor: KeysetCursor) -> VersionedCheckpoint:
        if not self._path.exists():
            return VersionedCheckpoint(version=0, cursor=initial_cursor)
        try:
            document = json.loads(self._path.read_text(encoding="utf-8"))
            return VersionedCheckpoint(
                version=int(document["version"]),
                cursor=KeysetCursor.from_dict(document["cursor"]),
                last_batch_id=document.get("last_batch_id"),
                last_content_sha256=document.get("last_content_sha256"),
            )
        except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise CheckpointConflictError(f"checkpoint is unreadable: {self._path}") from exc

    def compare_and_set(
        self, expected_version: int, checkpoint: VersionedCheckpoint
    ) -> None:
        current = self.load(checkpoint.cursor)
        if current.version != expected_version:
            raise CheckpointConflictError(
                f"checkpoint version changed: expected {expected_version}, "
                f"found {current.version}"
            )
        if checkpoint.version != expected_version + 1:
            raise CheckpointConflictError("new checkpoint version must increment by one")
        document = {
            "version": checkpoint.version,
            "cursor": checkpoint.cursor.as_dict(),
            "last_batch_id": checkpoint.last_batch_id,
            "last_content_sha256": checkpoint.last_content_sha256,
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{self._path.name}.", dir=self._path.parent
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(canonical_json(document) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self._path)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
