"""Universal Hive Parquet Lake converter for pncp-fetcher.

O Parquet é tipado (``quantilica.schema_version`` 2). Cada dataset tem um contrato
de colunas, empacotado como ``contratos/<dataset_id>.columns.toml`` e lido por
:func:`contrato`: ele dá o nome da coluna no lake, casa o nome com o cabeçalho do
CSV (``nome_na_fonte``) e diz como cada coluna é lida (datas, números com vírgula
decimal, indicadores ``Sim``/``Não``). O CSV é lido como texto e o contrato converte;
uma coluna do CSV que o contrato não declara é erro, e o valor que não converte
derruba o arquivo acima da tolerância do contrato (abaixo, vira nulo e fica contado
no rodapé do Parquet).

``principal`` é o dataset de exemplo do molde: troque-o pelos datasets da fonte
(um ``DatasetSpec`` em ``SPECS`` e um contrato por dataset). O conversor é o
``SpecLakeConverter`` do ``quantilica-analytics``; só escreva um conversor próprio se
o bruto não couber numa ``DatasetSpec``.
"""

from __future__ import annotations

import re
from functools import partial
from pathlib import Path

try:
    from quantilica.analytics.lake import DatasetSpec, SpecLakeConverter
    from quantilica.analytics.lake_comum import load_packaged_contract
    from quantilica.analytics.schema import DataContract
    from quantilica.core.lake import file_key
except ImportError as exc:
    raise ImportError(
        "pncp_fetcher.lake requer o extra 'analysis': "
        "uv add 'pncp-fetcher[analysis]' "
        "--index https://index.quantilica.com/simple/"
    ) from exc

from pncp_fetcher import __version__

__all__ = ["SOURCE_ID", "SPECS", "contrato", "converter"]

SOURCE_ID = "pncp"

CONTRACTS_PACKAGE = "pncp_fetcher"

_ANO_NO_NOME = re.compile(r"_(\d{4})$")


def contrato(dataset_id: str) -> DataContract:
    """Contrato de colunas empacotado de ``dataset_id`` (em cache).

    O contrato é ``contratos/<dataset_id>.columns.toml`` dentro do pacote.

    Raises:
        FileNotFoundError: O dataset não tem contrato empacotado.
        ContratoInvalido: O contrato quebra as regras de um contrato tipado.
    """
    return load_packaged_contract(CONTRACTS_PACKAGE, dataset_id)


def ano_do_nome(path: Path) -> dict[str, str | int | None]:
    """``ano`` de um arquivo por ano (``principal_2026@20261201.csv``)."""
    achado = _ANO_NO_NOME.search(file_key(path))
    if achado is None:
        raise ValueError(f"ano ausente no nome do arquivo bruto: {path.name}")
    return {"ano": int(achado[1])}


SPECS: dict[str, DatasetSpec] = {
    "principal": DatasetSpec(
        "principal",
        ("ano",),
        ano_do_nome,
        encoding="utf-8",
        separator=";",
        decimal_comma=True,
        contract=partial(contrato, "principal"),
    ),
}

converter = SpecLakeConverter(SOURCE_ID, SPECS, version=__version__)
