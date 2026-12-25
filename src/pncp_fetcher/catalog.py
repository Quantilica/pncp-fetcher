"""Catálogo do pncp-fetcher: uma entrada por dia e por dataset.

O PNCP publica, para cada dia, a janela dos registros atualizados nele (endpoints
``/atualizacao``). O catálogo lista todas as janelas desde ``constants.INICIO`` até
ontem; o ``sync`` baixa só as dos últimos ``PNCP_JANELA_DIAS`` dias (7 por padrão),
que são as marcadas com ``download=True``. As anteriores (a carga histórica de 2023 em
diante) aparecem no ``list`` e só saem pelo comando ``backfill``, explícito.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from ._catalog_base import DatasetEntry, GroupInfo, make_entry
from .constants import (
    FAMILIAS,
    INICIO,
    Familia,
    ate_ontem,
    consulta_url_base,
    janela_dias,
)

__all__ = [
    "DatasetEntry",
    "GROUPS",
    "GROUP_ALIASES",
    "GroupInfo",
    "dias",
    "entrada",
    "list_datasets",
]

NOTA_BACKFILL = "carga histórica: só pelo comando backfill"


def dias(inicio: dt.date, fim: dt.date) -> list[dt.date]:
    """Os dias de ``inicio`` a ``fim``, inclusive (vazio se ``fim`` vem antes)."""
    return [inicio + dt.timedelta(days=i) for i in range((fim - inicio).days + 1)]


def entrada(familia: Familia, dia: dt.date, *, baixa: bool) -> DatasetEntry:
    """A entrada da janela do ``dia`` de ``familia``."""
    return make_entry(
        familia.dataset_id,
        name=f"{familia.titulo} atualizados em {dia:%d/%m/%Y}",
        url=consulta_url_base(familia, dia),
        ext="jsonl.gz",
        year=dia.year,
        month=dia.month,
        day=dia.day,
        sem_download=None if baixa else NOTA_BACKFILL,
    )


def _entradas(familia: Familia, hoje: dt.date | None = None) -> list[DatasetEntry]:
    ontem = ate_ontem() if hoje is None else hoje - dt.timedelta(days=1)
    primeiro_do_sync = ontem - dt.timedelta(days=janela_dias() - 1)
    return [
        entrada(familia, dia, baixa=dia >= primeiro_do_sync)
        for dia in dias(INICIO, ontem)
    ]


GROUPS: dict[str, dict[str, Any]] = {
    familia.dataset_id: {
        "name": familia.titulo,
        "entries": [e.to_dict() for e in _entradas(familia)],
    }
    for familia in FAMILIAS
}

GROUP_ALIASES: dict[str, str] = {
    "compras": "contratacoes",
}


def list_datasets(
    group: str | None = None, *, hoje: dt.date | None = None
) -> list[dict[str, Any]]:
    """Janelas diárias de um grupo (ou de todos), até ontem.

    Args:
        group: Grupo ou apelido; ``None`` lista todos.
        hoje: O dia de hoje (os testes o trocam); o padrão é o de Brasília.
    """
    if group is None:
        return [e.to_dict() for familia in FAMILIAS for e in _entradas(familia, hoje)]
    canon = GROUP_ALIASES.get(group, group)
    for familia in FAMILIAS:
        if familia.dataset_id == canon:
            return [e.to_dict() for e in _entradas(familia, hoje)]
    raise ValueError(f"Grupo desconhecido: {group!r}")
