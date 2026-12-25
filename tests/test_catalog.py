"""Catálogo: uma janela diária por dataset, o que o sync baixa e a norma de nomes."""

import datetime as dt
from pathlib import Path

import pytest
from quantilica.core.identifiers import check_dataset_id
from quantilica.core.lake import file_key

from pncp_fetcher.catalog import GROUP_ALIASES, GROUPS, dias, list_datasets
from pncp_fetcher.constants import INICIO
from pncp_fetcher.storage import DataRepository

HOJE = dt.date(2026, 12, 25)


def test_list_datasets_all() -> None:
    datasets = list_datasets(hoje=HOJE)
    assert {e["group"] for e in datasets} == {"contratacoes", "contratos"}
    primeiro = datasets[0]
    assert primeiro["id"] == "contratacoes_2023-01-01"
    assert (primeiro["year"], primeiro["month"], primeiro["day"]) == (2023, 1, 1)
    assert primeiro["ext"] == "jsonl.gz"


def test_cada_dia_do_inicio_a_ontem_aparece_uma_vez_por_dataset() -> None:
    for grupo in GROUPS:
        entradas = list_datasets(grupo, hoje=HOJE)
        assert len(entradas) == (dt.date(2026, 12, 24) - INICIO).days + 1
        assert len({e["id"] for e in entradas}) == len(entradas)
        assert entradas[-1]["id"] == f"{grupo}_2026-12-24"  # hoje (aberto) não entra


def test_so_os_ultimos_dias_sao_baixados_pelo_sync(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PNCP_JANELA_DIAS", raising=False)
    entradas = list_datasets("contratos", hoje=HOJE)

    baixa = [e["id"] for e in entradas if e["download"]]

    assert baixa == [f"contratos_2026-12-{d}" for d in range(18, 25)]  # 7 dias
    resto = [e for e in entradas if not e["download"]]
    assert resto and all("backfill" in e["download_note"] for e in resto)


def test_janela_do_sync_e_configuravel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PNCP_JANELA_DIAS", "2")

    baixa = [e["id"] for e in list_datasets("contratos", hoje=HOJE) if e["download"]]

    assert baixa == ["contratos_2026-12-23", "contratos_2026-12-24"]


def test_virada_de_ano_nao_deixa_dia_de_fora(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PNCP_JANELA_DIAS", "3")
    entradas = list_datasets("contratacoes", hoje=dt.date(2027, 1, 2))

    ids = [e["id"] for e in entradas if e["download"]]

    assert ids == [
        "contratacoes_2026-12-30",
        "contratacoes_2026-12-31",
        "contratacoes_2027-01-01",
    ]
    ano_novo = next(e for e in entradas if e["id"] == "contratacoes_2027-01-01")
    assert (ano_novo["year"], ano_novo["month"], ano_novo["day"]) == (2027, 1, 1)


def test_virada_de_mes_e_ano_bissexto() -> None:
    marco = dias(dt.date(2028, 2, 28), dt.date(2028, 3, 1))

    assert [d.isoformat() for d in marco] == ["2028-02-28", "2028-02-29", "2028-03-01"]
    ids = [e["id"] for e in list_datasets("contratos", hoje=dt.date(2028, 3, 2))]
    assert "contratos_2028-02-29" in ids and "contratos_2028-03-01" in ids


def test_dia_de_hoje_nao_esta_no_catalogo() -> None:
    ids = {e["id"] for e in list_datasets("contratos", hoje=HOJE)}

    assert "contratos_2026-12-25" not in ids and "contratos_2026-12-24" in ids


def test_list_datasets_by_group() -> None:
    for group in GROUPS:
        assert list_datasets(group, hoje=HOJE)
    for alias in GROUP_ALIASES:
        assert list_datasets(alias, hoje=HOJE)
    with pytest.raises(ValueError, match="Grupo desconhecido"):
        list_datasets("grupo_inexistente_xyz")


def test_grupos_sao_ids_de_dataset_validos() -> None:
    """O group é o dataset_id: kebab-case, sem período, sem repetir a fonte."""
    for group in GROUPS:
        assert check_dataset_id(group, source_id="pncp") == []


def test_arquivo_bruto_segue_a_norma(tmp_path: Path) -> None:
    """Pasta = group, prefixo do arquivo = pasta e id da entrada = nome sem carimbo."""
    repo = DataRepository(tmp_path)
    entries = list_datasets(hoje=HOJE)
    assert entries, "o catálogo não tem entradas: o teste ficaria vazio"
    for entry in entries:
        path = repo.path_for_entry(entry, last_modified=HOJE)
        folder = path.relative_to(tmp_path).parts[0]
        assert folder == entry["group"]
        assert path.name == f"{entry['id']}@20261225.jsonl.gz"
        assert path.name.startswith(f"{folder}_")
        assert file_key(path.name) == entry["id"]


def test_repositorio_herda_a_convencao_do_core() -> None:
    """O DataRepository não reimplementa o caminho: herda do core."""
    from quantilica.core.storage import ConventionalDataRepository

    assert issubclass(DataRepository, ConventionalDataRepository)
    assert "path_for_entry" not in vars(DataRepository)
