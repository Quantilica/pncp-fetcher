"""Gravação do bruto: JSONL determinístico, uma versão nova só se o dado mudou.

O bruto de uma janela é o que a API devolveu, um registro por linha, sem tirar nem
renomear campo (os objetos aninhados seguem aninhados). Os registros saem ordenados
pelo texto da linha e o ``gzip`` não leva data, então o mesmo conjunto de registros dá
sempre os mesmos bytes. O único tratamento é tirar a repetição: o mesmo registro
(``numeroControlePNCP``) que a paginação entrega duas vezes, quando a janela muda
durante a leitura, fica uma vez só, com a ``dataAtualizacaoGlobal`` mais nova.

Como a API não manda ``ETag`` nem ``Last-Modified``, o carimbo ``@AAAAMMDD`` é o dia da
coleta e a decisão de guardar vem do conteúdo: o hash das linhas (sem a compressão) é
comparado com o da versão vigente. Igual: a cópia nova não é gravada e o manifesto da
vigente anota a reverificação em ``metadata["verificado_em"]``. Diferente: a versão nova
fica ao lado da anterior (nada se apaga) e o lake passa a ler a nova.
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from quantilica.core.dates import isoformat_utc
from quantilica.core.lake import file_key
from quantilica.core.manifests import (
    DownloadManifest,
    SourceMetadata,
    read_manifest_sidecar,
    write_manifest_sidecar,
)
from quantilica.core.sidecar import manifest_sidecar_path

from .constants import BRT

__all__ = [
    "CHAVE",
    "NORMALIZER",
    "Gravacao",
    "VersaoColetada",
    "deduplicar",
    "gravar_versao",
    "ler_linhas",
    "serializar",
    "texto_da_linha",
    "ultima_coleta",
    "ultima_versao",
    "verificado_em",
]

NORMALIZER = "pncp-linhas-v1"
"""Gravado em ``DownloadManifest.normalizer`` junto do ``content_sha256``."""

CHAVE = "numeroControlePNCP"
"""Campo que identifica um registro (nas duas famílias)."""
ATUALIZACAO = "dataAtualizacaoGlobal"

SUFIXO_MANIFESTO = ".manifest.json"

_CARIMBO = re.compile(r"@(\d{8})(?:T(\d{6}))?")
BLOCO = 20_000

Status = Literal["created", "updated", "unchanged"]


def texto_da_linha(row: Mapping[str, Any] | str) -> str:
    """O registro em JSON compacto (UTF-8); o texto já serializado passa como está."""
    if isinstance(row, str):
        return row
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def deduplicar(rows: Iterable[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Um registro por ``numeroControlePNCP``, o de maior ``dataAtualizacaoGlobal``.

    Num empate fica o último lido. Registro sem chave não se repete e passa como veio.

    Returns:
        Os registros, na ordem da primeira leitura de cada chave, e quantos foram
        descartados por repetição.
    """
    por_chave: dict[str, dict[str, Any]] = {}
    sem_chave: list[dict[str, Any]] = []
    descartados = 0
    for row in rows:
        chave = row.get(CHAVE)
        if chave is None:
            sem_chave.append(dict(row))
            continue
        atual = por_chave.get(str(chave))
        if atual is None:
            por_chave[str(chave)] = dict(row)
            continue
        descartados += 1
        if str(row.get(ATUALIZACAO) or "") >= str(atual.get(ATUALIZACAO) or ""):
            por_chave[str(chave)] = dict(row)
    return [*por_chave.values(), *sem_chave], descartados


def serializar(rows: Iterable[Mapping[str, Any] | str]) -> bytes:
    """Os registros em JSONL, ordenados pelo texto da linha (UTF-8, sem espaços)."""
    textos = sorted(texto_da_linha(r) for r in rows)
    return ("\n".join(textos) + "\n").encode("utf-8") if textos else b""


def ler_linhas(path: Path) -> list[dict[str, Any]]:
    """Os registros de um bruto (``.jsonl`` ou ``.jsonl.gz``)."""
    aberto = gzip.open if path.name.endswith(".gz") else open
    with aberto(path, "rt", encoding="utf-8") as fh:
        return [json.loads(linha) for linha in fh if linha.strip()]


