"""Tests for pncp-fetcher catalog."""

from pathlib import Path

import pytest
from quantilica.core.identifiers import check_dataset_id, entry_id
from quantilica.core.lake import file_key
from quantilica.core.storage import ConventionalDataRepository

from pncp_fetcher.catalog import GROUP_ALIASES, GROUPS, list_datasets
from pncp_fetcher.storage import DataRepository


def test_list_datasets_all() -> None:
    """Test listing all datasets."""
    datasets = list_datasets()
    assert isinstance(datasets, list)
    assert datasets[0]["id"] == "principal_2024"


def test_list_datasets_by_group() -> None:
    """Test listing datasets by valid and invalid group."""
    for group in GROUPS:
        entries = list_datasets(group)
        assert isinstance(entries, list)

    for alias in GROUP_ALIASES:
        entries = list_datasets(alias)
        assert isinstance(entries, list)

    with pytest.raises(ValueError, match="Grupo desconhecido"):
        list_datasets("grupo_inexistente_xyz")


def test_grupos_sao_ids_de_dataset_validos() -> None:
    """O group é o dataset_id: kebab-case, sem período, sem repetir a fonte."""
    for group in GROUPS:
        assert check_dataset_id(group, source_id="pncp") == []


def test_arquivo_bruto_segue_a_norma(tmp_path: Path) -> None:
    """Pasta = group, prefixo do arquivo = pasta e id da entrada = nome sem carimbo."""
    repo = DataRepository(tmp_path)
    entries = list_datasets()
    assert entries, "o catálogo não tem entradas: o teste ficaria vazio"
    for entry in entries:
        path = repo.path_for_entry(entry)
        folder = path.relative_to(tmp_path).parts[0]
        assert folder == entry["group"]
        assert path.name.startswith((f"{folder}_", f"{folder}@", f"{folder}."))
        assert file_key(path.name) == entry["id"]


def test_trimestre_sem_zero_a_esquerda(tmp_path: Path) -> None:
    """O token de trimestre é ``AAAA-T3`` (nunca ``T03``) e o id acompanha o nome."""
    repo = DataRepository(tmp_path)
    entry = {"group": "exemplo", "year": 2026, "quarter": 3, "ext": "csv"}
    path = repo.path_for_entry(entry)
    assert path == tmp_path / "exemplo" / "exemplo_2026-T3.csv"
    assert "T03" not in path.name
    assert file_key(path.name) == entry_id("exemplo", "2026-T3")


def test_repositorio_herda_a_convencao_do_core() -> None:
    """O DataRepository não reimplementa o caminho: herda do core."""
    assert issubclass(DataRepository, ConventionalDataRepository)
    assert "path_for_entry" not in vars(DataRepository)
