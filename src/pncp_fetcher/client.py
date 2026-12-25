"""Cliente da API de consulta do PNCP: política do host, URLs e uma página por vez.

O host não declara limite de taxa nem manda ``Retry-After``: a sondagem de 25/12/2026
mediu um 429 (corpo HTML, "Limite de Requisições Excedido") depois de poucas dezenas de
requisições a 2 s uma da outra (4 vezes em 219 requisições, cada uma liberada por
uma pausa de 60 s; a 3 s, 0 em 199 e 0 em 77), e a liberação veio em cerca de 100 s. A
política do host usa só o que o ``quantilica-core`` 0.40.1 já oferece para o 429,
sem o disjuntor (``breaker_threshold`` fica em zero):

* ``min_interval``: uma requisição a cada :func:`~pncp_fetcher.constants.intervalo`
  segundos, com ``burst=1`` e uma só em voo (``max_concurrency=1``);
* ``backoff_base``/``backoff_max``: um 429 pausa o host inteiro, por 60 s e dobrando a
  cada 429 seguido até 300 s; um ``Retry-After`` do servidor, quando vier, vale no lugar
  (limitado a 300 s);
* as tentativas e o ``retry_after_max`` ficam com o cliente do SDK.

O 429 com corpo HTML é um 429 como outro qualquer: o cliente o trata pelo status, antes
de olhar o corpo, e nada aqui interpreta o HTML como dado. Um 200 que não é JSON de
página (manutenção, por exemplo) é erro de leitura, não é página vazia.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from quantilica.core.exceptions import FetchError
from quantilica.core.http import HostPolicy, HttpClient, resolve_verify_from_env
from quantilica.core.retry import RetryError

from .constants import API_HOST, Familia, api_url, intervalo

__all__ = ["Pagina", "PncpApi", "consulta_url", "host_policy", "pncp_client"]

PAUSA_429 = 60.0
"""Pausa inicial do host depois de um 429 sem ``Retry-After`` (dobra a cada 429)."""
PAUSA_MAXIMA = 300.0
MAX_PAGINAS = 100_000
"""Trava contra uma paginação que não termina."""


def host_policy(*, espaco: float | None = None) -> HostPolicy:
    """Espaçamento por token bucket, uma requisição em voo e pausa do host no 429."""
    return HostPolicy(
        min_interval=intervalo() if espaco is None else espaco,
        max_concurrency=1,
        burst=1,
        backoff_base=PAUSA_429,
        backoff_max=PAUSA_MAXIMA,
    )


def host_de(base: str) -> str:
    """O host de ``base``, em minúsculas (a chave de ``host_policies``)."""
    return (urlsplit(base).hostname or "").lower()


def pncp_client(base: str | None = None) -> HttpClient:
    """O ``default_client()`` do SDK com a política do host da API."""
    try:
        from quantilica.cli.sdk import default_client
    except ImportError:  # CLI autônoma, sem o host instalado
        client = HttpClient(verify=resolve_verify_from_env(), emulate_browser=True)
    else:
        client = default_client()
    host = host_de(base or api_url()) or API_HOST
    client.host_policies = {host: host_policy(), **client.host_policies}
    return client


def consulta_url(base: str, endpoint: str, params: dict[str, Any]) -> str:
    """URL de uma consulta, com os parâmetros na ordem dada."""
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return f"{base.rstrip('/')}/{endpoint}?{query}"


@dataclass(frozen=True)
class Pagina:
    """Uma página de resposta já lida."""

    registros: list[dict[str, Any]]
    total_registros: int
    total_paginas: int
    numero: int

    @property
    def ultima(self) -> bool:
        """Não há página depois desta."""
        return self.numero >= self.total_paginas


@dataclass
class PncpApi:
    """Consultas paginadas à API do PNCP."""

    client: HttpClient
    base_url: str = field(default_factory=api_url)
    requisicoes: int = 0
    """Páginas pedidas (cada uma pode ter várias tentativas dentro do cliente)."""

    def url(
        self,
        familia: Familia,
        dia: dt.date,
        pagina: int,
        modalidade: int | None = None,
    ) -> str:
        """URL da página ``pagina`` da janela do ``dia`` (um dia só na consulta)."""
        data = f"{dia:%Y%m%d}"
        params: dict[str, Any] = {"dataInicial": data, "dataFinal": data}
        if familia.por_modalidade:
            if modalidade is None:
                raise ValueError(f"{familia.dataset_id}: falta a modalidade")
            params["codigoModalidadeContratacao"] = modalidade
        params["pagina"] = pagina
        params["tamanhoPagina"] = familia.pagina
        return consulta_url(self.base_url, familia.endpoint, params)

    def pagina(
        self,
        familia: Familia,
        dia: dt.date,
        numero: int,
        modalidade: int | None = None,
    ) -> Pagina:
        """Lê uma página.

        ``204`` (sem corpo) é a consulta sem resultado e vira uma página vazia.

        Raises:
            FetchError: Status de erro depois das tentativas do cliente, corpo que não
                é JSON ou JSON sem a lista ``data``.
        """
        url = self.url(familia, dia, numero, modalidade)
        self.requisicoes += 1
        try:
            resposta = self.client.get(url)
        except RetryError as exc:  # o status final está na causa; o corpo não entra
            causa = exc.__cause__ or exc
            raise FetchError(f"{url}: {exc} ({causa})") from exc
        if resposta.status_code == 204 or not resposta.content:
            return Pagina([], 0, 0, numero)
        try:
            corpo = json.loads(resposta.content)
        except ValueError as exc:
            raise FetchError(f"resposta de {url} não é JSON: {exc}") from exc
        if not isinstance(corpo, dict) or not isinstance(corpo.get("data"), list):
            raise FetchError(f"resposta de {url} sem a lista 'data'")
        try:
            total = int(corpo["totalRegistros"])
            paginas = int(corpo["totalPaginas"])
        except (KeyError, TypeError, ValueError) as exc:
            raise FetchError(
                f"resposta de {url} sem totalRegistros/totalPaginas"
            ) from exc
        registros: list[dict[str, Any]] = corpo["data"]
        if any(not isinstance(r, dict) for r in registros):
            raise FetchError(f"resposta de {url} com registro que não é objeto")
        return Pagina(registros, total, paginas, numero)
