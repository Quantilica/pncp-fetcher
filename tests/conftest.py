"""Pytest configuration and fixtures for pncp-fetcher (tudo sem rede)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fake_pncp import FakePncp
from quantilica.core.http import HostPolicy, HttpClient

from pncp_fetcher.bruto import gravar_versao
from pncp_fetcher.client import PncpApi
from pncp_fetcher.plugin import PncpFetcherApp, fetcher


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePncp]:
    """A API falsa no ar; ``PNCP_API_URL`` aponta para ela."""
    servidor = FakePncp()
    servidor.iniciar()
    monkeypatch.setenv("PNCP_API_URL", servidor.base_url)
    yield servidor
    servidor.parar()


@pytest.fixture
def esperas() -> list[float]:
    """As esperas que o cliente pediria (o relógio de teste não dorme de verdade)."""
    return []


@pytest.fixture
def cliente(esperas: list[float]) -> HttpClient:
    """Cliente com a política do PNCP (valores de produção) e sono falso."""
    from pncp_fetcher.client import host_policy

    tempo = [1000.0]

    def dormir(segundos: float) -> None:  # o relógio anda o que o cliente dormiria
        esperas.append(segundos)
        tempo[0] += segundos

    client = HttpClient(attempts=3, retry_base_delay=0.0, jitter=0.0)
    client.host_policies = {"127.0.0.1": host_policy()}
    client._sleep = dormir  # type: ignore[assignment]
    client._clock = lambda: tempo[0]  # type: ignore[assignment]
    return client


@pytest.fixture
def cliente_rapido() -> HttpClient:
    """Cliente sem espaçamento e com pausas curtas (para os testes de sync)."""
    client = HttpClient(attempts=3, retry_base_delay=0.0, jitter=0.0)
    client.host_policies = {
        "127.0.0.1": HostPolicy(
            min_interval=0.0,
            max_concurrency=1,
            backoff_base=0.01,
            backoff_max=0.05,
        )
    }
    client._sleep = lambda _s: None  # type: ignore[assignment]
    return client


@pytest.fixture
def api(fake: FakePncp, cliente_rapido: HttpClient) -> PncpApi:
    """A API do pacote apontada para o servidor falso."""
    return PncpApi(cliente_rapido, fake.base_url)


class Relogio:
    """Relógio de teste: ``relogio()`` devolve ``relogio.agora``; mude-o para andar."""

    def __init__(self) -> None:
        self.agora = dt.datetime(2026, 12, 25, 7, 0, tzinfo=dt.UTC)  # 04:00 em Brasília

    def __call__(self) -> dt.datetime:
        return self.agora

    def ir_para(self, dia: str, hora: int = 7) -> None:
        """Vai para ``dia`` (``AAAA-MM-DD``) às ``hora`` UTC."""
        d = dt.date.fromisoformat(dia)
        self.agora = dt.datetime(d.year, d.month, d.day, hora, tzinfo=dt.UTC)


@pytest.fixture
def relogio() -> Relogio:
    """O relógio do ``app`` (25/12/2026, 04:00 em Brasília)."""
    return Relogio()


@pytest.fixture
def app(
    fake: FakePncp,
    cliente_rapido: HttpClient,
    relogio: Relogio,
    monkeypatch: pytest.MonkeyPatch,
) -> PncpFetcherApp:
    """O ``fetcher`` do plugin: cliente de teste, modalidades 6 e 8 e o relógio."""
    monkeypatch.setattr(fetcher, "client", cliente_rapido)
    monkeypatch.setattr(fetcher, "agora", relogio)
    monkeypatch.setenv("PNCP_MODALIDADES", "6,8")
    fetcher._pulados.clear()
    return fetcher


@pytest.fixture
def escrever_janela(tmp_path: Path) -> Callable[..., Path]:
    """Grava o bruto de uma janela e devolve a raiz do acervo.

    O arquivo segue a convenção do ``DataRepository``:
    ``<dataset>/<dataset>_AAAA-MM-DD@<AAAAMMDD>.jsonl.gz``.
    """

    def escrever(
        dataset: str,
        dia: str,
        registros: list[dict[str, Any]],
        *,
        coleta: str = "20261225",
        raiz: Path | None = None,
    ) -> Path:
        base = raiz or tmp_path / "raw"
        destino = base / dataset / f"{dataset}_{dia}@{coleta}.jsonl.gz"
        destino.parent.mkdir(parents=True, exist_ok=True)
        gravar_versao(
            destino,
            registros,
            dataset_id=dataset,
            url="https://exemplo.invalid/",
            source_id="pncp",
            producer="teste",
            agora=dt.datetime(2026, 12, 25, 12, tzinfo=dt.UTC),
        )
        return base

    return escrever
