"""Sync: frescor das janelas, bruto fiel, versão nova só se o dado mudou, backfill."""

from __future__ import annotations

import datetime as dt
import gzip
import json
from pathlib import Path
from typing import Any

import pytest
from conftest import Relogio
from fake_pncp import FakePncp, contratacao, contrato
from quantilica.core.exceptions import FetchError
from quantilica.core.manifests import read_manifest_sidecar
from typer.testing import CliRunner

from pncp_fetcher import catalog
from pncp_fetcher.bruto import ler_linhas, ultima_versao, verificado_em
from pncp_fetcher.catalog import entrada
from pncp_fetcher.constants import familia_de
from pncp_fetcher.plugin import PncpFetcherApp

CONTRATOS = familia_de("contratos")
ENDPOINT = "contratos/atualizacao"


def janela(dia: str, *, baixa: bool = True) -> dict[str, Any]:
    return entrada(CONTRATOS, dt.date.fromisoformat(dia), baixa=baixa).to_dict()


def versoes(saida: Path, dia: str) -> list[Path]:
    pasta = saida / "contratos"
    return (
        sorted(p for p in pasta.glob(f"contratos_{dia}@*.jsonl.gz"))
        if pasta.is_dir()
        else []
    )


def poe(fake: FakePncp, dia: str, quantos: int = 3, **kw: Any) -> None:
    fake.poe(ENDPOINT, dia, [contrato(n, dia, **kw) for n in range(1, quantos + 1)])


# -- bruto ---------------------------------------------------------------------------


