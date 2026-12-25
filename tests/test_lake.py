"""Conversor do lake: partição do arquivo, versão vigente, repetição entre janelas."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from fake_pncp import contratacao, contrato
from quantilica.core import identifiers

from pncp_fetcher.catalog import list_datasets
from pncp_fetcher.lake import (
    DATASETS,
    SOURCE_ID,
    achatar,
    converter,
    particoes_do_nome,
    texto_do_valor,
)

Escrever = Callable[..., Path]


def _parquets(lake: Path, dataset: str) -> list[Path]:
    return sorted((lake / SOURCE_ID / dataset).rglob("*.parquet"))


def _tabela(lake: Path, dataset: str) -> list[dict[str, Any]]:
    linhas: list[dict[str, Any]] = []
    for p in _parquets(lake, dataset):
        linhas.extend(pq.read_table(p, partitioning=None).to_pylist())
    return linhas


def test_converter_metadata() -> None:
    """Verify converter source_id and dataset list."""
    assert converter.source_id == "pncp" == SOURCE_ID
    assert converter.datasets() == list(DATASETS) == ["contratacoes", "contratos"]


def test_converter_empty_dir(tmp_path: Path) -> None:
    """Test convert with empty input directory."""
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    res = converter.convert(raw_dir, tmp_path / "lake")
    assert (res.converted, res.skipped, res.errors) == (0, 0, [])


def test_dir_inexistente_e_erro(tmp_path: Path) -> None:
    assert converter.convert(tmp_path / "nada", tmp_path / "lake").errors


def test_dataset_desconhecido_e_erro(tmp_path: Path) -> None:
    (tmp_path / "raw").mkdir()
    res = converter.convert(tmp_path / "raw", tmp_path / "lake", datasets=["atas"])
    assert res.errors == ["dataset desconhecido: atas"]


def test_pastas_do_bruto_e_datasets_do_lake_se_ligam_um_a_um() -> None:
    """Toda pasta que o catálogo baixa tem conversor, e todo conversor, pasta."""
    pastas = {entry["group"] for entry in list_datasets()}
    problemas = identifiers.check_lake_linkage(
        pastas, converter.datasets(), strict=True
    )
    assert problemas == []


def test_particao_vem_do_nome_do_arquivo_e_nao_das_linhas(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    # janela de 31/01/2027, com registros publicados em 2026: a partição é a do arquivo
    registro = contrato(1, "2027-01-31", atualizacao="2027-01-31T10:00:00")
    raiz = escrever_janela("contratos", "2027-01-31", [registro])

    converter.convert(raiz, tmp_path / "lake")

    [parquet] = _parquets(tmp_path / "lake", "contratos")
    assert parquet.parent.relative_to(tmp_path / "lake").parts[-2:] == (
        "ano=2027",
        "mes=01",
    )
    assert particoes_do_nome(parquet) == {"ano": 2027, "mes": "01"}


def test_virada_de_ano_vira_particoes_diferentes(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    raiz = escrever_janela("contratos", "2026-12-31", [contrato(1, "2026-12-31")])
    escrever_janela("contratos", "2027-01-01", [contrato(2, "2027-01-01")], raiz=raiz)

    res = converter.convert(raiz, tmp_path / "lake")

    assert (res.converted, res.errors) == (2, [])
    particoes = sorted(
        p.parent.relative_to(tmp_path / "lake" / "pncp" / "contratos").as_posix()
        for p in _parquets(tmp_path / "lake", "contratos")
    )
    assert particoes == ["ano=2026/mes=12", "ano=2027/mes=01"]


def test_so_a_versao_vigente_da_janela_vira_parquet(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    v1 = [contrato(1, "2026-12-23"), contrato(2, "2026-12-23")]
    raiz = escrever_janela("contratos", "2026-12-23", v1, coleta="20261224")
    # D+2: o contrato 2 mudou de janela e saiu desta; o 1 foi atualizado
    v2 = [contrato(1, "2026-12-23", valor=7.0)]
    escrever_janela("contratos", "2026-12-23", v2, coleta="20261225", raiz=raiz)

    res = converter.convert(raiz, tmp_path / "lake")

    assert (res.converted, res.errors) == (1, [])
    [linha] = _tabela(tmp_path / "lake", "contratos")
    assert str(linha["valor_global"]) == "7.0000"
    planos = {p.path.name: p for p in converter.inventory(raiz)}
    assert planos["contratos_2026-12-23@20261224.jsonl.gz"].skip_reason == "superado"
    assert planos["contratos_2026-12-23@20261225.jsonl.gz"].dataset == "contratos"


def test_versao_nova_substitui_o_parquet_da_janela(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    raiz = escrever_janela("contratos", "2026-12-23", [contrato(1, "2026-12-23")])
    converter.convert(raiz, tmp_path / "lake")
    escrever_janela(
        "contratos",
        "2026-12-23",
        [contrato(1, "2026-12-23"), contrato(2, "2026-12-23")],
        coleta="20261226",
        raiz=raiz,
    )

    res = converter.convert(raiz, tmp_path / "lake")

    assert res.converted == 1
    assert len(_parquets(tmp_path / "lake", "contratos")) == 1  # um Parquet por janela
    assert len(_tabela(tmp_path / "lake", "contratos")) == 2


def test_registro_atualizado_aparece_em_duas_janelas_e_a_vigente_e_a_mais_nova(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    """A política do lake: uma linha por janela; a vigente é a de maior atualização."""
    antiga = contrato(1, "2026-12-23", atualizacao="2026-12-23T10:00:00", valor=100.0)
    nova = contrato(1, "2026-12-24", atualizacao="2026-12-24T09:00:00", valor=250.0)
    raiz = escrever_janela(
        "contratos", "2026-12-23", [antiga, contrato(2, "2026-12-23")]
    )
    escrever_janela("contratos", "2026-12-24", [nova], raiz=raiz)

    converter.convert(raiz, tmp_path / "lake")

    linhas = _tabela(tmp_path / "lake", "contratos")
    assert len(linhas) == 3  # o contrato 1 em duas janelas
    do_um = [x for x in linhas if x["sequencial_contrato"] == 1]
    vigente = max(do_um, key=lambda x: x["data_hora_atualizacao_global"])
    assert str(vigente["valor_global"]) == "250.0000"
    # dentro de cada janela a chave é única
    for p in _parquets(tmp_path / "lake", "contratos"):
        chaves = pq.read_table(p, partitioning=None)["numero_controle_pncp"].to_pylist()
        assert len(chaves) == len(set(chaves))


def test_segunda_conversao_pula_o_que_o_lake_ja_tem(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    raiz = escrever_janela("contratacoes", "2026-12-23", [contratacao(1)])
    lake = tmp_path / "lake"

    primeira = converter.convert(raiz, lake)
    segunda = converter.convert(raiz, lake)

    assert (primeira.converted, primeira.skipped) == (1, 0)
    assert (segunda.converted, segunda.skipped) == (0, 1)


def test_janela_sem_registro_nao_gera_parquet(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    raiz = escrever_janela("contratos", "2026-12-24", [])

    res = converter.convert(raiz, tmp_path / "lake")

    assert (res.converted, res.skipped, res.errors) == (0, 1, [])
    assert _parquets(tmp_path / "lake", "contratos") == []


def test_inventario_ignora_checkpoint_e_manifestos(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    raiz = escrever_janela("contratos", "2026-12-23", [contrato(1)])
    (raiz / ".coleta" / "contratos_2026-12-24").mkdir(parents=True)
    (raiz / ".coleta" / "contratos_2026-12-24" / "m00-p00001.json").write_text("{}")
    (raiz / "contratos" / "leiame.txt").write_text("x")

    nomes = {p.path.name: p for p in converter.inventory(raiz)}

    assert "m00-p00001.json" not in nomes  # checkpoint não é dado
    assert not any(n.endswith(".manifest.json") for n in nomes)
    assert nomes["leiame.txt"].skip_reason == "nao_tabular"
    assert converter.inventory(tmp_path / "nada") == []


def test_achatar_objetos_listas_e_nulos() -> None:
    plano = achatar(contratacao(1), "contratacoes")

    assert plano["orgaoEntidade_cnpj"] == "05550055000199"
    assert plano["unidadeOrgao_ufSigla"] == "RS"
    assert plano["amparoLegal_codigo"] == "1"
    assert "orgaoSubRogado" not in plano  # objeto nulo não deixa coluna
    assert plano["fontesOrcamentarias"].startswith('[{"codigo":4')
    assert plano["srp"] == "true" and plano["informacaoComplementar"] is None
    assert plano["situacaoCompraId"] == "1"


def test_texto_do_valor() -> None:
    assert texto_do_valor(74748.13) == "74748.13"
    assert texto_do_valor(3180998.0) == "3180998.0"
    assert texto_do_valor(1e-05) == "0.00001"  # sem expoente
    assert texto_do_valor(1e20) == "100000000000000000000"
    assert texto_do_valor(True) == "true" and texto_do_valor(None) is None
    assert texto_do_valor(7) == "7" and texto_do_valor("0007") == "0007"
