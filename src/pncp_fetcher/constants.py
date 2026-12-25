"""Fatos da API de consulta do PNCP e parâmetros da coleta.

A fonte é a API REST de consulta do Portal Nacional de Contratações Públicas
(``https://pncp.gov.br/api/consulta/v1``; OpenAPI em ``/api/consulta/v3/api-docs``), sem
autenticação. Os fatos abaixo foram medidos em 25/12/2026 (Fase 0 do fetcher):

* datas de consulta ``yyyyMMdd``; ``dataInicial`` e ``dataFinal`` são inclusivas, e uma
  janela de um dia é o dia civil de Brasília (UTC-3);
* tamanho de página de 10 a 50 em ``/contratacoes/*`` e de 10 a 500 em ``/contratos/*``;
  ``pagina`` começa em 1 e a resposta traz ``totalRegistros``, ``totalPaginas``,
  ``numeroPagina`` e ``paginasRestantes``; página fora do intervalo e consulta sem
  resultado respondem ``204`` sem corpo;
* ``/contratacoes/*`` exige ``codigoModalidadeContratacao``: sem ele a API responde
  ``403`` (e não ``400``); os códigos em uso são 1 a 15;
* os endpoints ``/atualizacao`` devolvem, para cada dia, os registros cuja
  ``dataAtualizacaoGlobal`` cai nesse dia, em ordem crescente dela. Um registro novo
  entra na janela do dia da publicação; um registro alterado depois sai da janela
  anterior e entra na do dia da alteração (a janela mostra sempre o estado atual).
"""

from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass

__all__ = [
    "API_HOST",
    "API_URL",
    "BRT",
    "FAMILIAS",
    "INICIO",
    "MODALIDADES",
    "SOURCE_ID",
    "Familia",
    "api_url",
    "consulta_url_base",
    "ate_ontem",
    "familia_de",
    "fim_do_dia",
    "hoje_em_brasilia",
    "intervalo",
    "janela_dias",
    "modalidades",
    "revisar_dias",
]

SOURCE_ID = "pncp"
API_HOST = "pncp.gov.br"
API_URL = f"https://{API_HOST}/api/consulta/v1"
URL_ENV = "PNCP_API_URL"
"""Variável que troca a base da API (servidor falso dos testes e do ensaio)."""

BRT = dt.timezone(dt.timedelta(hours=-3), "BRT")
"""Fuso das datas do PNCP (Brasília, sem horário de verão desde 2019)."""

INICIO = dt.date(2023, 1, 1)
"""Primeiro dia do catálogo da R1 (2021 e 2022, que têm pouco dado, ficam para a R2)."""

MODALIDADES: tuple[int, ...] = tuple(range(1, 16))
"""Modalidades de contratação (``codigoModalidadeContratacao``): 1 a 14 do manual da API
e 15 (chamada pública), que a sondagem de 25/12/2026 achou com dados e o plano não
listava. 0, 16, 17, 20 e 99 responderam ``204``."""

INTERVALO_PADRAO = 3.0
"""Segundos entre requisições ao host (token bucket com ``burst=1``)."""
REVISAR_PADRAO = 1
"""Quantas vezes, depois da primeira coleta, uma janela diária é conferida de novo."""
JANELA_PADRAO = 7
"""Quantos dias fechados, até ontem, o ``sync`` padrão percorre."""


@dataclass(frozen=True)
class Familia:
    """Um dataset do pacote (grupo == pasta do bruto == dataset do lake)."""

    dataset_id: str
    titulo: str
    endpoint: str
    """Caminho do endpoint ``/atualizacao`` sob a base da API."""
    pagina: int
    """Registros por página: o máximo que o endpoint aceita."""
    por_modalidade: bool
    """O endpoint exige ``codigoModalidadeContratacao`` (uma consulta por uma)."""


