"""Parquet tipado do lake: contrato de colunas, tipos, rodapé e falhas de cast."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from importlib import resources
from pathlib import Path

import pytest

pytest.importorskip("quantilica.analytics.lake")

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from quantilica.analytics.lake import ConvertResult, check_dataset  # noqa: E402
from quantilica.analytics.lake_nomes import (  # noqa: E402
    nome_conforma,
    tipo_logico_de_arrow,
    tipos_logicos_esperados,
)
from quantilica.analytics.schema import DataContract  # noqa: E402
from quantilica.core import docs  # noqa: E402

from pncp_fetcher.lake import SOURCE_ID, SPECS, contrato, converter  # noqa: E402

DATASETS = list(SPECS)

# Tipo do contrato -> tipo Arrow que o conversor grava. Acrescente os que o contrato
# da fonte passar a usar (int64, float64, timestamp...).
ARROW = {
    "string": "string",
    "int32": "int32",
    "date": "date32[day]",
    "bool": "bool",
    "decimal(18,2)": "decimal128(18, 2)",
}

BrutoEscrito = Callable[..., Path]


def _parquets(lake: Path, dataset_id: str) -> list[Path]:
    return sorted((lake / SOURCE_ID / dataset_id).rglob("*.parquet"))


def _converter(
    tmp_path: Path, escrever: BrutoEscrito, csv: bytes
) -> tuple[ConvertResult, Path]:
    lake = tmp_path / "lake"
    resultado = converter.convert(escrever(csv), lake, datasets=["principal"])
    return resultado, lake


def _linhas(lake: Path) -> list[dict[str, object]]:
    [parquet] = _parquets(lake, "principal")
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
    recurso = raiz / "contratos" / f"{dataset_id}.columns.toml"
    assert recurso.is_file()

    c = contrato(dataset_id)

    assert isinstance(c, DataContract)
    assert c.dataset_id == dataset_id
    assert c.version == 2
    assert c.conformado
    assert c.colunas_extras == "erro"
    assert contrato(dataset_id) is c  # em cache
    assert SPECS[dataset_id].resolved_contract() is c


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


# --- uma conversão por dataset --------------------------------------------------------


def test_dataset_sai_com_os_nomes_e_tipos_do_contrato(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    resultado, lake = _converter(tmp_path, escrever_bruto, csv_principal)

    assert (resultado.converted, resultado.skipped, resultado.errors) == (1, 0, [])
    [parquet] = _parquets(lake, "principal")
    assert parquet.parent.name == "ano=2026"  # partição do nome do arquivo bruto
    schema = pq.read_schema(parquet)
    particoes = set(SPECS["principal"].partition_keys)
    campos = [f for f in contrato("principal").fields if f.name not in particoes]
    assert schema.names == [f.name for f in campos]  # ordem do contrato
    for campo in campos:
        assert str(schema.field(campo.name).type) == ARROW[campo.tipo], campo.name
    for f in schema:
        assert not pa.types.is_large_string(f.type), f.name
        assert not pa.types.is_null(f.type), f.name
        assert not pa.types.is_dictionary(f.type), f.name
        esperado = tipos_logicos_esperados(f.name)
        if esperado is not None:
            assert tipo_logico_de_arrow(str(f.type)) in esperado, f.name
    assert check_dataset(lake / SOURCE_ID / "principal") == []


def test_rodape_registra_esquema_contrato_e_conversor(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    _, lake = _converter(tmp_path, escrever_bruto, csv_principal)

    [parquet] = _parquets(lake, "principal")
    meta = {
        k.decode(): v.decode()
        for k, v in (pq.read_schema(parquet).metadata or {}).items()
    }
    assert meta["quantilica.schema_version"] == "2"
    assert meta["quantilica.contract.version"] == "2"
    assert meta["quantilica.contract.id"] == "principal"
    assert meta["quantilica.contract.sha256"] == contrato("principal").sha256()
    assert meta["quantilica.source_id"] == SOURCE_ID
    assert "pncp-fetcher" in meta["quantilica.converter"]
    assert not json.loads(meta.get("quantilica.cast_nulls", "{}"))
    descritor = json.loads(
        (lake / SOURCE_ID / "principal" / "_dataset.json").read_text()
    )
    assert descritor["schema_version"] == 2
    assert descritor["contract_version"] == 2
    assert descritor["dataset_id"] == "principal"


def test_cabecalho_com_outra_caixa_e_sem_acento_ainda_casa(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    cabecalho, resto = csv_principal.decode("utf-8").split("\n", 1)
    outro = (cabecalho.upper() + "\n" + resto).encode("utf-8")

    resultado, lake = _converter(tmp_path, escrever_bruto, outro)

    assert resultado.errors == []
    [parquet] = _parquets(lake, "principal")
    assert pq.read_schema(parquet).names == [
        f.name for f in contrato("principal").fields
    ]


def test_esquema_de_referencia_da_documentacao_e_o_que_a_conversao_grava(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    """``docs/datasets/principal.schema.json`` acompanha o contrato e o Parquet."""
    _, lake = _converter(tmp_path, escrever_bruto, csv_principal)
    pagina = Path(__file__).parents[1] / "docs" / "datasets" / "principal.schema.json"

    gravado = json.loads(pagina.read_text(encoding="utf-8"))
    real = docs.schema_from_lake(lake, SOURCE_ID, "principal")

    assert gravado["particoes"] == real["particoes"]
    assert [(c["nome"], c["tipos"]) for c in gravado["colunas"]] == [
        (c["nome"], c["tipos"]) for c in real["colunas"]
    ]


# --- valores --------------------------------------------------------------------------


def test_tipos_e_valores(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    _, lake = _converter(tmp_path, escrever_bruto, csv_principal)

    primeira, segunda, terceira = _linhas(lake)

    # Código com zeros à esquerda continua texto.
    assert primeira["codigo_item"] == "00123"
    assert primeira["data_registro"] == date(2026, 1, 31)
    assert primeira["valor_item"] == Decimal("1234.56")
    assert primeira["quantidade_item"] == 10
    assert (primeira["e_ativo"], segunda["e_ativo"]) == (True, False)
    assert segunda["quantidade_item"] == 0
    assert terceira["valor_item"] is None  # vazio na fonte vira nulo


# --- falhas ---------------------------------------------------------------------------


def test_coluna_extra_da_fonte_falha_com_o_nome(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    linhas = csv_principal.decode("utf-8").rstrip("\n").split("\n")
    extra = "\n".join([linhas[0] + ";ColunaNova", *(f"{ln};x" for ln in linhas[1:])])

    resultado, lake = _converter(tmp_path, escrever_bruto, (extra + "\n").encode())

    assert resultado.converted == 0
    assert len(resultado.errors) == 1
    assert "ColunaNova" in resultado.errors[0]
    assert _parquets(lake, "principal") == []


def test_data_invalida_derruba_o_arquivo_com_a_coluna_na_mensagem(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    ruim = csv_principal.decode("utf-8").replace("31/01/2026", "31/02/2026")

    resultado, _ = _converter(tmp_path, escrever_bruto, ruim.encode("utf-8"))

    assert resultado.converted == 0
    [erro] = resultado.errors
    assert "\n" not in erro
    assert "data_registro" in erro and "31/02/2026" in erro


def test_reconverter_pula_o_que_o_lake_ja_tem(
    tmp_path: Path, escrever_bruto: BrutoEscrito, csv_principal: bytes
) -> None:
    raiz = escrever_bruto(csv_principal)
    lake = tmp_path / "lake"

    primeira = converter.convert(raiz, lake, datasets=["principal"])
    segunda = converter.convert(raiz, lake, datasets=["principal"])

    assert (primeira.converted, primeira.skipped) == (1, 0)
    assert (segunda.converted, segunda.skipped) == (0, 1)
