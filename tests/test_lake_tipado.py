"""Parquet tipado do lake: contrato de colunas, tipos, rodapé, valores e falhas."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("quantilica.analytics.lake")

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from fake_pncp import contratacao  # noqa: E402
from fake_pncp import contrato as contrato_fake
from quantilica.analytics.lake import ConvertResult, check_dataset  # noqa: E402
from quantilica.analytics.lake_nomes import (  # noqa: E402
    nome_conforma,
    tipo_logico_de_arrow,
    tipos_logicos_esperados,
)
from quantilica.analytics.schema import DataContract  # noqa: E402
from quantilica.core import docs  # noqa: E402

from pncp_fetcher.lake import DATASETS, SOURCE_ID, contrato, converter  # noqa: E402

# Tipo do contrato -> tipo Arrow que o conversor grava.
ARROW = {
    "string": "string",
    "int32": "int32",
    "date": "date32[day]",
    "timestamp": "timestamp[us]",
    "bool": "bool",
    "decimal(20,4)": "decimal128(20, 4)",
}

Escrever = Callable[..., Path]


def _parquets(lake: Path, dataset_id: str) -> list[Path]:
    return sorted((lake / SOURCE_ID / dataset_id).rglob("*.parquet"))


def _converter(
    tmp_path: Path,
    escrever: Escrever,
    dataset: str,
    registros: list[dict[str, Any]],
    dia: str = "2026-12-23",
) -> tuple[ConvertResult, Path]:
    lake = tmp_path / "lake"
    raiz = escrever(dataset, dia, registros)
    return converter.convert(raiz, lake, datasets=[dataset]), lake


def _linhas(lake: Path, dataset: str) -> list[dict[str, object]]:
    [parquet] = _parquets(lake, dataset)
    return pq.read_table(parquet, partitioning=None).to_pylist()


# --- contratos empacotados ------------------------------------------------------------


def test_um_contrato_por_dataset() -> None:
    pasta = resources.files("pncp_fetcher") / "contratos"
    nomes = {
        item.name.removesuffix(".columns.toml")
        for item in pasta.iterdir()
        if item.name.endswith(".columns.toml")
    }
    assert nomes == set(DATASETS)  # sem contrato órfão nem dataset sem contrato


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_contrato_empacotado_e_achado_por_importlib_resources(dataset_id: str) -> None:
    raiz = resources.files("pncp_fetcher")
    assert (raiz / "contratos" / f"{dataset_id}.columns.toml").is_file()

    c = contrato(dataset_id)

    assert isinstance(c, DataContract)
    assert c.dataset_id == dataset_id
    assert c.version == 2
    assert c.conformado
    assert c.colunas_extras == "erro"
    assert contrato(dataset_id) is c  # em cache


def test_contrato_ausente_e_erro() -> None:
    with pytest.raises(FileNotFoundError, match="nao-existe"):
        contrato("nao-existe")


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_definicao_nomes_e_descricoes(dataset_id: str) -> None:
    c = contrato(dataset_id)

    c.check_definition()
    for f in c.fields:
        assert f.description, f"{dataset_id}.{f.name} sem descricao"
        assert f.description.rstrip().endswith("."), f"{dataset_id}.{f.name}"
        assert f.nome_na_fonte, f"{dataset_id}.{f.name} sem nome_na_fonte"
        assert nome_conforma(f.name), f"{dataset_id}.{f.name} fora do padrão"
        assert f.tipo in ARROW, f"{dataset_id}.{f.name}: {f.tipo}"
        if f.tipo == "int32" or f.tipo.startswith("decimal"):
            assert f.unidade, f"{dataset_id}.{f.name} sem unidade"


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_contrato_sobrevive_a_ida_e_volta_pelo_toml(dataset_id: str) -> None:
    c = contrato(dataset_id)

    de_novo = DataContract.from_toml(c.to_toml())

    assert de_novo.sha256() == c.sha256()
    assert [f.name for f in de_novo.fields] == [f.name for f in c.fields]


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_valores_em_reais_sao_decimais_com_quatro_casas(dataset_id: str) -> None:
    valores = [f for f in contrato(dataset_id).fields if f.name.startswith("valor_")]

    assert valores and all(
        f.tipo == "decimal(20,4)" and f.unidade == "R$" for f in valores
    )


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_codigos_e_identificadores_sao_texto(dataset_id: str) -> None:
    for f in contrato(dataset_id).fields:
        if f.name.startswith("codigo_") or "cnpj" in f.name.split("_"):
            assert f.tipo == "string", f.name


# --- uma conversão por dataset --------------------------------------------------------

REGISTROS: dict[str, Callable[[], list[dict[str, Any]]]] = {
    "contratacoes": lambda: [contratacao(n) for n in range(1, 5)],
    "contratos": lambda: [
        contrato_fake(1),
        contrato_fake(2),
        contrato_fake(3, pessoa="PF"),
    ],
}


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_dataset_sai_com_os_nomes_e_tipos_do_contrato(
    tmp_path: Path, escrever_janela: Escrever, dataset_id: str
) -> None:
    resultado, lake = _converter(
        tmp_path, escrever_janela, dataset_id, REGISTROS[dataset_id]()
    )

    assert (resultado.converted, resultado.skipped, resultado.errors) == (1, 0, [])
    [parquet] = _parquets(lake, dataset_id)
    assert parquet.parent.relative_to(lake / SOURCE_ID / dataset_id).parts == (
        "ano=2026",
        "mes=12",
    )  # partição do nome do arquivo bruto
    schema = pq.read_schema(parquet)
    assert schema.names == [
        f.name for f in contrato(dataset_id).fields
    ]  # ordem do contrato
    for campo in contrato(dataset_id).fields:
        assert str(schema.field(campo.name).type) == ARROW[campo.tipo], campo.name
    for f in schema:
        assert not pa.types.is_large_string(f.type), f.name
        assert not pa.types.is_null(f.type), f.name
        assert not pa.types.is_dictionary(f.type), f.name
        esperado = tipos_logicos_esperados(f.name)
        if esperado is not None:
            assert tipo_logico_de_arrow(str(f.type)) in esperado, f.name
    assert check_dataset(lake / SOURCE_ID / dataset_id) == []


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_rodape_registra_esquema_contrato_e_conversor(
    tmp_path: Path, escrever_janela: Escrever, dataset_id: str
) -> None:
    _, lake = _converter(tmp_path, escrever_janela, dataset_id, REGISTROS[dataset_id]())

    [parquet] = _parquets(lake, dataset_id)
    meta = {
        k.decode(): v.decode()
        for k, v in (pq.read_schema(parquet).metadata or {}).items()
    }
    assert meta["quantilica.schema_version"] == "2"
    assert meta["quantilica.contract.version"] == "2"
    assert meta["quantilica.contract.id"] == dataset_id
    assert meta["quantilica.contract.sha256"] == contrato(dataset_id).sha256()
    assert meta["quantilica.source_id"] == SOURCE_ID
    assert "pncp-fetcher" in meta["quantilica.converter"]
    assert not json.loads(meta.get("quantilica.cast_nulls", "{}"))
    descritor = json.loads(
        (lake / SOURCE_ID / dataset_id / "_dataset.json").read_text()
    )
    assert descritor["schema_version"] == 2
    assert descritor["dataset_id"] == dataset_id
    assert descritor["partition_keys"] == ["ano", "mes"]


@pytest.mark.parametrize("dataset_id", DATASETS)
def test_esquema_de_referencia_da_documentacao_e_o_que_a_conversao_grava(
    tmp_path: Path, escrever_janela: Escrever, dataset_id: str
) -> None:
    """``docs/datasets/<id>.schema.json`` acompanha o contrato e o Parquet."""
    _, lake = _converter(tmp_path, escrever_janela, dataset_id, REGISTROS[dataset_id]())
    pagina = (
        Path(__file__).parents[1] / "docs" / "datasets" / f"{dataset_id}.schema.json"
    )

    gravado = json.loads(pagina.read_text(encoding="utf-8"))
    real = docs.schema_from_lake(lake, SOURCE_ID, dataset_id)

    assert gravado["particoes"] == real["particoes"]
    assert [(c["nome"], c["tipos"]) for c in gravado["colunas"]] == [
        (c["nome"], c["tipos"]) for c in real["colunas"]
    ]


# --- valores --------------------------------------------------------------------------


def test_contratacoes_tipos_e_valores(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    _, lake = _converter(
        tmp_path,
        escrever_janela,
        "contratacoes",
        [
            contratacao(1, valor=74748.13),
            contratacao(2, valor=0.1, situacao=2),
            contratacao(3, valor=30000.0),
        ],
    )

    um, dois, tres = _linhas(lake, "contratacoes")

    assert um["numero_controle_pncp"] == "05550055000199-1-000001/2026"
    assert um["cnpj_orgao"] == "05550055000199"
    assert um["codigo_unidade"] == "000194"  # zeros à esquerda preservados
    assert um["codigo_municipio_ibge"] == "4304606" and um["sigla_uf"] == "RS"
    assert um["codigo_modalidade"] == "6" and um["codigo_situacao_compra"] == "1"
    assert um["valor_total_estimado"] == Decimal("74748.13")  # 74748.1300 na escala
    assert dois["valor_total_estimado"] == Decimal("0.10")
    assert tres["valor_total_estimado"] == Decimal("30000.00")
    assert um["data_hora_atualizacao_global"] == datetime(2026, 12, 23, 8, 0, 1)
    assert um["ano_compra"] == 2026 and um["sequencial_compra"] == 1
    assert um["e_registro_de_precos"] is True and dois["e_registro_de_precos"] is False
    assert um["valor_total_homologado"] is None  # nulo da fonte
    assert um["e_emenda_parlamentar"] is None
    assert um["cnpj_orgao_subrogado"] is None  # objeto nulo: colunas nulas
    # a lista aninhada vira texto JSON; vazia é "[]"
    assert json.loads(str(um["fontes_orcamentarias"]))[0]["nome"] == "Federal"
    assert dois["fontes_orcamentarias"] == "[]"
    assert um["data_hora_encerramento_proposta"] == datetime(2027, 1, 6, 13, 1)
    assert tres["data_hora_encerramento_proposta"] is None  # 3 % 3 == 0


def test_contratos_tipos_e_valores(tmp_path: Path, escrever_janela: Escrever) -> None:
    _, lake = _converter(
        tmp_path,
        escrever_janela,
        "contratos",
        [contrato_fake(1), contrato_fake(2, pessoa="PF")],
    )

    pj, pf = _linhas(lake, "contratos")

    assert pj["numero_controle_pncp"] == "07854402000100-2-000001/2025"
    assert pj["numero_identificacao_fornecedor"] == "00331788007555"
    assert (
        pf["numero_identificacao_fornecedor"] == "09367651591"
    )  # CPF com zero à esquerda
    assert pf["tipo_pessoa_fornecedor"] == "PF"
    assert pj["valor_global"] == Decimal("3180998.00")
    assert pj["data_assinatura"] == date(2025, 12, 23)
    assert pj["data_vigencia_fim"] == date(2027, 8, 23)
    assert pj["numero_retificacao"] == 0 and pj["quantidade_parcelas"] == 1
    assert pj["e_receita"] is False and pj["e_fruto_de_adesao"] is None
    assert pj["codigo_tipo_contrato"] == "1"
    assert pj["codigo_categoria_processo"] == "2"
    assert pj["valor_acumulado"] is None
    assert pj["codigo_tipo_parte_envolvida"] is None  # só 4 em 500 trazem


# --- falhas ---------------------------------------------------------------------------


def test_campo_novo_na_fonte_falha_com_o_nome(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    registros = [{**contrato_fake(1), "campoNovoDaApi": "x"}]

    resultado, lake = _converter(tmp_path, escrever_janela, "contratos", registros)

    assert resultado.converted == 0
    [erro] = resultado.errors
    assert "campoNovoDaApi" in erro and "\n" not in erro
    assert _parquets(lake, "contratos") == []


def test_objeto_aninhado_com_campo_novo_falha_com_o_nome(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    registro = contrato_fake(1)
    registro["orgaoEntidade"] = {**registro["orgaoEntidade"], "novo": "x"}

    resultado, _ = _converter(tmp_path, escrever_janela, "contratos", [registro])

    [erro] = resultado.errors
    assert "orgaoEntidade_novo" in erro


def test_data_invalida_derruba_o_arquivo_com_a_coluna_na_mensagem(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    ruim = [{**contrato_fake(n), "dataAssinatura": "2025-02-31"} for n in range(1, 4)]

    resultado, _ = _converter(tmp_path, escrever_janela, "contratos", ruim)

    assert resultado.converted == 0
    [erro] = resultado.errors
    assert "data_assinatura" in erro and "2025-02-31" in erro


def test_valor_com_tres_e_quatro_casas_converte_sem_perda(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    """A API publica até quatro casas (``142.595`` parece milhar sem o separador)."""
    registros = [
        {**contrato_fake(1), "valorGlobal": 142.595, "valorParcela": 26080.5299},
        {**contrato_fake(2), "valorGlobal": 940.875, "valorParcela": 0.0},
        {**contrato_fake(3), "valorGlobal": 45570667780.911, "valorParcela": 7.0},
    ]

    resultado, lake = _converter(tmp_path, escrever_janela, "contratos", registros)

    assert resultado.errors == []
    um, dois, tres = _linhas(lake, "contratos")
    assert um["valor_global"] == Decimal("142.595")
    assert um["valor_parcela"] == Decimal("26080.5299")
    assert dois["valor_global"] == Decimal("940.875") and dois["valor_parcela"] == 0
    assert tres["valor_global"] == Decimal("45570667780.911")
    [parquet] = _parquets(lake, "contratos")
    meta = pq.read_schema(parquet).metadata
    assert not json.loads(meta.get(b"quantilica.cast_nulls", b"{}"))


def test_valor_com_mais_de_quatro_casas_derruba_o_arquivo(
    tmp_path: Path, escrever_janela: Escrever
) -> None:
    registros = [{**contrato_fake(n), "valorGlobal": 1.123456} for n in range(1, 4)]

    resultado, _ = _converter(tmp_path, escrever_janela, "contratos", registros)

    assert resultado.converted == 0
    assert "valor_global" in resultado.errors[0]
