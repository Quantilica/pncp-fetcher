"""Pytest configuration and fixtures for pncp-fetcher."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def csv_principal() -> bytes:
    """O CSV de exemplo do dataset ``principal`` (``tests/fixtures/principal.csv``)."""
    return (FIXTURES / "principal.csv").read_bytes()


@pytest.fixture
def escrever_bruto(tmp_path: Path) -> Callable[..., Path]:
    """Grava ``conteudo`` como o bruto de ``principal`` de um ano e devolve a raiz.

    O arquivo segue a convenção do ``DataRepository``:
    ``principal/principal_<ano>@<AAAAMMDD>.csv``.
    """

    def escrever(conteudo: bytes, *, ano: int = 2026) -> Path:
        raiz = tmp_path / "raw"
        pasta = raiz / "principal"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"principal_{ano}@{ano}1201.csv").write_bytes(conteudo)
        return raiz

    return escrever
