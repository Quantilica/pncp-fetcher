"""Dataset catalog for pncp-fetcher."""

from __future__ import annotations

from typing import Any

from ._catalog_base import DatasetEntry, GroupInfo, annual_datasets

__all__ = [
    "DatasetEntry",
    "GroupInfo",
    "GROUPS",
    "GROUP_ALIASES",
    "list_datasets",
]

# O grupo é o dataset_id (norma de identificadores): é o nome da pasta do bruto, da
# pasta do lake e da página docs/datasets/<grupo>.md. As entradas do exemplo apontam
# para um endereço reservado (.invalid, RFC 2606) que nunca resolve: troque pela fonte
# real. Use static_dataset para um arquivo único e annual_datasets para um por ano.
GROUPS: dict[str, dict[str, Any]] = {
    "principal": {
        "name": "Dados Principais",
        "entries": [
            entry.to_dict()
            for entry in annual_datasets(
                "principal",
                name_template="Dados principais {year}",
                url_template="https://exemplo.invalid/principal-{year}.csv",
                start_year=2024,
            )
        ],
    },
}

GROUP_ALIASES: dict[str, str] = {
    "padrao": "principal",
}


def list_datasets(group: str | None = None) -> list[dict[str, Any]]:
    """List datasets for a group or all groups."""
    if group is None:
        entries: list[dict[str, Any]] = []
        for g_data in GROUPS.values():
            entries.extend(g_data["entries"])
        return entries

    canon = GROUP_ALIASES.get(group, group)
    if canon not in GROUPS:
        raise ValueError(f"Grupo desconhecido: {group!r}")
    return list(GROUPS[canon]["entries"])
