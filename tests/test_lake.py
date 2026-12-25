"""Tests for pncp-fetcher lake converter."""

from __future__ import annotations

from pathlib import Path

from quantilica.core import identifiers

from pncp_fetcher.catalog import list_datasets
from pncp_fetcher.lake import SOURCE_ID, SPECS, converter


def test_converter_metadata() -> None:
    """Verify converter source_id and dataset list."""
    assert converter.source_id == "pncp" == SOURCE_ID
    assert converter.datasets() == list(SPECS) == ["principal"]


def test_converter_empty_dir(tmp_path: Path) -> None:
    """Test convert with empty input directory."""
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    lake_dir = tmp_path / "lake"
    lake_dir.mkdir()

    res = converter.convert(raw_dir, lake_dir)
    assert res.converted == 0
    assert res.skipped == 0
    assert not res.errors


def test_pastas_do_bruto_e_datasets_do_lake_se_ligam_um_a_um() -> None:
    """Toda pasta que o catálogo baixa tem conversor, e todo conversor, pasta."""
    pastas = {entry["group"] for entry in list_datasets()}
    problemas = identifiers.check_lake_linkage(
        pastas, converter.datasets(), strict=True
    )
    assert problemas == []
