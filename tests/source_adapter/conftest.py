from __future__ import annotations

from pathlib import Path
import sys

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_ROOT = PROJECT_ROOT / "templates" / "source-adapter"
sys.path.insert(0, str(TEMPLATE_ROOT / "src"))

from transaction_source_adapter import SourceManifest, load_manifest  # noqa: E402


@pytest.fixture
def manifest_path() -> Path:
    return TEMPLATE_ROOT / "source-manifest.example.json"


@pytest.fixture
def manifest(manifest_path: Path) -> SourceManifest:
    return load_manifest(manifest_path)