def _gravar_comprimido(tmp: Path, textos: Sequence[str]) -> str:
    """Grava ``textos`` (já ordenados) em ``tmp`` e devolve o sha256 do conteúdo."""
    digest = hashlib.sha256()
    tmp.parent.mkdir(parents=True, exist_ok=True)
    with open(tmp, "wb") as fh:
        with gzip.GzipFile(
            filename="", fileobj=fh, mode="wb", mtime=0, compresslevel=6
        ) as gz:
            for i in range(0, len(textos), BLOCO):
                bloco = ("\n".join(textos[i : i + BLOCO]) + "\n").encode("utf-8")
                gz.write(bloco)
                digest.update(bloco)
        fh.flush()
        os.fsync(fh.fileno())
    return digest.hexdigest()


def _hash_do_arquivo(path: Path) -> str:
    aberto = gzip.open if path.name.endswith(".gz") else open
    h = hashlib.sha256()
    with aberto(path, "rb") as fh:
        for bloco in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _carimbo(path: Path) -> str:
    achado = _CARIMBO.search(path.name)
    return f"{achado[1]}{achado[2] or '000000'}" if achado else ""


def ultima_versao(diretorio: Path, nome: str) -> Path | None:
    """A versão mais recente do arquivo lógico de ``nome`` em ``diretorio``."""
    if not diretorio.is_dir():
        return None
    chave = file_key(nome)
    candidatos = [
        p
        for p in diretorio.iterdir()
        if p.is_file()
        and not p.name.endswith((".manifest.json", ".tmp"))
        and not p.name.startswith(".")
        and file_key(p.name) == chave
    ]
    return max(candidatos, key=_carimbo, default=None)


@dataclass(frozen=True)
class VersaoColetada:
    """A coleta mais recente de uma janela, com o dado no disco ou só o manifesto.

    Numa máquina que apaga o dado depois de enviá-lo ao armazenamento, o que resta de
    uma coleta é o sidecar ``<nome>@<carimbo>.<ext>.manifest.json``: ele continua
    provando que a janela foi lida e quando foi conferida.
    """

    path: Path
    """Caminho do dado (existe só se ``no_disco``)."""
    manifest: DownloadManifest | None
    """O manifesto; ``None`` só para dado no disco sem sidecar legível."""
    no_disco: bool
    """Se o arquivo de dados existe. ``False``: só o sidecar ficou."""


def _sidecar_orfao(path: Path, chave: str) -> tuple[Path, DownloadManifest] | None:
    """O dado e o manifesto de um sidecar sem dado da chave lógica ``chave``.

    Só vale como prova de coleta o sidecar legível e com ``completa`` no ``metadata``
    (o campo que :mod:`pncp_fetcher.plugin` grava a cada coleta); outro JSON qualquer
    com esse sufixo é ignorado.
    """
    if not path.name.endswith(SUFIXO_MANIFESTO) or path.name.startswith("."):
        return None
    alvo = path.with_name(path.name.removesuffix(SUFIXO_MANIFESTO))
    if alvo.name.endswith(".tmp") or file_key(alvo.name) != chave or alvo.exists():
        return None
    manifest = read_manifest_sidecar(alvo)
    if manifest is None or "completa" not in manifest.metadata:
        return None
    return alvo, manifest


def ultima_coleta(diretorio: Path, nome: str) -> VersaoColetada | None:
    """A coleta mais recente do arquivo lógico de ``nome``, mesmo sem o dado no disco.

    Considera os arquivos de dados (como :func:`ultima_versao`) e também os sidecars
    cujo dado não está mais lá; vence o de maior carimbo. Serve só para decidir o
    frescor da janela (pular ou coletar) e para comparar o conteúdo novo com o vigente:
    quem precisa **ler** o dado (o conversor do lake, o inventário) continua usando
    :func:`ultima_versao` e os arquivos de dados.
    """
    if not diretorio.is_dir():
        return None
    chave = file_key(nome)
    candidatos: list[VersaoColetada] = []
    for p in diretorio.iterdir():
        if not p.is_file() or p.name.startswith(".") or p.name.endswith(".tmp"):
            continue
        if p.name.endswith(SUFIXO_MANIFESTO):
            orfao = _sidecar_orfao(p, chave)
            if orfao is not None:
                candidatos.append(VersaoColetada(orfao[0], orfao[1], False))
        elif file_key(p.name) == chave:
            candidatos.append(VersaoColetada(p, read_manifest_sidecar(p), True))
    return max(candidatos, key=lambda c: _carimbo(c.path), default=None)


