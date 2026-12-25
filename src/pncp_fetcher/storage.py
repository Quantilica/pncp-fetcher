"""File location management for pncp-fetcher."""

from __future__ import annotations

from pathlib import Path

from quantilica.core.storage import ConventionalDataRepository


class DataRepository(ConventionalDataRepository):
    """Manages local storage for pncp-fetcher raw files.

    O caminho vem de ``ConventionalDataRepository`` (``quantilica-core``):
    cada dataset tem uma pasta com o nome do ``group`` (o ``dataset_id``) e o arquivo
    segue ``<pasta>_<token>[_<slug>]@<carimbo>.<ext>``; o token vem de
    ``format_partition_token`` (``2026``, ``2026-S1``, ``2026-T3``, ``2026-03``,
    ``2026-03-15``, geografia em minúsculas ao final). O id da entrada é esse nome sem
    o carimbo e sem a extensão (``quantilica.core.identifiers.entry_id``). Não
    sobrescreva ``path_for_entry``: a convenção é a do core.
    """

    def __init__(self, root: Path | str) -> None:
        super().__init__(root)
