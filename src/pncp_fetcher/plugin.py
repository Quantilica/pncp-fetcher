"""Typer plugin for quantilica-cli integration."""

from __future__ import annotations

import datetime as dt
import json
import logging
import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, cast

import typer
from quantilica.cli.sdk import CheckPlanItem, FetcherApp, make_resolve_groups
from quantilica.core.exceptions import FetchError
from quantilica.core.http import HttpClient
from quantilica.core.manifests import read_manifest_sidecar
from quantilica.core.registry import FetcherInfo
from quantilica.core.sync import FreshnessPolicy

from .bruto import gravar_versao, ultima_coleta, verificado_em
from .catalog import GROUP_ALIASES, GROUPS, dias, entrada, list_datasets
from .client import PncpApi, pncp_client
from .coleta import coletar_janela, limpar_estado, pasta_de_estado
from .constants import (
    FAMILIAS,
    INICIO,
    ate_ontem,
    familia_de,
    fim_do_dia,
    hoje_em_brasilia,
    modalidades,
    revisar_dias,
)
from .storage import DataRepository

__all__ = ["JANELA_VERIFICACAO", "PncpFetcherApp", "app", "fetcher"]

_DEFAULT_OUTPUT = Path("/data/pncp")

JANELA_VERIFICACAO = dt.timedelta(hours=20)
"""Uma janela conferida depois de fechar há menos que isto não é pedida de novo (uma
coleta por dia é o ritmo da fonte)."""
JANELA_INCOMPLETA = dt.timedelta(hours=1)
"""Idem para uma janela cujos registros lidos não fecharam com o total declarado."""

RAZAO_RECENTE = "verificado-recentemente"
RAZAO_FECHADO = "dia-fechado"
RAZAO_ABERTO = "dia-aberto"
RAZAO_SEM_MUDANCA = "sem-mudanca"

logger = logging.getLogger(__name__)


def path_builder(
    output_dir: Path, entry: dict[str, Any], last_modified: dt.date | None
) -> Path:
    """Build local storage path for a dataset entry."""
    return DataRepository(output_dir).path_for_entry(entry, last_modified=last_modified)


def dia_da_entrada(entry: dict[str, Any]) -> dt.date:
    """O dia da janela de uma entrada do catálogo."""
    return dt.date(int(entry["year"]), int(entry["month"]), int(entry["day"]))


class Interrompido(Exception):
    """A coleta foi interrompida por sinal ou por prazo, entre duas requisições."""


class Parada:
    """Pedido de parada (sinal ou prazo), conferido antes de cada página."""

    def __init__(self, prazo: float | None = None) -> None:
        self.prazo = prazo
        self.sinal: int | None = None

    def conferir(self) -> None:
        """Levanta :class:`Interrompido` se pediram para parar."""
        if self.sinal is not None:
            raise Interrompido(f"sinal {self.sinal}")
        if self.prazo is not None and time.monotonic() >= self.prazo:
            raise Interrompido("prazo esgotado")

    def _tratar(self, signum: int, _frame: Any) -> None:
        self.sinal = signum

    def instalar(self) -> dict[int, Any]:
        """Instala os tratadores e devolve os antigos."""
        antigos: dict[int, Any] = {}
        if threading.current_thread() is not threading.main_thread():
            return antigos
        for sig in (signal.SIGTERM, signal.SIGINT):
            antigos[sig] = signal.signal(sig, self._tratar)
        return antigos