FAMILIAS: tuple[Familia, ...] = (
    Familia(
        "contratacoes",
        "Contratações",
        "contratacoes/atualizacao",
        pagina=50,
        por_modalidade=True,
    ),
    Familia(
        "contratos",
        "Contratos e empenhos",
        "contratos/atualizacao",
        pagina=500,
        por_modalidade=False,
    ),
)


def familia_de(dataset_id: str) -> Familia:
    """A :class:`Familia` do ``dataset_id``."""
    for familia in FAMILIAS:
        if familia.dataset_id == dataset_id:
            return familia
    raise ValueError(f"dataset desconhecido: {dataset_id}")


def api_url() -> str:
    """Base da API (a de produção, ou a de ``PNCP_API_URL``)."""
    return os.environ.get(URL_ENV, "").strip().rstrip("/") or API_URL


def _numero(nome: str, padrao: float, *, minimo: float) -> float:
    bruto = os.environ.get(nome, "").strip()
    if not bruto:
        return padrao
    try:
        valor = float(bruto)
    except ValueError:
        raise ValueError(f"{nome}={bruto!r} não é um número") from None
    if valor < minimo:
        raise ValueError(f"{nome}={bruto!r} deve ser pelo menos {minimo:g}")
    return valor


def intervalo() -> float:
    """Segundos entre requisições (``PNCP_INTERVALO``; no mínimo 0,5)."""
    return _numero("PNCP_INTERVALO", INTERVALO_PADRAO, minimo=0.5)


def revisar_dias() -> int:
    """Revisitas de cada janela (``PNCP_REVISAR_DIAS``): a janela do dia D é coletada
    no dia D+1 e conferida de novo até ``revisar_dias`` dias depois; 0 coleta uma só
    vez."""
    return int(_numero("PNCP_REVISAR_DIAS", REVISAR_PADRAO, minimo=0))


def janela_dias() -> int:
    """Dias fechados, até ontem, que o ``sync`` padrão percorre (``PNCP_JANELA_DIAS``).

    Cobre uma parada da coleta de até esse número de dias sem intervenção; uma carga
    maior é o ``backfill``.
    """
    return int(_numero("PNCP_JANELA_DIAS", JANELA_PADRAO, minimo=1))


def modalidades() -> tuple[int, ...]:
    """Modalidades consultadas (``PNCP_MODALIDADES``, lista separada por vírgulas)."""
    bruto = os.environ.get("PNCP_MODALIDADES", "").strip()
    if not bruto:
        return MODALIDADES
    try:
        codigos = tuple(int(p) for p in bruto.split(",") if p.strip())
    except ValueError:
        raise ValueError(
            f"PNCP_MODALIDADES={bruto!r} não é uma lista de inteiros"
        ) from None
    if not codigos:
        raise ValueError("PNCP_MODALIDADES está vazia")
    return codigos


def hoje_em_brasilia(agora: dt.datetime | None = None) -> dt.date:
    """O dia civil de Brasília no instante ``agora`` (o de agora, por padrão)."""
    instante = agora or dt.datetime.now(dt.UTC)
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=dt.UTC)
    return instante.astimezone(BRT).date()


def ate_ontem(agora: dt.datetime | None = None) -> dt.date:
    """O último dia de Brasília já terminado."""
    return hoje_em_brasilia(agora) - dt.timedelta(days=1)


def fim_do_dia(dia: dt.date) -> dt.datetime:
    """O instante em que a janela do ``dia`` fecha (meia-noite seguinte, em BRT)."""
    return dt.datetime.combine(dia + dt.timedelta(days=1), dt.time(), tzinfo=BRT)


def consulta_url_base(familia: Familia, dia: dt.date) -> str:
    """URL de referência da janela do ``dia`` (a da API de produção, sem página nem
    modalidade): é a ``url`` da entrada do catálogo e do manifesto do bruto."""
    data = f"{dia:%Y%m%d}"
    return f"{API_URL}/{familia.endpoint}?dataInicial={data}&dataFinal={data}"
