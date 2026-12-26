"""Frescor da janela quando o dado foi apagado do disco e só o manifesto ficou.

Numa máquina de coleta o arquivo de dados some depois de enviado ao armazenamento e
resta o ``<nome>@<carimbo>.<ext>.manifest.json``. Ele prova a coleta: o ``sync`` não
refaz a janela fechada e o ``backfill`` relançado não a pede de novo. Tudo sem rede
(servidor falso).
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
from conftest import Relogio
from fake_pncp import FakePncp, contrato
from quantilica.core.manifests import read_manifest_sidecar
from test_sync import ENDPOINT, janela, poe, versoes
from typer.testing import CliRunner

from pncp_fetcher.bruto import (
    gravar_versao,
    ler_linhas,
    ultima_coleta,
    ultima_versao,
    verificado_em,
)
from pncp_fetcher.plugin import PncpFetcherApp

DIA = "2026-12-23"


def apagar_dados(saida: Path, dataset: str = "contratos") -> list[Path]:
    """Apaga os arquivos de dados e deixa os sidecars; devolve os sidecars."""
    pasta = saida / dataset
    for dado in pasta.glob("*.jsonl.gz"):
        dado.unlink()
    return sorted(pasta.glob("*.manifest.json"))


def coletar_e_apagar(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, saida: Path, *dias: str
) -> Path:
    """Coleta ``DIA`` em cada dia de ``dias`` (D+1, D+2...), apaga o dado e devolve
    o sidecar da última coleta."""
    poe(fake, DIA)
    caminho = Path()
    for d in dias:
        relogio.ir_para(d)
        caminho = app.download_entry(janela(DIA), saida)
    apagar_dados(saida)
    assert not caminho.exists()
    return caminho.with_name(caminho.name + ".manifest.json")


# -- sync ------------------------------------------------------------------------------


def test_janela_fechada_so_com_sidecar_nao_e_pedida_de_novo(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24", "2026-12-25")
    pedidas = fake.paginas_pedidas()

    for dia in ("2026-12-26", "2027-02-01"):
        relogio.ir_para(dia)
        caminho = app.download_entry(janela(DIA), tmp_path)
        assert app.download_skip_reason(janela(DIA), caminho) == "dia-fechado"

    assert fake.paginas_pedidas() == pedidas
    assert versoes(tmp_path, DIA) == []  # nada foi regravado
    item = app.check_entry(janela(DIA), tmp_path)
    assert (item.action, item.reason) == ("skip-up-to-date", "dia-fechado")
    assert item.local_exists is True


def test_janela_em_revisao_so_com_sidecar_e_refeita_sem_duplicar_versao(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    sidecar = coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24")
    assert sidecar.exists()
    relogio.agora += dt.timedelta(hours=10)  # ainda dentro das 20 h da conferência
    assert app.check_entry(janela(DIA), tmp_path).reason == "verificado-recentemente"
    pedidas = fake.paginas_pedidas()

    relogio.ir_para("2026-12-25")  # D+2: a janela volta a ser conferida
    item = app.check_entry(janela(DIA), tmp_path)
    assert (item.action, item.reason) == ("download", "revisita-da-janela")
    caminho = app.download_entry(janela(DIA), tmp_path)

    assert fake.paginas_pedidas() == pedidas + 1  # foi refeita
    # conteúdo igual ao do manifesto: nenhuma versão nova, só a conferência anotada
    assert caminho == sidecar.with_name(sidecar.name.removesuffix(".manifest.json"))
    assert app.download_skip_reason(janela(DIA), caminho) == "sem-mudanca"
    assert versoes(tmp_path, DIA) == []
    manifest = read_manifest_sidecar(caminho)
    assert manifest is not None
    assert verificado_em(manifest) == dt.datetime(2026, 12, 25, 7, tzinfo=dt.UTC)
    # e, conferida depois do prazo de revisão, a janela fecha
    assert app.check_entry(janela(DIA), tmp_path).reason == "dia-fechado"


def test_revisao_com_conteudo_novo_grava_versao_e_preserva_o_sidecar_antigo(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    antigo = coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24")
    registros = fake.dados[(ENDPOINT, "20261223", None)]
    registros[1] = contrato(2, DIA, atualizacao="2026-12-24T22:00:00")
    relogio.ir_para("2026-12-25")

    caminho = app.download_entry(janela(DIA), tmp_path)

    assert caminho.name == "contratos_2026-12-23@20261225.jsonl.gz"
    assert len(ler_linhas(caminho)) == 3
    assert antigo.exists()  # o manifesto da versão enviada não é tocado
    assert ultima_versao(caminho.parent, caminho.name) == caminho
    coleta = ultima_coleta(caminho.parent, caminho.name)
    assert coleta is not None and coleta.path == caminho and coleta.no_disco


def test_segunda_coleta_do_dia_com_conteudo_novo_nao_sobrescreve_o_sidecar(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    antigo = coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24")
    antes = antigo.read_bytes()
    fake.dados[(ENDPOINT, "20261223", None)].pop()  # o conteúdo mudou no mesmo dia

    caminho = app.download_entry(janela(DIA), tmp_path, force=True)

    assert "T" in caminho.name  # carimbo com hora: nome distinto do já enviado
    assert antigo.read_bytes() == antes


def test_zero_registros_com_so_sidecar_vigente_nao_grava_nada(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24")
    fake.dados.clear()
    relogio.ir_para("2026-12-25")

    from quantilica.core.exceptions import FetchError

    with pytest.raises(FetchError, match="zero registros"):
        app.download_entry(janela(DIA), tmp_path)

    assert versoes(tmp_path, DIA) == []


# -- backfill --------------------------------------------------------------------------


def test_backfill_relancado_com_todas_as_janelas_so_em_sidecar_nao_pede_nada(
    fake: FakePncp, app: PncpFetcherApp, tmp_path: Path
) -> None:
    dias = ("2026-12-20", "2026-12-21", "2026-12-22")
    for dia in dias:
        poe(fake, dia, 2)
    saida = tmp_path / "raw"
    args = ["backfill", "contratos", "-o", str(saida)]
    args += ["--desde", dias[0], "--ate", dias[-1]]
    r1 = CliRunner().invoke(app.app, args)
    assert r1.exit_code == 0, r1.output
    assert len(apagar_dados(saida)) == 3 and not list(
        (saida / "contratos").glob("*.gz")
    )
    fake.requisicoes.clear()

    r2 = CliRunner().invoke(app.app, args)

    assert r2.exit_code == 0, r2.output
    assert fake.requisicoes == []  # zero requisições à API
    resumo = json.loads(r2.output[r2.output.index("{") :])
    assert resumo["janelas_ja_prontas"] == 3 and resumo["janelas_coletadas"] == 0
    assert not list((saida / "contratos").glob("*.gz"))  # nada regravado


# -- sidecar que não prova coleta ------------------------------------------------------


def _sidecar_unico(saida: Path) -> Path:
    (sidecar,) = sorted((saida / "contratos").glob("*.manifest.json"))
    return sidecar


def test_sidecar_ilegivel_nao_faz_pular(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24", "2026-12-25")
    _sidecar_unico(tmp_path).write_text("{ isto não é json", encoding="utf-8")
    relogio.ir_para("2026-12-26")
    pedidas = fake.paginas_pedidas()

    item = app.check_entry(janela(DIA), tmp_path)
    assert (item.action, item.reason) == ("download", "not-present")
    caminho = app.download_entry(janela(DIA), tmp_path)

    assert fake.paginas_pedidas() > pedidas and caminho.exists()


def test_sidecar_sem_completa_nao_faz_pular(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24", "2026-12-25")
    sidecar = _sidecar_unico(tmp_path)
    dados = json.loads(sidecar.read_text(encoding="utf-8"))
    del dados["metadata"]["completa"]
    sidecar.write_text(json.dumps(dados), encoding="utf-8")
    relogio.ir_para("2026-12-26")

    assert app.check_entry(janela(DIA), tmp_path).action == "download"
    assert (
        ultima_coleta(sidecar.parent, "contratos_2026-12-23@20261226.jsonl.gz") is None
    )


def test_sidecar_com_completa_falso_so_vale_por_uma_hora(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24")
    sidecar = _sidecar_unico(tmp_path)
    dados = json.loads(sidecar.read_text(encoding="utf-8"))
    dados["metadata"]["completa"] = False
    sidecar.write_text(json.dumps(dados), encoding="utf-8")

    assert app.check_entry(janela(DIA), tmp_path).reason == "verificado-recentemente"
    relogio.agora += dt.timedelta(hours=2)
    assert app.check_entry(janela(DIA), tmp_path).action == "download"


def test_sidecar_sem_data_de_conferencia_nao_faz_pular(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24", "2026-12-25")
    sidecar = _sidecar_unico(tmp_path)
    dados = json.loads(sidecar.read_text(encoding="utf-8"))
    dados["fetched_at"] = None
    dados["metadata"].pop("verificado_em", None)
    sidecar.write_text(json.dumps(dados), encoding="utf-8")
    relogio.ir_para("2026-12-26")

    assert app.check_entry(janela(DIA), tmp_path).action == "download"


# -- versão mais recente: dado de um carimbo, sidecar órfão de outro ------------------


def _gravar(destino: Path, dia: str, n: int, agora: dt.datetime) -> None:
    gravar_versao(
        destino,
        [contrato(i, dia) for i in range(1, n + 1)],
        dataset_id="contratos",
        url="https://exemplo.invalid/",
        source_id="pncp",
        producer="teste",
        metadata={"completa": True},
        agora=agora,
    )


def test_ultima_coleta_pega_o_sidecar_orfao_mais_novo_que_o_dado(
    tmp_path: Path,
) -> None:
    pasta = tmp_path / "contratos"
    velho = pasta / f"contratos_{DIA}@20261224.jsonl.gz"
    novo = pasta / f"contratos_{DIA}@20261225.jsonl.gz"
    pasta.mkdir()
    _gravar(velho, DIA, 2, dt.datetime(2026, 12, 24, 12, tzinfo=dt.UTC))
    _gravar(novo, DIA, 3, dt.datetime(2026, 12, 25, 12, tzinfo=dt.UTC))
    novo.unlink()

    coleta = ultima_coleta(pasta, velho.name)

    assert coleta is not None
    assert (coleta.path, coleta.no_disco) == (novo, False)
    assert coleta.manifest is not None and coleta.manifest.metadata["linhas"] == 3
    # quem lê dado continua vendo só o arquivo que existe
    assert ultima_versao(pasta, velho.name) == velho


def test_ultima_coleta_prefere_o_dado_mais_novo_que_o_sidecar_orfao(
    tmp_path: Path,
) -> None:
    pasta = tmp_path / "contratos"
    velho = pasta / f"contratos_{DIA}@20261224.jsonl.gz"
    novo = pasta / f"contratos_{DIA}@20261225.jsonl.gz"
    pasta.mkdir()
    _gravar(velho, DIA, 2, dt.datetime(2026, 12, 24, 12, tzinfo=dt.UTC))
    _gravar(novo, DIA, 3, dt.datetime(2026, 12, 25, 12, tzinfo=dt.UTC))
    velho.unlink()

    coleta = ultima_coleta(pasta, novo.name)

    assert coleta is not None and (coleta.path, coleta.no_disco) == (novo, True)


def test_ultima_coleta_nao_mistura_janelas_nem_datasets(tmp_path: Path) -> None:
    pasta = tmp_path / "contratos"
    pasta.mkdir()
    outra = pasta / "contratos_2026-12-22@20261225.jsonl.gz"
    _gravar(outra, "2026-12-22", 1, dt.datetime(2026, 12, 25, 12, tzinfo=dt.UTC))
    outra.unlink()

    assert ultima_coleta(pasta, f"contratos_{DIA}@20261225.jsonl.gz") is None
    assert ultima_coleta(tmp_path / "nao-existe", "x@20261225.jsonl.gz") is None


def test_sidecar_orfao_mais_novo_decide_o_frescor_apesar_do_dado_velho(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    poe(fake, DIA)
    relogio.ir_para("2026-12-24")
    velho = app.download_entry(janela(DIA), tmp_path)  # conferida a D+1: não fecha
    # a coleta de D+2 já foi enviada e apagada; o dado de D+1 ficou esquecido
    novo = velho.with_name(f"contratos_{DIA}@20261226.jsonl.gz")
    manifest = read_manifest_sidecar(velho)
    assert manifest is not None
    dados = json.loads(velho.with_name(velho.name + ".manifest.json").read_text())
    dados["path"] = novo.name
    dados["fetched_at"] = "2026-12-26T07:00:00Z"
    dados["metadata"]["verificado_em"] = "2026-12-26T07:00:00Z"
    novo.with_name(novo.name + ".manifest.json").write_text(json.dumps(dados))
    relogio.ir_para("2026-12-27")
    pedidas = fake.paginas_pedidas()

    item = app.check_entry(janela(DIA), tmp_path)

    assert (item.action, item.reason) == ("skip-up-to-date", "dia-fechado")
    assert Path(item.local_path) == novo
    assert fake.paginas_pedidas() == pedidas


# -- checkpoint por página -------------------------------------------------------------


def test_retomada_de_janela_interrompida_continua_igual_com_sidecar_antigo(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24")
    fake.dados[(ENDPOINT, "20261223", None)] = [
        contrato(n, DIA) for n in range(1, 1201)
    ]
    relogio.ir_para("2026-12-25")  # a janela volta a ser conferida
    fake.cai_apos = fake.normais + 2
    from quantilica.core.exceptions import FetchError

    with pytest.raises(FetchError):
        app.download_entry(janela(DIA), tmp_path)
    assert (tmp_path / ".coleta" / "contratos_2026-12-23").is_dir()
    fake.cai_apos = None
    fake.requisicoes.clear()

    caminho = app.download_entry(janela(DIA), tmp_path)

    assert [r["pagina"] for r in fake.requisicoes] == ["3"]
    assert len(ler_linhas(caminho)) == 1200
    assert not (tmp_path / ".coleta").exists()


# -- o que lê dado não passa a ver o sidecar ------------------------------------------


def test_lake_e_inventario_ignoram_sidecar_sem_dado(
    fake: FakePncp, app: PncpFetcherApp, relogio: Relogio, tmp_path: Path
) -> None:
    lake = pytest.importorskip("pncp_fetcher.lake")
    coletar_e_apagar(fake, app, relogio, tmp_path, "2026-12-24")

    inventario = lake.converter.inventory(tmp_path)

    assert [p.path.name for p in inventario] == []
    resultado = lake.converter.convert(tmp_path, tmp_path / "lake")
    assert resultado.converted == 0


# -- carimbo com hora: dia do destino, hora de Brasília ------------------------------


def test_carimbo_com_hora_usa_o_dia_do_destino_e_a_hora_de_brasilia(
    tmp_path: Path,
) -> None:
    pasta = tmp_path / "contratos"
    pasta.mkdir()
    # 26/12 09:00 em Brasília: a coleta do dia, depois enviada e apagada
    a = pasta / f"contratos_{DIA}@20261226.jsonl.gz"
    _gravar(a, DIA, 2, dt.datetime(2026, 12, 26, 12, tzinfo=dt.UTC))
    a.unlink()
    # 26/12 22:30 em Brasília (27/12 01:30 UTC), conteúdo novo: o dia do destino é 26
    b = _gravar_e_devolver(
        pasta / a.name, 3, dt.datetime(2026, 12, 27, 1, 30, tzinfo=dt.UTC)
    )
    assert b.name == f"contratos_{DIA}@20261226T223000.jsonl.gz"
    b.unlink()
    # 27/12 10:00 em Brasília, conteúdo novo: o nome do dia seguinte
    c = _gravar_e_devolver(
        pasta / f"contratos_{DIA}@20261227.jsonl.gz",
        4,
        dt.datetime(2026, 12, 27, 13, tzinfo=dt.UTC),
    )

    coleta = ultima_coleta(pasta, a.name)

    assert coleta is not None and coleta.path == c
    assert coleta.manifest is not None and coleta.manifest.metadata["linhas"] == 4


def test_carimbo_do_dia_ordena_antes_do_com_hora_e_o_dia_seguinte_depois(
    tmp_path: Path,
) -> None:
    from pncp_fetcher.bruto import _carimbo

    base = Path(f"contratos_{DIA}")
    ordem = [
        base.with_name(f"{base.name}@20261226.jsonl.gz"),
        base.with_name(f"{base.name}@20261226T013000.jsonl.gz"),
        base.with_name(f"{base.name}@20261226T223000.jsonl.gz"),
        base.with_name(f"{base.name}@20261227.jsonl.gz"),
    ]
    assert sorted(ordem, key=_carimbo) == ordem


def _gravar_e_devolver(destino: Path, n: int, agora: dt.datetime) -> Path:
    return gravar_versao(
        destino,
        [contrato(i, DIA) for i in range(1, n + 1)],
        dataset_id="contratos",
        url="https://exemplo.invalid/",
        source_id="pncp",
        producer="teste",
        metadata={"completa": True},
        agora=agora,
    ).path