class PncpFetcherApp(FetcherApp):
    """``FetcherApp`` da API de consulta do PNCP.

    A API não tem ``HEAD`` útil nem ``ETag``: o ``check`` decide pelo bruto local, sem
    requisição, e o ``download_entry`` coleta a janela do dia (com checkpoint por
    página) e só guarda versão nova quando o conteúdo mudou.

    * A prova de que a janela foi coletada é o manifesto ao lado do dado; o dado pode
      já ter sido apagado do disco (:func:`pncp_fetcher.bruto.ultima_coleta`).
    * Dia aberto (hoje) nunca é coletado pelo ``sync``.
    * Janela completa e conferida depois de ``revisar_dias`` dias além do fim do dia
      está **fechada** e não é rebaixada mais.
    * Antes disso, a janela é conferida de novo no máximo uma vez a cada 20 h, para
      pegar atualização que chegou atrasada.
    * O ritmo é do host, não da máquina: o ``sync`` baixa uma janela por vez, qualquer
      que seja ``--workers``.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.agora: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)
        self.parada: Parada | None = None
        self._lock = threading.Lock()
        self._pulados: dict[Path, str] = {}

    def api(self) -> PncpApi:
        """A API pelo cliente HTTP corrente."""
        return PncpApi(cast(HttpClient, self.client))

    # -- frescor -------------------------------------------------------------

    def _fechada(
        self, dia: dt.date, concluida: dt.datetime | None, completa: bool
    ) -> bool:
        if not completa or concluida is None:
            return False
        return concluida >= fim_do_dia(dia) + dt.timedelta(days=revisar_dias())

    def _razao_de_pular(self, entry: dict[str, Any], output_dir: Path) -> str | None:
        if not entry.get("download", True):
            return f"nao-baixa: {entry.get('download_note') or 'fora do sync'}"
        agora = self.agora()
        dia = dia_da_entrada(entry)
        if agora < fim_do_dia(dia):
            return RAZAO_ABERTO
        modelo = self.path_builder(output_dir, entry, None)
        # O dado pode ter sido apagado depois de enviado ao armazenamento: o manifesto
        # que ficou ao lado prova a coleta do mesmo jeito.
        versao = ultima_coleta(modelo.parent, modelo.name)
        manifest = versao.manifest if versao is not None else None
        conferido = verificado_em(manifest) if manifest is not None else None
        if manifest is None or conferido is None:
            return None
        completa = bool(manifest.metadata.get("completa"))
        if self._fechada(dia, conferido, completa):
            return RAZAO_FECHADO
        if conferido < fim_do_dia(dia):
            return None  # conferida com o dia aberto: não vale
        janela = JANELA_VERIFICACAO if completa else JANELA_INCOMPLETA
        return RAZAO_RECENTE if agora - conferido < janela else None

    def check_entry(self, entry: dict[str, Any], output_dir: Path) -> CheckPlanItem:
        """Veredito sem requisição: pelo bruto local (ver a docstring da classe)."""
        eid = str(entry.get("id", "unknown"))
        local = self.path_builder(output_dir, entry, None)
        existente = ultima_coleta(local.parent, local.name)
        razao_pular = self._razao_de_pular(entry, output_dir)
        if razao_pular:
            acao, razao = "skip-up-to-date", razao_pular
        elif existente is None:
            acao, razao = "download", "not-present"
        else:
            acao, razao = "download", "revisita-da-janela"
        return CheckPlanItem(
            dataset=str(entry.get("group") or eid),
            id=eid,
            url=str(entry["url"]),
            partition=f"{dia_da_entrada(entry):%Y-%m-%d}",
            local_path=str(existente.path if existente else local),
            remote_etag=None,
            remote_last_modified=None,
            remote_size=None,
            local_exists=existente is not None,
            action=acao,
            reason=razao,
            entry=dict(entry),
        )

    # -- sync ----------------------------------------------------------------

    def _list_catalog(
        self, target_groups: list[str], **opcoes: Any
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """As janelas do ``sync`` e do ``check``: só as marcadas com ``download``.

        O ``list`` mostra o catálogo inteiro (1.450 dias por dataset); o ``sync`` e o
        ``check`` só tratam os últimos ``PNCP_JANELA_DIAS``, para que o resumo e o plano
        de uma execução diária não levem mais de mil entradas que nunca baixam.
        ``opcoes`` segue para a base: o ``check`` do ``quantilica-cli`` 0.38.1 em diante
        passa ``tolerant``, que as versões anteriores não têm.
        """
        entradas, vazios = super()._list_catalog(target_groups, **opcoes)
        return [e for e in entradas if e.get("download", True)], vazios

    def download_datasets(
        self,
        entries: list[dict[str, Any]],
        output_dir: Path,
        workers: int = 1,
        *,
        force: bool = False,
    ) -> tuple[int, int, list[tuple[str, str]]]:
        """Uma janela por vez: o limite de taxa é do host; ``--workers`` não o muda."""
        if workers > 1:
            logger.info("[pncp] --workers=%d ignorado: uma janela por vez", workers)
        if force:
            return super().download_datasets(entries, output_dir, workers=1, force=True)
        return super().download_datasets(entries, output_dir, workers=1)

    def download_entry(
        self,
        entry: dict[str, Any],
        output_dir: Path,
        *,
        dry_run: bool = False,
        progress: Any = None,
        force: bool = False,
    ) -> Path:
        """Coleta a janela do dia e grava o JSONL se o dado mudou."""
        inicio = self.agora()
        destino = self.path_builder(output_dir, entry, hoje_em_brasilia(inicio))
        if dry_run:
            return destino
        if not entry.get("download", True):
            return destino
        dia = dia_da_entrada(entry)
        modelo = self.path_builder(output_dir, entry, None)
        vigente = ultima_coleta(modelo.parent, modelo.name)
        anterior = vigente.path if vigente is not None else None
        if not force:
            razao = self._razao_de_pular(entry, output_dir)
            if razao:
                with self._lock:
                    self._pulados[anterior or destino] = razao
                return anterior or destino
        if progress is not None:
            progress(0, 0)
        familia = familia_de(str(entry["group"]))
        fechado = inicio >= fim_do_dia(dia)
        estado = (
            pasta_de_estado(output_dir, familia.dataset_id, dia) if fechado else None
        )
        janela = coletar_janela(
            self.api(),
            familia,
            dia,
            modalidades(),
            estado=estado,
            agora=self.agora,
            antes_de_cada=self.parada.conferir if self.parada else None,
        )
        self._guardar_zero(entry, anterior, janela.registros)
        gravado = gravar_versao(
            destino,
            janela.registros,
            dataset_id=familia.dataset_id,
            url=str(entry["url"]),
            source_id=self.source_id,
            producer=self.name,
            metadata={
                "janela": f"{dia:%Y-%m-%d}",
                "total_declarado": janela.total_declarado,
                "completa": janela.completa and fechado,
                "por_modalidade": janela.por_modalidade,
                "duplicadas_descartadas": janela.duplicadas,
                "requisicoes": janela.requisicoes,
                "paginas_reaproveitadas": janela.paginas_reaproveitadas,
            },
            agora=inicio,
        )
        if estado is not None:
            limpar_estado(estado)
        if not janela.completa:
            logger.warning(
                "[pncp] %s: %d registro(s) lido(s) para %d declarado(s); "
                "a janela será lida de novo",
                entry["id"],
                len(janela.registros),
                janela.total_declarado,
            )
        if gravado.status == "unchanged":
            with self._lock:
                self._pulados[gravado.path] = RAZAO_SEM_MUDANCA
        elif progress is not None:
            tamanho = gravado.path.stat().st_size
            progress(tamanho, tamanho)
        return gravado.path

    def _guardar_zero(
        self, entry: dict[str, Any], anterior: Path | None, rows: list[dict[str, Any]]
    ) -> None:
        """Recusa a resposta vazia quando a versão vigente tem registros."""
        if rows or anterior is None:
            return
        manifest = read_manifest_sidecar(anterior)
        antes = int(manifest.metadata.get("linhas", 0)) if manifest else 0
        if antes:
            raise FetchError(
                f"{entry['id']}: a fonte devolveu zero registros e a versão vigente "
                f"tem {antes}; mantida"
            )

    def download_skip_reason(self, entry: dict[str, Any], path: Path) -> str | None:
        """Janela que não baixou nada novo não conta como baixada."""
        if not entry.get("download", True):
            return str(entry.get("download_note") or "nao-baixa")
        with self._lock:
            return self._pulados.pop(Path(path), None)


resolve_groups = make_resolve_groups(GROUPS, GROUP_ALIASES)

fetcher = PncpFetcherApp(
    name="pncp",
    help=(
        "Coletor e conversor Lake Hive dos dados abertos do PNCP "
        "(Portal Nacional de Contratações Públicas): contratações e "
        "contratos"
    ),
    info=FetcherInfo(
        id="pncp",
        nome="Portal Nacional de Contratações Públicas",
        orgao=(
            "Ministério da Gestão e da Inovação em Serviços Públicos "
            "(MGI), Portal Nacional de Contratações Públicas (PNCP)"
        ),
        licenca=(
            "Sem licença declarada; dados públicos pela Lei 12.527/2011 "
            "(LAI) e Decreto 8.777/2016"
        ),
        homepage="https://pncp.gov.br/",
        cadencia="daily",
        dominio="fiscal",
    ),
    groups_dict=GROUPS,
    aliases_dict={alias: [canon] for alias, canon in GROUP_ALIASES.items()},
    list_datasets=list_datasets,
    path_builder=path_builder,
    default_output=_DEFAULT_OUTPUT,
    client=pncp_client(),
    freshness_policy=FreshnessPolicy.REMOTE_ONLY,
    default_modified_source="coleta",
)
fetcher.resolve_groups = make_resolve_groups(
    GROUPS, {a: [c] for a, c in GROUP_ALIASES.items()}
)


def convert(
    input_dir: Path,
    lake_dir: Path,
    *,
    dataset: list[str] | None = None,
    force: bool = False,
) -> Any:
    """Converte arquivos brutos de pncp para o lake Hive (Parquet)."""
    try:
        from pncp_fetcher import lake
    except ImportError as exc:
        # Segue ImportError: é o que o `convert` e o `pipeline` do SDK tratam (saída 1
        # com a instrução de instalação); outro tipo escaparia com traceback.
        raise ImportError(
            "Conversão para o lake requer o extra 'analysis'. "
            "Instale com: quantilica install pncp --extra analysis"
        ) from exc
    return lake.converter.convert(input_dir, lake_dir, datasets=dataset, force=force)


fetcher.command_convert(convert)
fetcher.command_pipeline(convert)


def _data(texto: str | None, padrao: dt.date, opcao: str) -> dt.date:
    if texto is None:
        return padrao
    try:
        return dt.date.fromisoformat(texto)
    except ValueError:
        raise typer.BadParameter(f"{opcao}: use AAAA-MM-DD (veio {texto!r})") from None


@fetcher.app.command("backfill", help="Carga histórica por janela diária, retomável")
def backfill(
    dataset: Annotated[
        list[str] | None,
        typer.Argument(help="Datasets (padrão: contratacoes e contratos)."),
    ] = None,
    output: Annotated[
        Path | None, typer.Option("-o", "--output", help="Diretório de saída")
    ] = None,
    desde: Annotated[
        str | None,
        typer.Option("--desde", help=f"Primeiro dia (AAAA-MM-DD; padrão {INICIO})"),
    ] = None,
    ate: Annotated[
        str | None,
        typer.Option("--ate", help="Último dia (AAAA-MM-DD; padrão: ontem)"),
    ] = None,
    max_minutos: Annotated[
        float | None,
        typer.Option(
            "--max-minutos", help="Para ao fim da página em curso depois de N min"
        ),
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", help="Logs detalhados")] = False,
) -> None:
    """Coleta, dia a dia, as janelas de ``--desde`` a ``--ate`` (uma por vez).

    O estado é o próprio acervo: uma janela já fechada é pulada e uma janela
    interrompida recomeça da página em que parou (``<saída>/.coleta/``). Saída 0:
    carga completa ou fatia terminada (``--max-minutos``, ``SIGTERM``); 130: ``SIGINT``;
    1: janela com falha.
    """
    from quantilica.cli.sdk import get_console

    console = get_console()
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    saida = output or _DEFAULT_OUTPUT
    primeiro = _data(desde, INICIO, "--desde")
    ultimo = _data(ate, ate_ontem(), "--ate")
    nomes = dataset or [f.dataset_id for f in FAMILIAS]
    desconhecidos = [n for n in nomes if n not in GROUPS]
    if desconhecidos:
        console.print(f"[red]Erro:[/red] dataset(s) desconhecido(s): {desconhecidos}")
        raise typer.Exit(2)
    parada = Parada(
        None if max_minutos is None else time.monotonic() + 60 * max_minutos
    )
    fetcher.parada = parada
    antigos = parada.instalar()
    feitas = puladas = seguidas = 0
    falhas: list[tuple[str, str]] = []
    try:
        for nome in nomes:
            familia = familia_de(nome)
            seguidas = 0  # cada dataset recomeça a contagem
            for dia in dias(primeiro, ultimo):
                parada.conferir()
                e = entrada(familia, dia, baixa=True).to_dict()
                razao = fetcher._razao_de_pular(e, saida)
                if razao:
                    puladas += 1
                    continue
                try:
                    fetcher.download_entry(e, saida)
                    feitas += 1
                    seguidas = 0
                    console.print(f"{e['id']}: ok")
                except Interrompido:
                    raise
                except FetchError as exc:
                    falhas.append((str(e["id"]), str(exc)))
                    seguidas += 1
                    console.print(f"[red]{e['id']}:[/red] {exc}")
                    if seguidas >= 3:
                        raise Interrompido("três janelas seguidas com falha") from None
    except Interrompido as exc:
        console.print(f"[yellow]Parada:[/yellow] {exc}")
    finally:
        fetcher.parada = None
        for sig, antigo in antigos.items():
            signal.signal(sig, antigo)
    resumo = {
        "saida": str(saida),
        "janelas_coletadas": feitas,
        "janelas_ja_prontas": puladas,
        "janelas_com_falha": len(falhas),
        "parada_por_sinal": parada.sinal,
    }
    console.print_json(json.dumps(resumo))
    if parada.sinal == signal.SIGINT:
        raise typer.Exit(130)
    if falhas:
        raise typer.Exit(1)


app = fetcher.app
