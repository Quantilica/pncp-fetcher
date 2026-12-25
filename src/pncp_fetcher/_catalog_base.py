"""Shared types and helper constructors for pncp-fetcher catalogs.

O ``group`` é o ``dataset_id``: kebab-case, sem período e sem repetir o id da fonte
(``pncp``).
Ele é também o nome da pasta do bruto, da pasta do lake e da página
``docs/datasets``. O ``id`` da entrada não se escreve à mão: é o nome do arquivo bruto
sem o carimbo e sem a extensão, calculado por ``entry_id`` (norma de identificadores
de dataset).
"""

from __future__ import annotations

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
    day: int | None = None
    slug: str | None = None
    download: bool = True
    """``False``: a entrada aparece no ``list`` e o ``sync`` nunca a baixa."""
    download_note: str | None = None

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
    month: int | None = None,
    day: int | None = None,
    sem_download: str | None = None,
) -> DatasetEntry:
    """Construct an entry whose ``id`` is computed from folder and partition.

    ``sem_download`` é o motivo de a entrada só aparecer no ``list`` (e nunca ser
    baixada pelo ``sync``); ``None`` é uma entrada que o ``sync`` baixa.
    """
    token = format_partition_token({"year": year, "month": month, "day": day})
    return DatasetEntry(
        id=entry_id(group, token, None),
        name=name,
        url=url,
        ext=ext,
        group=group,
        year=year,
        month=month,
        day=day,
        download=sem_download is None,
        download_note=sem_download,
    )