def verificado_em(manifest: DownloadManifest) -> dt.datetime | None:
    """Quando o conteúdo do arquivo foi conferido pela última vez com a fonte."""
    datas: list[dt.datetime] = []
    for texto in (manifest.fetched_at, manifest.metadata.get("verificado_em")):
        if not texto:
            continue
        try:
            data = dt.datetime.fromisoformat(str(texto))
        except ValueError:
            continue
        datas.append(data if data.tzinfo else data.replace(tzinfo=dt.UTC))
    return max(datas, default=None)


@dataclass(frozen=True)
class Gravacao:
    """O que :func:`gravar_versao` fez."""

    status: Status
    path: Path
    linhas: int
    content_sha256: str


def gravar_versao(
    destino: Path,
    rows: Iterable[Mapping[str, Any] | str],
    *,
    dataset_id: str,
    url: str,
    source_id: str,
    producer: str,
    metadata: Mapping[str, Any] | None = None,
    agora: dt.datetime | None = None,
) -> Gravacao:
    """Grava ``rows`` em ``destino`` (``nome@AAAAMMDD.jsonl.gz``) se o dado mudou.

    ``destino`` já leva o carimbo do dia. A versão anterior é a coleta mais recente
    (:func:`ultima_coleta`), mesmo que só o manifesto dela tenha ficado no disco. Com
    versão anterior de mesmo conteúdo, nada é gravado: o manifesto da anterior ganha
    ``verificado_em`` (e o ``metadata`` novo, que descreve a mesma coleta) e ela é
    devolvida. Com conteúdo diferente e o mesmo nome (segunda coleta do dia, ou nome
    que só o manifesto ocupa), o carimbo ganha a hora de Brasília
    (``@AAAAMMDDTHHMMSS``, com o dia do ``destino``).
    """
    agora = agora or dt.datetime.now(dt.UTC)
    textos = sorted(texto_da_linha(r) for r in rows)
    quantas = len(textos)
    tmp = destino.with_name(destino.name + ".tmp")
    try:
        digest = _gravar_comprimido(tmp, textos)
        textos.clear()

        vigente = ultima_coleta(destino.parent, destino.name)
        anterior = vigente.path if vigente is not None else None
        if vigente is not None:
            manifest = vigente.manifest
            anterior_digest = manifest.content_sha256 if manifest else None
            if anterior_digest is None and vigente.no_disco:
                anterior_digest = _hash_do_arquivo(vigente.path)
            if anterior_digest == digest:
                if manifest is not None:
                    write_manifest_sidecar(
                        vigente.path,
                        replace(
                            manifest,
                            content_sha256=digest,
                            normalizer=manifest.normalizer or NORMALIZER,
                            metadata={
                                **manifest.metadata,
                                **(metadata or {}),
                                "linhas": quantas,
                                "verificado_em": isoformat_utc(agora),
                            },
                        ),
                    )
                return Gravacao("unchanged", vigente.path, quantas, digest)

        alvo = destino
        if alvo.exists() or manifest_sidecar_path(alvo).exists():
            # O dia é o do próprio destino (o do carimbo, em Brasília) e a hora é a de
            # Brasília: com a hora em UTC, uma coleta depois das 21 h daria um carimbo
            # do dia seguinte e passaria à frente da coleta de verdade desse dia.
            stem, _, resto = alvo.name.partition("@")
            dia, _, ext = resto.partition(".")
            hora = agora.astimezone(BRT)
            alvo = alvo.with_name(f"{stem}@{dia[:8]}T{hora:%H%M%S}.{ext}")
        os.replace(tmp, alvo)
    finally:
        tmp.unlink(missing_ok=True)
    manifest = DownloadManifest.from_file(
        source_id=source_id,
        dataset_id=dataset_id,
        url=url,
        file_path=alvo,
        path=alvo.name,
        producer=producer,
        metadata={
            **(metadata or {}),
            "linhas": quantas,
            "verificado_em": isoformat_utc(agora),
        },
    )
    manifest = replace(
        manifest,
        fetched_at=isoformat_utc(agora),
        source_meta=SourceMetadata(
            content_type="application/x-ndjson",
            content_length=manifest.size_bytes,
            requested_url=url,
            modified_source="coleta",
        ),
        content_sha256=digest,
        normalizer=NORMALIZER,
    )
    write_manifest_sidecar(alvo, manifest)
    return Gravacao("created" if anterior is None else "updated", alvo, quantas, digest)
