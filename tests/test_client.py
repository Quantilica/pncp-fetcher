"""Cliente da API: política do host, paginação lida, 204, 429 em HTML, 500 e erros."""

from __future__ import annotations

import datetime as dt

import pytest
from fake_pncp import FakePncp, contratacao, contrato
from quantilica.core.exceptions import FetchError
from quantilica.core.http import HttpClient

from pncp_fetcher.client import (
    PAUSA_429,
    PAUSA_MAXIMA,
    PncpApi,
    host_de,
    host_policy,
    pncp_client,
)
from pncp_fetcher.constants import FAMILIAS, familia_de

DIA = dt.date(2026, 12, 23)
CONTRATACOES = familia_de("contratacoes")
CONTRATOS = familia_de("contratos")


def test_politica_do_host_usa_so_o_que_o_core_oferece() -> None:
    politica = host_policy()

    assert politica.min_interval == 2.0  # espaçamento por token bucket
    assert politica.burst == 1
    assert politica.max_concurrency == 1  # uma requisição em voo
    assert politica.backoff_base == PAUSA_429 == 60.0  # pausa do host no 429
    assert politica.backoff_max == PAUSA_MAXIMA == 300.0
    assert politica.breaker_threshold == 0  # o disjuntor não é ligado


def test_politica_do_host_vale_para_o_host_pedido_em_minusculas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = pncp_client()

    assert set(client.host_policies) >= {"pncp.gov.br"}
    assert host_de("https://PNCP.gov.br/api/consulta/v1") == "pncp.gov.br"
    # a chave que o cliente consulta para a URL da consulta é a da política
    url = PncpApi(client).url(CONTRATOS, DIA, 1)
    assert client._policy_for(url) is client.host_policies["pncp.gov.br"]


def test_intervalo_configuravel_por_variavel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PNCP_INTERVALO", "3.5")
    assert host_policy().min_interval == 3.5
    monkeypatch.setenv("PNCP_INTERVALO", "0.1")
    with pytest.raises(ValueError, match="PNCP_INTERVALO"):
        host_policy()


def test_url_da_consulta(api: PncpApi) -> None:
    url = api.url(CONTRATACOES, DIA, 3, 6)
    assert url.endswith(
        "/contratacoes/atualizacao?dataInicial=20261223&dataFinal=20261223"
        "&codigoModalidadeContratacao=6&pagina=3&tamanhoPagina=50"
    )
    assert api.url(CONTRATOS, DIA, 1).endswith(
        "/contratos/atualizacao?dataInicial=20261223&dataFinal=20261223"
        "&pagina=1&tamanhoPagina=500"
    )
    with pytest.raises(ValueError, match="modalidade"):
        api.url(CONTRATACOES, DIA, 1)


def test_pagina_traz_os_totais_da_api(fake: FakePncp, api: PncpApi) -> None:
    fake.poe(
        "contratacoes/atualizacao",
        "2026-12-23",
        [contratacao(n) for n in range(1, 121)],
        modalidade=6,
    )

    primeira = api.pagina(CONTRATACOES, DIA, 1, 6)
    ultima = api.pagina(CONTRATACOES, DIA, 3, 6)

    assert (primeira.total_registros, primeira.total_paginas) == (120, 3)
    assert len(primeira.registros) == 50 and not primeira.ultima
    assert len(ultima.registros) == 20 and ultima.ultima
    assert api.requisicoes == 2


def test_204_e_pagina_vazia(fake: FakePncp, api: PncpApi) -> None:
    pagina = api.pagina(CONTRATOS, DIA, 1)

    assert pagina.registros == [] and pagina.total_registros == 0 and pagina.ultima


def test_pagina_alem_da_ultima_e_vazia(fake: FakePncp, api: PncpApi) -> None:
    fake.poe("contratos/atualizacao", "2026-12-23", [contrato(1)])

    assert api.pagina(CONTRATOS, DIA, 2).registros == []


def test_429_em_html_sem_retry_after_pausa_o_host(
    fake: FakePncp, cliente: HttpClient, esperas: list[float]
) -> None:
    fake.poe("contratos/atualizacao", "2026-12-23", [contrato(1)])
    fake.agendar_429_html()
    api = PncpApi(cliente, fake.base_url)

    pagina = api.pagina(CONTRATOS, DIA, 1)

    assert [r["sequencialContrato"] for r in pagina.registros] == [1]  # nada de HTML
    assert max(esperas) == PAUSA_429  # 60 s, a pausa-base
    assert fake.paginas_pedidas() == 2


def test_429_em_html_seguidos_dobram_a_pausa_ate_o_teto(
    fake: FakePncp, cliente: HttpClient, esperas: list[float]
) -> None:
    fake.poe("contratos/atualizacao", "2026-12-23", [contrato(1)])
    fake.agendar_429_html(vezes=2)
    api = PncpApi(cliente, fake.base_url)

    api.pagina(CONTRATOS, DIA, 1)

    assert max(esperas) == 2 * PAUSA_429  # 60, depois 120


def test_429_com_retry_after_vale_o_cabecalho_com_teto(
    fake: FakePncp, cliente: HttpClient, esperas: list[float]
) -> None:
    fake.poe("contratos/atualizacao", "2026-12-23", [contrato(1)])
    fake.agendar_429_html(retry_after="7")
    PncpApi(cliente, fake.base_url).pagina(CONTRATOS, DIA, 1)
    assert 7.0 in esperas and max(esperas) == 7.0

    esperas.clear()
    fake.agendar_429_html(retry_after="900")
    PncpApi(cliente, fake.base_url).pagina(CONTRATOS, DIA, 1)
    assert max(esperas) == PAUSA_MAXIMA  # Retry-After limitado a 300 s


def test_429_sem_fim_vira_erro_sem_ler_o_html(
    fake: FakePncp, cliente: HttpClient
) -> None:
    fake.agendar_429_html(vezes=10)

    with pytest.raises(FetchError) as erro:
        PncpApi(cliente, fake.base_url).pagina(CONTRATOS, DIA, 1)

    assert "Limite de Requisições" not in str(erro.value)  # o corpo HTML não vaza
    assert fake.paginas_pedidas() == 3  # as tentativas do cliente
    assert "429" in str(erro.value)


def test_500_e_tentado_de_novo(fake: FakePncp, api: PncpApi) -> None:
    fake.poe("contratos/atualizacao", "2026-12-23", [contrato(1)])
    fake.agendar_500(vezes=2)

    assert len(api.pagina(CONTRATOS, DIA, 1).registros) == 1
    assert fake.paginas_pedidas() == 3


def test_500_persistente_e_erro(fake: FakePncp, api: PncpApi) -> None:
    fake.agendar_500(vezes=5)

    with pytest.raises(FetchError):
        api.pagina(CONTRATOS, DIA, 1)


def test_200_que_nao_e_json_e_erro_de_leitura(
    fake: FakePncp, api: PncpApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.roteiro.append((200, "<html>Em manutenção</html>", {}))

    with pytest.raises(FetchError, match="não é JSON"):
        api.pagina(CONTRATOS, DIA, 1)


def test_parametro_ausente_da_403_e_o_cliente_nao_o_trata_como_bloqueio(
    fake: FakePncp, cliente_rapido: HttpClient
) -> None:
    # sem a modalidade a API real responde 403; o pacote sempre a manda
    with pytest.raises(ValueError):
        PncpApi(cliente_rapido, fake.base_url).url(CONTRATACOES, DIA, 1)
    assert FAMILIAS[0].por_modalidade and not FAMILIAS[1].por_modalidade
