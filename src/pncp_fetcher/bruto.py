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

__all__ = [
    "CHAVE",
    "NORMALIZER",
    "Gravacao",
    "deduplicar",
    "gravar_versao",
    "ler_linhas",
    "serializar",
    "texto_da_linha",
    "ultima_versao",
    "verificado_em",
]

NORMALIZER = "pncp-linhas-v1"
"""Gravado em ``DownloadManifest.normalizer`` junto do ``content_sha256``."""

CHAVE = "numeroControlePNCP"
"""Campo que identifica um registro (nas duas famílias)."""
ATUALIZACAO = "dataAtualizacaoGlobal"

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

    ``destino`` já leva o carimbo do dia. Com versão anterior de mesmo conteúdo, nada
    é gravado: o manifesto da anterior ganha ``verificado_em`` (e o ``metadata`` novo,
    que descreve a mesma coleta) e ela é devolvida. Com conteúdo diferente e o mesmo
    nome (segunda coleta do dia), o carimbo ganha a hora (``@AAAAMMDDTHHMMSS``).
    """
    agora = agora or dt.datetime.now(dt.UTC)
    textos = sorted(texto_da_linha(r) for r in rows)
    quantas = len(textos)
    tmp = destino.with_name(destino.name + ".tmp")
    try:
        digest = _gravar_comprimido(tmp, textos)
        textos.clear()

        anterior = ultima_versao(destino.parent, destino.name)
        if anterior is not None:
            manifest = read_manifest_sidecar(anterior)
            anterior_digest = manifest.content_sha256 if manifest else None
            if anterior_digest is None:
                anterior_digest = _hash_do_arquivo(anterior)
            if anterior_digest == digest:
                if manifest is not None:
                    write_manifest_sidecar(
                        anterior,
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
                return Gravacao("unchanged", anterior, quantas, digest)

        alvo = destino
        if alvo.exists():
            stem, _, resto = alvo.name.partition("@")
            ext = resto.partition(".")[2]
            alvo = alvo.with_name(f"{stem}@{agora:%Y%m%dT%H%M%S}.{ext}")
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
