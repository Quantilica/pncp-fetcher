"""Typer plugin for quantilica-cli integration."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from quantilica.cli.sdk import FetcherApp, make_resolve_groups
from quantilica.core.lazy_convert import lazy_lake_convert
from quantilica.core.registry import FetcherInfo
from quantilica.core.sync import FreshnessPolicy

from .catalog import GROUP_ALIASES, GROUPS, list_datasets
from .storage import DataRepository

resolve_groups = make_resolve_groups(
    GROUPS, {alias: [canon] for alias, canon in GROUP_ALIASES.items()}
)


def path_builder(
    output_dir: Path, entry: dict[str, Any], last_modified: dt.date | None
) -> Path:
    """Build local storage path for a dataset entry."""
    return DataRepository(output_dir).path_for_entry(entry, last_modified=last_modified)


fetcher = FetcherApp(
    name="pncp",
    help=(
        "Coletor e conversor Lake Hive dos dados abertos do PNCP "
        "(Portal Nacional de Contratações Públicas): contratações e "
        "contratos"
    ),
    info=FetcherInfo(
        id="pncp",
        nome="Portal Nacional de Contratações Públicas",
        orgao=(
            "Ministério da Gestão e da Inovação em Serviços Públicos "
            "(MGI), Portal Nacional de Contratações Públicas (PNCP)"
        ),
        licenca=(
            "Sem licença declarada; dados públicos pela Lei 12.527/2011 "
            "(LAI) e Decreto 8.777/2016"
        ),
        homepage="https://pncp.gov.br/",
        cadencia="daily",
        dominio="fiscal",
    ),
    groups_dict=GROUPS,
    aliases_dict={alias: [canon] for alias, canon in GROUP_ALIASES.items()},
    list_datasets=list_datasets,
    path_builder=path_builder,
    # A política de frescor é da fonte, não do molde. HEAD_OR_MANIFEST serve ao
    # servidor estático que responde HEAD com Last-Modified, ETag ou Content-Length;
    # HEAD_FALLBACK_GET, ao que rejeita HEAD mas aceita Range; REMOTE_ONLY, ao gerador
    # dinâmico (norma de CLI, seção 16.1). Confira com a fonte real e troque se preciso.
    freshness_policy=FreshnessPolicy.HEAD_OR_MANIFEST,
    # Um grupo que por desenho pode vir vazio (só de catálogo, sem arquivo a baixar) se
    # declara com expected_empty_groups=("<grupo>",); sem isso, grupo vazio é erro.
    # Sem default_output: a saída padrão (/data/<id>) é a do SDK.
)


convert = lazy_lake_convert(
    "pncp_fetcher",
    install_name="pncp",
    doc="Converte o bruto de pncp para o lake Hive (Parquet).",
)


fetcher.command_convert(convert)
fetcher.command_pipeline(convert)


app = fetcher.app
