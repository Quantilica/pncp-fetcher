"""Coleta de uma janela diária, com checkpoint por página.

Uma janela é um dia (``dataInicial == dataFinal``) de um dataset. As contratações
exigem uma consulta por modalidade; os contratos, uma só. Cada página lida de um dia
**fechado** vai para o diretório de estado antes da seguinte
(``m<modalidade>-p<página>.json``, gravado de forma atômica). Se a execução cai no
meio, a seguinte relê essas páginas do disco e recomeça da primeira que falta. Quando
a janela termina, o bruto é gravado e o diretório de estado é apagado.

Duas regras mantêm o checkpoint honesto:

* só vale a página lida depois que o dia terminou (``coletado_em`` maior ou igual à
  meia-noite seguinte, em Brasília): uma página lida com o dia aberto não mostra o que
  ainda ia entrar na janela, e a pasta de estado dela é descartada. Uma página com mais
  de 12 h também não vale (a janela pode ter mudado e a coleta de outro dia não se
  mistura com a anterior);
* a janela só é dada como completa quando os registros distintos lidos somam o
  ``totalRegistros`` que a API declarou na primeira página de cada modalidade. Se a
  janela mudou durante a leitura (o que só acontece com o dia aberto, ou com uma
  atualização atrasada), a diferença fica registrada e a janela é lida de novo na
  próxima execução.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quantilica.core.dates import isoformat_utc
from quantilica.core.exceptions import FetchError

from .bruto import deduplicar
from .client import MAX_PAGINAS, PncpApi
from .constants import Familia, fim_do_dia

__all__ = ["Janela", "coletar_janela", "limpar_estado", "pasta_de_estado"]

logger = logging.getLogger(__name__)

VALIDADE_DA_PARTE = dt.timedelta(hours=12)
"""Uma página guardada há mais que isto não é reaproveitada: a janela pode ter mudado
(atualização atrasada) e uma coleta nova de outro dia não deve misturar páginas."""

ESTADO = ".coleta"
"""Pasta (oculta) do checkpoint dentro da saída; o conversor a ignora."""


@dataclass
class Janela:
    """O que a coleta de uma janela devolveu."""

    registros: list[dict[str, Any]] = field(default_factory=list)
    total_declarado: int = 0
    """Soma dos ``totalRegistros`` da primeira página de cada modalidade."""
    por_modalidade: dict[str, int] = field(default_factory=dict)
    """Registros lidos por modalidade (``"-"`` quando o endpoint não tem modalidade)."""
    duplicadas: int = 0
    requisicoes: int = 0
    paginas_reaproveitadas: int = 0

    @property
    def completa(self) -> bool:
        """Os registros distintos lidos fecham com o total que a API declarou."""
        return len(self.registros) == self.total_declarado


def pasta_de_estado(saida: Path, dataset_id: str, dia: dt.date) -> Path:
    """O diretório do checkpoint da janela (``<saída>/.coleta/<dataset>_<dia>``)."""
    return saida / ESTADO / f"{dataset_id}_{dia:%Y-%m-%d}"


def limpar_estado(estado: Path) -> None:
    """Apaga o checkpoint de uma janela já gravada."""
    shutil.rmtree(estado, ignore_errors=True)
    try:  # a pasta pai some quando a última janela termina
        estado.parent.rmdir()
    except OSError:
        pass


def _nome_da_parte(modalidade: int | None, pagina: int) -> str:
    return f"m{0 if modalidade is None else modalidade:02d}-p{pagina:05d}.json"


def _ler_parte(
    path: Path, fim: dt.datetime, agora: dt.datetime
) -> dict[str, Any] | None:
    """A parte gravada, ou ``None`` se não existe, está quebrada, é do dia aberto ou
    é velha demais (:data:`VALIDADE_DA_PARTE`)."""
    try:
        parte = json.loads(path.read_text(encoding="utf-8"))
        coletado = dt.datetime.fromisoformat(str(parte["coletado_em"]))
        if coletado.tzinfo is None:
            coletado = coletado.replace(tzinfo=dt.UTC)
        ok = (
            isinstance(parte["registros"], list)
            and coletado >= fim
            and agora - coletado < VALIDADE_DA_PARTE
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return parte if ok else None


def _gravar_parte(path: Path, parte: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(parte, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def coletar_janela(
    api: PncpApi,
    familia: Familia,
    dia: dt.date,
    modalidades: tuple[int, ...],
    *,
    estado: Path | None = None,
    agora: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    antes_de_cada: Callable[[], None] | None = None,
) -> Janela:
    """Todos os registros da janela do ``dia``.

    Args:
        api: A API (o cliente leva a política do host).
        familia: O dataset.
        dia: O dia da janela.
        modalidades: Códigos de modalidade (só para endpoints que exigem).
        estado: Diretório do checkpoint; ``None`` (dia aberto) não guarda páginas.
        agora: O relógio (os testes o trocam).
        antes_de_cada: Roda antes de cada requisição (ponto de parada de quem chama).

    Raises:
        FetchError: Falha da API depois das tentativas do cliente, ou paginação que
            não termina.
    """
    fim = fim_do_dia(dia)
    if estado is not None and estado.is_dir():
        # parte lida com o dia aberto não conta: recomeça o dia
        partes = sorted(estado.glob("m*-p*.json"))
        if any(_ler_parte(p, fim, agora()) is None for p in partes):
            limpar_estado(estado)
    janela = Janela()
    brutos: list[dict[str, Any]] = []
    alvos: tuple[int | None, ...] = modalidades if familia.por_modalidade else (None,)
    for modalidade in alvos:
        rotulo = "-" if modalidade is None else str(modalidade)
        lidos = 0
        for numero in range(1, MAX_PAGINAS + 1):
            parte = (
                _ler_parte(estado / _nome_da_parte(modalidade, numero), fim, agora())
                if estado is not None
                else None
            )
            if parte is not None:
                janela.paginas_reaproveitadas += 1
                registros: list[dict[str, Any]] = parte["registros"]
                total, paginas = (
                    int(parte["total_registros"]),
                    int(parte["total_paginas"]),
                )
            else:
                if antes_de_cada is not None:
                    antes_de_cada()
                pagina = api.pagina(familia, dia, numero, modalidade)
                registros, total, paginas = (
                    pagina.registros,
                    pagina.total_registros,
                    pagina.total_paginas,
                )
                janela.requisicoes += 1
                if estado is not None and (registros or numero == 1):
                    _gravar_parte(
                        estado / _nome_da_parte(modalidade, numero),
                        {
                            "coletado_em": isoformat_utc(agora()),
                            "total_registros": total,
                            "total_paginas": paginas,
                            "registros": registros,
                        },
                    )
            if numero == 1:
                janela.total_declarado += total
            brutos.extend(registros)
            lidos += len(registros)
            if numero >= paginas or not registros:
                break
        else:
            raise FetchError(
                f"{familia.dataset_id} {dia}: mais de {MAX_PAGINAS} páginas"
                f" (modalidade {rotulo})"
            )
        janela.por_modalidade[rotulo] = lidos
        logger.info(
            "[pncp] %s %s modalidade %s: %d registro(s)",
            familia.dataset_id,
            dia,
            rotulo,
            lidos,
        )
    janela.registros, janela.duplicadas = deduplicar(brutos)
    return janela
