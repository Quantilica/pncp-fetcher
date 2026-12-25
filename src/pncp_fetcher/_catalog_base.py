"""Shared types and helper constructors for pncp-fetcher catalogs.

O ``group`` é o ``dataset_id``: kebab-case, sem período e sem repetir o id da fonte
(``pncp``).
Ele é também o nome da pasta do bruto, da pasta do lake e da página
``docs/datasets``. O ``id`` da entrada não se escreve à mão: é o nome do arquivo bruto
sem o carimbo e sem a extensão, calculado por ``entry_id`` (norma de identificadores
de dataset).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass
from typing import Any

from quantilica.core.identifiers import entry_id
from quantilica.core.storage import format_partition_token


@dataclass(frozen=True)
class DatasetEntry:
    """Represents a single dataset entry to be downloaded."""

    id: str
    name: str
    url: str
    ext: str
    group: str
    source: str = "pncp"
    year: int | None = None
    quarter: int | None = None
    month: int | None = None
    slug: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert entry to dict."""
        return asdict(self)


@dataclass(frozen=True)
class GroupInfo:
    """Represents a logical group of dataset entries."""

    name: str
    entries: list[DatasetEntry]

    def to_dict(self) -> dict[str, Any]:
        """Convert group to dict."""
        return {
            "name": self.name,
            "entries": [e.to_dict() for e in self.entries],
        }


def make_entry(
    group: str,
    *,
    name: str,
    url: str,
    ext: str = "csv",
    year: int | None = None,
    quarter: int | None = None,
    month: int | None = None,
    slug: str | None = None,
) -> DatasetEntry:
    """Construct an entry whose ``id`` is computed from folder, partition and slug."""
    token = format_partition_token({"year": year, "quarter": quarter, "month": month})
    return DatasetEntry(
        id=entry_id(group, token, slug),
        name=name,
        url=url,
        ext=ext,
        group=group,
        year=year,
        quarter=quarter,
        month=month,
        slug=slug,
    )


def static_dataset(
    group: str,
    *,
    name: str,
    url: str,
    ext: str = "csv",
    slug: str | None = None,
) -> DatasetEntry:
    """Construct a static (single-file) dataset entry.

    Use ``slug`` para distinguir arquivos remotos diferentes dentro do mesmo grupo.
    """
    return make_entry(group, name=name, url=url, ext=ext, slug=slug)


def annual_datasets(
    group: str,
    *,
    name_template: str,
    url_template: str,
    start_year: int,
    end_year: int | None = None,
    ext: str = "csv",
    slug: str | None = None,
) -> list[DatasetEntry]:
    """Construct annual dataset entries."""
    end = end_year or dt.date.today().year
    return [
        make_entry(
            group,
            name=name_template.format(year=y),
            url=url_template.format(year=y),
            ext=ext,
            year=y,
            slug=slug,
        )
        for y in range(start_year, end + 1)
    ]
