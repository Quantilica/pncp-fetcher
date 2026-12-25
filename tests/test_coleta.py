"""Coleta de uma janela: paginação, modalidades, repetição, checkpoint e retomada."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from fake_pncp import FakePncp, contratacao, contrato
from quantilica.core.exceptions import FetchError

from pncp_fetcher.client import PncpApi
from pncp_fetcher.coleta import (
    ESTADO,
    coletar_janela,
    limpar_estado,
    pasta_de_estado,
)
from pncp_fetcher.constants import familia_de

DIA = dt.date(2026, 12, 23)
CONTRATACOES = familia_de("contratacoes")
CONTRATOS = familia_de("contratos")
DEPOIS = lambda: dt.datetime(2026, 12, 25, 7, tzinfo=dt.UTC)  # noqa: E731
ANTES = lambda: dt.datetime(2026, 12, 23, 15, tzinfo=dt.UTC)  # noqa: E731


def _poe_contratacoes(fake: FakePncp, por_modalidade: dict[int, int]) -> None:
    n = 0
    for modalidade, quantas in por_modalidade.items():
        registros = []
        for _ in range(quantas):
            n += 1
            registros.append(contratacao(n, modalidade=modalidade))
        fake.poe("contratacoes/atualizacao", "2026-12-23", registros, modalidade)


def test_paginacao_e_uma_consulta_por_modalidade(fake: FakePncp, api: PncpApi) -> None:
    _poe_contratacoes(fake, {6: 120, 8: 7, 9: 0})

    janela = coletar_janela(api, CONTRATACOES, DIA, (6, 8, 9))

    assert len(janela.registros) == 127 and janela.total_declarado == 127
    assert janela.completa and janela.duplicadas == 0
    assert janela.por_modalidade == {"6": 120, "8": 7, "9": 0}
    # 3 páginas + 1 página + 1 consulta sem resultado (204)
    assert janela.requisicoes == fake.paginas_pedidas() == 5


def test_contratos_nao_tem_modalidade(fake: FakePncp, api: PncpApi) -> None:
    fake.poe("contratos/atualizacao", "2026-12-23", [contrato(n) for n in range(1, 4)])

    janela = coletar_janela(api, CONTRATOS, DIA, (6, 8))

    assert len(janela.registros) == 3 and janela.por_modalidade == {"-": 3}
    assert all("codigoModalidadeContratacao" not in r for r in fake.requisicoes)


def test_janela_sem_resultado_e_completa_e_vazia(fake: FakePncp, api: PncpApi) -> None:
    janela = coletar_janela(api, CONTRATOS, DIA, ())

    assert janela.registros == [] and janela.total_declarado == 0 and janela.completa


def test_registro_repetido_entre_paginas_fica_com_o_mais_novo(
    fake: FakePncp, api: PncpApi
) -> None:
    velho = contratacao(1, atualizacao="2026-12-23T10:00:00", valor=100.0)
    novo = contratacao(1, atualizacao="2026-12-23T18:00:00", valor=250.0)
    resto = [contratacao(n) for n in range(2, 11)]
    # a janela mudou durante a leitura: o mesmo registro aparece em duas páginas
    fake.poe("contratacoes/atualizacao", "2026-12-23", [velho, *resto, novo], 6)

    janela = coletar_janela(api, CONTRATACOES, DIA, (6,))

    assert len(janela.registros) == 10 and janela.duplicadas == 1
    [mantido] = [r for r in janela.registros if r["sequencialCompra"] == 1]
    assert mantido["valorTotalEstimado"] == 250.0
    assert not janela.completa  # 10 distintos para 11 declarados: lê de novo depois


def test_ordem_da_api_nao_muda_o_resultado(fake: FakePncp, api: PncpApi) -> None:
    registros = [contrato(n) for n in range(1, 30)]
    fake.poe("contratos/atualizacao", "2026-12-23", registros)
    uma = coletar_janela(api, CONTRATOS, DIA, ())
    fake.poe("contratos/atualizacao", "2026-12-23", registros[::-1])
    outra = coletar_janela(api, CONTRATOS, DIA, ())

    chave = lambda r: r["numeroControlePNCP"]  # noqa: E731
    assert sorted(uma.registros, key=chave) == sorted(outra.registros, key=chave)


# -- checkpoint ---------------------------------------------------------------------


def test_dia_fechado_guarda_cada_pagina_e_limpa_ao_fim(
    fake: FakePncp, api: PncpApi, tmp_path: Path
) -> None:
    _poe_contratacoes(fake, {6: 120})
    estado = pasta_de_estado(tmp_path, "contratacoes", DIA)

    coletar_janela(api, CONTRATACOES, DIA, (6,), estado=estado, agora=DEPOIS)

    assert sorted(p.name for p in estado.iterdir()) == [
        "m06-p00001.json",
        "m06-p00002.json",
        "m06-p00003.json",
    ]
    assert estado == tmp_path / ESTADO / "contratacoes_2026-12-23"
    limpar_estado(estado)
    assert not estado.exists() and not estado.parent.exists()


def test_retomada_recomeca_da_pagina_em_que_parou(
    fake: FakePncp, api: PncpApi, tmp_path: Path
) -> None:
    _poe_contratacoes(fake, {6: 220, 8: 30})  # 5 + 1 páginas
    estado = pasta_de_estado(tmp_path, "contratacoes", DIA)
    fake.cai_apos = 3  # a quarta requisição quebra: o dia fica a meio

    with pytest.raises(FetchError):
        coletar_janela(api, CONTRATACOES, DIA, (6, 8), estado=estado, agora=DEPOIS)
    assert sorted(p.name for p in estado.glob("*.json")) == [
        "m06-p00001.json",
        "m06-p00002.json",
        "m06-p00003.json",
    ]

    fake.cai_apos = None
    fake.requisicoes.clear()
    janela = coletar_janela(api, CONTRATACOES, DIA, (6, 8), estado=estado, agora=DEPOIS)

    assert janela.paginas_reaproveitadas == 3
    # só as páginas 4 e 5 da modalidade 6 e a 1 da 8
    assert [
        (r.get("codigoModalidadeContratacao"), r["pagina"]) for r in fake.requisicoes
    ] == [
        ("6", "4"),
        ("6", "5"),
        ("8", "1"),
    ]
    assert len(janela.registros) == 250 and janela.completa
    # e o resultado é o de uma coleta inteira de uma vez
    inteira = coletar_janela(api, CONTRATACOES, DIA, (6, 8))
    chave = lambda r: r["numeroControlePNCP"]  # noqa: E731
    assert sorted(janela.registros, key=chave) == sorted(inteira.registros, key=chave)


def test_pagina_lida_com_o_dia_aberto_nao_vale_depois(
    fake: FakePncp, api: PncpApi, tmp_path: Path
) -> None:
    _poe_contratacoes(fake, {6: 120})
    estado = pasta_de_estado(tmp_path, "contratacoes", DIA)
    fake.cai_apos = 2
    with pytest.raises(FetchError):
        coletar_janela(api, CONTRATACOES, DIA, (6,), estado=estado, agora=ANTES)
    fake.cai_apos = None
    fake.requisicoes.clear()

    janela = coletar_janela(api, CONTRATACOES, DIA, (6,), estado=estado, agora=DEPOIS)

    assert janela.paginas_reaproveitadas == 0  # recomeçou do zero
    assert fake.paginas_pedidas() == 3


def test_parte_quebrada_recomeca_o_dia(
    fake: FakePncp, api: PncpApi, tmp_path: Path
) -> None:
    _poe_contratacoes(fake, {6: 60})
    estado = pasta_de_estado(tmp_path, "contratacoes", DIA)
    coletar_janela(api, CONTRATACOES, DIA, (6,), estado=estado, agora=DEPOIS)
    (estado / "m06-p00002.json").write_text("{quebrado", encoding="utf-8")
    fake.requisicoes.clear()

    janela = coletar_janela(api, CONTRATACOES, DIA, (6,), estado=estado, agora=DEPOIS)

    assert len(janela.registros) == 60 and fake.paginas_pedidas() == 2


def test_parada_antes_da_requisicao_deixa_o_estado_para_a_retomada(
    fake: FakePncp, api: PncpApi, tmp_path: Path
) -> None:
    _poe_contratacoes(fake, {6: 120})
    estado = pasta_de_estado(tmp_path, "contratacoes", DIA)
    chamadas = []

    def parar_na_terceira() -> None:
        chamadas.append(1)
        if len(chamadas) == 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        coletar_janela(
            api,
            CONTRATACOES,
            DIA,
            (6,),
            estado=estado,
            agora=DEPOIS,
            antes_de_cada=parar_na_terceira,
        )

    assert len(list(estado.glob("*.json"))) == 2


def test_pagina_velha_demais_nao_vale_para_a_coleta_de_outro_dia(
    fake: FakePncp, api: PncpApi, tmp_path: Path
) -> None:
    _poe_contratacoes(fake, {6: 120})
    estado = pasta_de_estado(tmp_path, "contratacoes", DIA)
    fake.cai_apos = 2
    with pytest.raises(FetchError):
        coletar_janela(api, CONTRATACOES, DIA, (6,), estado=estado, agora=DEPOIS)
    fake.cai_apos = None
    fake.requisicoes.clear()
    dois_dias_depois = lambda: DEPOIS() + dt.timedelta(days=2)  # noqa: E731

    janela = coletar_janela(
        api, CONTRATACOES, DIA, (6,), estado=estado, agora=dois_dias_depois
    )

    assert janela.paginas_reaproveitadas == 0 and fake.paginas_pedidas() == 3