def test_grava_a_janela_como_a_api_devolveu(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    poe(fake, "2026-12-23")

    caminho = app.download_entry(janela("2026-12-23"), tmp_path)

    assert caminho == tmp_path / "contratos" / "contratos_2026-12-23@20261225.jsonl.gz"
    linhas = ler_linhas(caminho)
    assert len(linhas) == 3
    # fiel: objeto aninhado, nulos e números como vieram, nenhum campo a mais ou a menos
    esperado = {
        r["numeroControlePNCP"]: r for r in fake.dados[(ENDPOINT, "20261223", None)]
    }
    assert {r["numeroControlePNCP"]: r for r in linhas} == esperado
    assert linhas[0]["orgaoEntidade"]["cnpj"] == "07854402000100"
    manifest = read_manifest_sidecar(caminho)
    assert manifest is not None
    assert manifest.metadata["linhas"] == 3
    assert manifest.metadata["total_declarado"] == 3
    assert manifest.metadata["completa"] is True
    assert manifest.metadata["janela"] == "2026-12-23"
    assert manifest.normalizer == "pncp-linhas-v1"


def test_mesmo_conteudo_mesmos_bytes(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    poe(fake, "2026-12-23")
    a = app.download_entry(janela("2026-12-23"), tmp_path / "a")
    fake.dados[(ENDPOINT, "20261223", None)].reverse()
    b = app.download_entry(janela("2026-12-23"), tmp_path / "b")

    assert gzip.open(a).read() == gzip.open(b).read()


def test_dia_aberto_nao_e_coletado_pelo_sync(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    poe(fake, "2026-12-25")

    app.download_entry(janela("2026-12-25"), tmp_path)

    assert fake.paginas_pedidas() == 0 and versoes(tmp_path, "2026-12-25") == []
    item = app.check_entry(janela("2026-12-25"), tmp_path)
    assert (item.action, item.reason) == ("skip-up-to-date", "dia-aberto")


def test_entrada_fora_da_janela_do_sync_nunca_baixa(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    poe(fake, "2023-05-02")

    app.download_entry(janela("2023-05-02", baixa=False), tmp_path)

    assert fake.paginas_pedidas() == 0
    item = app.check_entry(janela("2023-05-02", baixa=False), tmp_path)
    assert item.action == "skip-up-to-date" and "backfill" in item.reason


def test_check_nao_faz_requisicao(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    item = app.check_entry(janela("2026-12-23"), tmp_path)

    assert (item.action, item.reason) == ("download", "not-present")
    assert fake.paginas_pedidas() == 0


# -- frescor -------------------------------------------------------------------------


def test_segunda_execucao_no_mesmo_dia_nao_pede_nada(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    poe(fake, "2026-12-24")
    primeira = app.download_entry(janela("2026-12-24"), tmp_path)
    pedidas = fake.paginas_pedidas()

    segunda = app.download_entry(janela("2026-12-24"), tmp_path)

    assert segunda == primeira and fake.paginas_pedidas() == pedidas
    assert (
        app.download_skip_reason(janela("2026-12-24"), segunda)
        == "verificado-recentemente"
    )


def test_revisita_sem_mudanca_nao_cria_versao_nem_rebaixa(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    poe(fake, "2026-12-23")
    relogio.ir_para("2026-12-24")  # D+1
    primeira = app.download_entry(janela("2026-12-23"), tmp_path)
    relogio.ir_para("2026-12-25")  # D+2: nova conferência, mesmo conteúdo

    de_novo = app.download_entry(janela("2026-12-23"), tmp_path)

    assert de_novo == primeira and len(versoes(tmp_path, "2026-12-23")) == 1
    assert app.download_skip_reason(janela("2026-12-23"), de_novo) == "sem-mudanca"
    manifest = read_manifest_sidecar(primeira)
    assert manifest is not None
    assert verificado_em(manifest) == dt.datetime(2026, 12, 25, 7, tzinfo=dt.UTC)


def test_janela_fecha_depois_da_revisita_e_nao_e_rebaixada(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    poe(fake, "2026-12-23")
    for dia in ("2026-12-24", "2026-12-25"):  # D+1 (a primeira) e D+2 (a revisita)
        relogio.ir_para(dia)
        app.download_entry(janela("2026-12-23"), tmp_path)
    pedidas = fake.paginas_pedidas()
    assert pedidas == 2

    for dia in ("2026-12-26", "2026-12-30", "2027-02-01"):
        relogio.ir_para(dia)
        caminho = app.download_entry(janela("2026-12-23"), tmp_path)
        assert app.download_skip_reason(janela("2026-12-23"), caminho) == "dia-fechado"

    assert fake.paginas_pedidas() == pedidas  # nunca mais pedida
    item = app.check_entry(janela("2026-12-23"), tmp_path)
    assert (item.action, item.reason) == ("skip-up-to-date", "dia-fechado")


def test_mais_dias_de_revisita_por_variavel(
    fake: FakePncp,
    app: PncpFetcherApp,
    relogio: Relogio,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PNCP_REVISAR_DIAS", "2")
    poe(fake, "2026-12-23")
    for dia in ("2026-12-24", "2026-12-25"):
        relogio.ir_para(dia)
        app.download_entry(janela("2026-12-23"), tmp_path)
    assert app.check_entry(janela("2026-12-23"), tmp_path).reason != "dia-fechado"

    relogio.ir_para("2026-12-26")
    app.download_entry(janela("2026-12-23"), tmp_path)

    assert app.check_entry(janela("2026-12-23"), tmp_path).reason == "dia-fechado"
    assert fake.paginas_pedidas() == 3


def test_dias_de_revisita_configuravel(
    fake: FakePncp,
    app: PncpFetcherApp,
    relogio: Relogio,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PNCP_REVISAR_DIAS", "0")
    poe(fake, "2026-12-23")
    relogio.ir_para("2026-12-24")
    app.download_entry(janela("2026-12-23"), tmp_path)

    item = app.check_entry(janela("2026-12-23"), tmp_path)

    assert item.reason == "dia-fechado"  # sem revisita: uma coleta basta


def test_janela_incompleta_e_lida_de_novo_na_hora_seguinte(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    velho = contrato(1, "2026-12-23", atualizacao="2026-12-23T10:00:00")
    novo = contrato(1, "2026-12-23", atualizacao="2026-12-23T18:00:00")
    # o mesmo registro duas vezes: 1 distinto para 2 declarados
    fake.poe(ENDPOINT, "2026-12-23", [velho, novo])
    relogio.ir_para("2026-12-24")
    caminho = app.download_entry(janela("2026-12-23"), tmp_path)
    manifest = read_manifest_sidecar(caminho)
    assert manifest is not None and manifest.metadata["completa"] is False
    assert manifest.metadata["duplicadas_descartadas"] == 1

    assert (
        app.check_entry(janela("2026-12-23"), tmp_path).reason
        == "verificado-recentemente"
    )
    relogio.agora += dt.timedelta(hours=2)
    assert app.check_entry(janela("2026-12-23"), tmp_path).action == "download"


def test_janela_conferida_com_o_dia_aberto_nao_conta(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    poe(fake, "2026-12-25")
    app.download_entry(
        janela("2026-12-25"), tmp_path, force=True
    )  # dia aberto, à força
    manifest = read_manifest_sidecar(versoes(tmp_path, "2026-12-25")[0])
    assert manifest is not None and manifest.metadata["completa"] is False

    relogio.ir_para(
        "2026-12-26", hora=4
    )  # o dia já fechou; a conferência antiga não vale

    assert app.check_entry(janela("2026-12-25"), tmp_path).action == "download"


# -- registro que reaparece atualizado -------------------------------------------------


def test_registro_atualizado_gera_versao_nova_e_a_antiga_fica(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    poe(fake, "2026-12-23")
    relogio.ir_para("2026-12-24")
    v1 = app.download_entry(janela("2026-12-23"), tmp_path)
    # o PNCP atualizou o contrato 2 no mesmo dia (estado novo da janela)
    registros = fake.dados[(ENDPOINT, "20261223", None)]
    registros[1] = contrato(
        2, "2026-12-23", atualizacao="2026-12-23T23:30:00", valor=9.99
    )
    relogio.ir_para("2026-12-25")

    v2 = app.download_entry(janela("2026-12-23"), tmp_path)

    assert v2 != v1 and v1.exists()  # nada se apaga
    assert v2.name == "contratos_2026-12-23@20261225.jsonl.gz"
    assert ultima_versao(v1.parent, v1.name) == v2
    assert {r["valorGlobal"] for r in ler_linhas(v2)} >= {9.99}
    assert (
        app.download_skip_reason(janela("2026-12-23"), v2) is None
    )  # contou como baixada


def test_registro_que_mudou_de_janela_some_da_anterior_quando_ela_e_relida(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    poe(fake, "2026-12-23", quantos=3)
    relogio.ir_para("2026-12-24")
    v1 = app.download_entry(janela("2026-12-23"), tmp_path)
    # no dia 24 o contrato 3 é atualizado: sai da janela do dia 23 e entra na do 24
    fake.dados[(ENDPOINT, "20261223", None)].pop()
    fake.dados[(ENDPOINT, "20261224", None)] = [
        contrato(3, "2026-12-24", atualizacao="2026-12-24T10:00:00", valor=1.0)
    ]
    relogio.ir_para("2026-12-25")

    v2 = app.download_entry(janela("2026-12-23"), tmp_path)
    d24 = app.download_entry(janela("2026-12-24"), tmp_path)

    assert len(ler_linhas(v1)) == 3 and len(ler_linhas(v2)) == 2
    assert [r["sequencialContrato"] for r in ler_linhas(d24)] == [3]


def test_zero_registros_com_versao_vigente_nao_apaga_nada(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    poe(fake, "2026-12-23")
    relogio.ir_para("2026-12-24")
    v1 = app.download_entry(janela("2026-12-23"), tmp_path)
    fake.dados.clear()  # a fonte passou a responder 204 a tudo
    relogio.ir_para("2026-12-25")

    with pytest.raises(FetchError, match="zero registros"):
        app.download_entry(janela("2026-12-23"), tmp_path)

    assert versoes(tmp_path, "2026-12-23") == [v1]


def test_janela_vazia_na_primeira_coleta_vira_arquivo_vazio_verificado(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    caminho = app.download_entry(janela("2026-12-24"), tmp_path)  # 24/12 sem nada

    assert ler_linhas(caminho) == []
    manifest = read_manifest_sidecar(caminho)
    assert manifest is not None and manifest.metadata["linhas"] == 0
    assert manifest.metadata["completa"] is True


def test_interrupcao_no_meio_do_dia_retoma_da_pagina(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    fake.poe(
        ENDPOINT, "2026-12-23", [contrato(n, "2026-12-23") for n in range(1, 1201)]
    )
    fake.cai_apos = 2  # 3 páginas de 500
    with pytest.raises(FetchError):
        app.download_entry(janela("2026-12-23"), tmp_path)
    assert versoes(tmp_path, "2026-12-23") == []
    assert (tmp_path / ".coleta" / "contratos_2026-12-23").is_dir()
    fake.cai_apos = None
    fake.requisicoes.clear()

    caminho = app.download_entry(janela("2026-12-23"), tmp_path)

    assert [r["pagina"] for r in fake.requisicoes] == ["3"]
    assert len(ler_linhas(caminho)) == 1200
    assert not (tmp_path / ".coleta").exists()  # estado limpo ao fim
    manifest = read_manifest_sidecar(caminho)
    assert manifest is not None and manifest.metadata["paginas_reaproveitadas"] == 2


# -- contratações (uma consulta por modalidade) ----------------------------------


def test_contratacoes_por_modalidade(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    fake.poe(
        "contratacoes/atualizacao",
        "2026-12-23",
        [contratacao(n, modalidade=6) for n in range(1, 61)],
        6,
    )
    fake.poe(
        "contratacoes/atualizacao",
        "2026-12-23",
        [contratacao(100 + n, modalidade=8) for n in range(1, 4)],
        8,
    )
    entry = entrada(
        familia_de("contratacoes"), dt.date(2026, 12, 23), baixa=True
    ).to_dict()

    caminho = app.download_entry(entry, tmp_path)

    assert caminho.name == "contratacoes_2026-12-23@20261225.jsonl.gz"
    assert len(ler_linhas(caminho)) == 63
    manifest = read_manifest_sidecar(caminho)
    assert manifest is not None
    assert manifest.metadata["por_modalidade"] == {"6": 60, "8": 3}


# -- comandos --------------------------------------------------------------------------


def test_workers_do_sdk_nao_paralelizam_as_janelas(
    app: PncpFetcherApp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from quantilica.cli.sdk import FetcherApp

    recebidos: list[int] = []

    def falso(self: Any, entries: Any, output: Any, workers: int = 4, **kw: Any) -> Any:
        recebidos.append(workers)
        return 0, 0, []

    monkeypatch.setattr(FetcherApp, "download_datasets", falso)

    app.download_datasets([], tmp_path, workers=4)

    assert recebidos == [1]


def test_sync_pela_cli_baixa_so_a_janela_e_resume(
    fake: FakePncp,
    app: PncpFetcherApp,
    relogio: Relogio,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(catalog, "ate_ontem", lambda: dt.date(2026, 12, 24))
    monkeypatch.setenv("PNCP_JANELA_DIAS", "2")
    poe(fake, "2026-12-23", 2)
    poe(fake, "2026-12-24", 2)
    poe(fake, "2026-12-20", 2)  # fora da janela do sync
    resumo = tmp_path / "resumo.json"
    saida = tmp_path / "raw"

    r = CliRunner().invoke(
        app.app,
        ["sync", "contratos", "-o", str(saida), "--summary-json", str(resumo)],
    )

    assert r.exit_code == 0, r.output
    assert [p.name for p in sorted((saida / "contratos").glob("*.jsonl.gz"))] == [
        "contratos_2026-12-23@20261225.jsonl.gz",
        "contratos_2026-12-24@20261225.jsonl.gz",
    ]
    dados = json.loads(resumo.read_text())
    assert (dados["total"], dados["downloaded"], dados["skipped"]) == (2, 2, 0)
    pedidas = fake.paginas_pedidas()

    r2 = CliRunner().invoke(app.app, ["sync", "contratos", "-o", str(saida)])

    assert r2.exit_code == 0, r2.output
    assert fake.paginas_pedidas() == pedidas  # a segunda execução não pede nada


def test_backfill_retoma_e_nao_repete_janela_pronta(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    for dia in ("2026-12-20", "2026-12-21", "2026-12-22"):
        poe(fake, dia, 2)
    saida = tmp_path / "raw"
    args = [
        "backfill",
        "contratos",
        "-o",
        str(saida),
        "--desde",
        "2026-12-20",
        "--ate",
        "2026-12-22",
    ]
    fake.cai_apos = 1  # a 20 sai; a 21 falha

    r1 = CliRunner().invoke(app.app, args)

    assert r1.exit_code == 1, r1.output
    assert len(versoes(saida, "2026-12-20")) == 1 and versoes(saida, "2026-12-21") == []
    fake.cai_apos = None
    fake.requisicoes.clear()

    r2 = CliRunner().invoke(app.app, args)

    assert r2.exit_code == 0, r2.output
    # a 20 já estava pronta e fechada (coletada depois de D+3): só 21 e 22 foram pedidas
    assert sorted({r["dataInicial"] for r in fake.requisicoes}) == [
        "20261221",
        "20261222",
    ]
    assert all(
        len(versoes(saida, d)) == 1 for d in ("2026-12-20", "2026-12-21", "2026-12-22")
    )


def test_backfill_para_pelo_prazo_sem_perder_o_feito(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    poe(fake, "2026-12-20", 2)
    saida = tmp_path / "raw"

    r = CliRunner().invoke(
        app.app,
        [
            "backfill",
            "contratos",
            "-o",
            str(saida),
            "--desde",
            "2026-12-20",
            "--ate",
            "2026-12-20",
            "--max-minutos",
            "0",
        ],
    )

    assert r.exit_code == 0, r.output
    assert versoes(saida, "2026-12-20") == [] and fake.paginas_pedidas() == 0


def test_backfill_recusa_data_mal_escrita(app: PncpFetcherApp, tmp_path: Path) -> None:
    r = CliRunner().invoke(
        app.app, ["backfill", "-o", str(tmp_path), "--desde", "20/12/2026"]
    )

    assert r.exit_code != 0


def test_check_pela_cli_mostra_o_plano_sem_requisicao(
    fake: FakePncp,
    app: PncpFetcherApp,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(catalog, "ate_ontem", lambda: dt.date(2026, 12, 24))
    monkeypatch.setenv("PNCP_JANELA_DIAS", "2")

    r = CliRunner().invoke(app.app, ["check", "contratos", "-o", str(tmp_path / "raw")])

    assert r.exit_code == 0, r.output
    assert "contratos_2026-12-24" in r.output and "contratos_2026-12-23" in r.output
    assert "contratos_2026-12-22" not in r.output  # fora da janela do sync
    assert fake.paginas_pedidas() == 0


def test_parada_por_sinal_e_por_prazo() -> None:
    import time

    from pncp_fetcher.plugin import Interrompido, Parada

    livre = Parada()
    livre.conferir()  # sem sinal nem prazo: não para
    por_sinal = Parada()
    por_sinal._tratar(15, None)
    with pytest.raises(Interrompido, match="sinal 15"):
        por_sinal.conferir()
    vencida = Parada(time.monotonic() - 1)
    with pytest.raises(Interrompido, match="prazo"):
        vencida.conferir()


def _backfill_com_falhas(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path, dias_ruins: set[str]
) -> tuple[int, Path]:
    """Backfill de 15 a 20/12/2026 em que só ``dias_ruins`` (``AAAA-MM-DD``) falham."""
    todos = [f"2026-12-{d}" for d in range(15, 21)]
    for dia in todos:
        poe(fake, dia, 2)
    fake.dias_com_erro = {d.replace("-", "") for d in dias_ruins}
    saida = tmp_path / "raw"
    args = ["backfill", "contratos", "-o", str(saida)]
    r = CliRunner().invoke(app.app, [*args, "--desde", todos[0], "--ate", todos[-1]])
    return r.exit_code, saida


def test_backfill_continua_quando_as_falhas_nao_sao_seguidas(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    # três falhas ao todo (15, 17 e 19), mas nunca duas em seguida: o dia 20 é coletado
    codigo, saida = _backfill_com_falhas(
        fake, app, tmp_path, {"2026-12-15", "2026-12-17", "2026-12-19"}
    )

    assert codigo == 1  # houve janela com falha
    assert [bool(versoes(saida, f"2026-12-{d}")) for d in range(15, 21)] == [
        False,
        True,
        False,
        True,
        False,
        True,
    ]


def test_backfill_para_depois_de_tres_falhas_seguidas(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    codigo, saida = _backfill_com_falhas(
        fake, app, tmp_path, {"2026-12-16", "2026-12-17", "2026-12-18"}
    )

    assert codigo == 1
    assert [bool(versoes(saida, f"2026-12-{d}")) for d in range(15, 21)] == [
        True,
        False,
        False,
        False,
        False,  # 19 não foi tentada
        False,  # nem a 20
    ]
    assert "20261219" not in {r["dataInicial"] for r in fake.requisicoes}


def test_janela_pulada_como_ja_pronta_nao_zera_as_falhas_seguidas(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    saida = tmp_path / "raw"
    poe(fake, "2026-12-17", 2)
    app.download_entry(janela("2026-12-17"), saida)  # a 17 já está pronta e fechada
    for dia in ("2026-12-15", "2026-12-16", "2026-12-18", "2026-12-19"):
        poe(fake, dia, 2)
    fake.dias_com_erro = {"20261215", "20261216", "20261218"}
    fake.requisicoes.clear()

    r = CliRunner().invoke(
        app.app,
        ["backfill", "contratos", "-o", str(saida)]
        + ["--desde", "2026-12-15", "--ate", "2026-12-19"],
    )

    # falhas na 15, 16 e 18, com a 17 (pulada) no meio: três seguidas, e a 19 fica
    assert r.exit_code == 1, r.output
    assert "20261219" not in {q["dataInicial"] for q in fake.requisicoes}
    assert versoes(saida, "2026-12-19") == []


def test_contador_de_falhas_seguidas_zera_a_cada_dataset(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    saida = tmp_path / "raw"
    for dia in ("2026-12-18", "2026-12-19", "2026-12-20"):
        poe(fake, dia, 2)
    # duas falhas no fim de contratacoes e uma no começo de contratos
    fake.dias_com_erro = {
        ("contratacoes/atualizacao", "20261219"),
        ("contratacoes/atualizacao", "20261220"),
        ("contratos/atualizacao", "20261218"),
    }

    r = CliRunner().invoke(
        app.app,
        ["backfill", "contratacoes", "contratos", "-o", str(saida)]
        + ["--desde", "2026-12-18", "--ate", "2026-12-20"],
    )

    assert r.exit_code == 1, r.output
    assert versoes(saida, "2026-12-19") != [] and versoes(saida, "2026-12-20") != []
