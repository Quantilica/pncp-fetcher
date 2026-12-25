"""Universal Hive Parquet Lake converter for pncp-fetcher.

Dois datasets, lidos do JSONL que a API devolveu (um arquivo por janela diária:
``<dataset>/<dataset>_AAAA-MM-DD@AAAAMMDD.jsonl.gz``):

==============  ===============  ==========================================
dataset         partições        um bruto vira
==============  ===============  ==========================================
``contratacoes``  ``ano``/``mes``  um Parquet por janela (dia da atualização)
``contratos``     ``ano``/``mes``  um Parquet por janela (dia da atualização)
==============  ===============  ==========================================

``ano`` e ``mes`` são os do **dia da janela**, lidos do nome do arquivo (o conversor não
particiona por valor de linha): o dia em que o PNCP atualizou os registros, não o da
publicação (que é a coluna ``data_hora_publicacao_pncp``).

O JSONL é achatado antes do contrato: cada objeto aninhado vira colunas
``<objeto>_<campo>`` (``orgaoEntidade_cnpj``) e uma lista ou um objeto que o contrato
não descreve campo a campo (``fontesOrcamentarias``) vira texto JSON. Todos os valores
entram como texto (números pelo texto mais curto que os reproduz) e o contrato do
dataset converte: datas, instantes, ``decimal(20,4)`` para valores em reais, ``bool`` e
``int32``; códigos e CNPJ/CPF ficam como texto. Uma chave que o contrato não declara é
erro, e um valor que não converte, além da tolerância do contrato, também.

O lake guarda uma linha por registro **em cada janela em que ele foi lido**. Dentro
de uma janela cada ``numero_controle_pncp`` aparece uma vez; se o registro foi
atualizado de novo depois, ele reaparece na janela do dia da atualização (e some da
anterior quando esta é relida). Para ficar com a versão vigente: a linha de maior
``data_hora_atualizacao_global`` por ``numero_controle_pncp``.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
from decimal import Decimal
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any, cast

try:
    import polars as pl
    from quantilica.analytics.lake import ConvertResult, LakeWriter
    from quantilica.analytics.schema import DataContract
    from quantilica.core.lake import (
        SCHEMA_VERSION,
        DatasetDescriptor,
        Planned,
        file_key,
        partition_types_for,
        select_current,
    )
except ImportError as exc:
    raise ImportError(
        "pncp_fetcher.lake requer o extra 'analysis': "
        "uv add 'pncp-fetcher[analysis]' "
        "--index https://index.quantilica.com/simple/"
    ) from exc

from pncp_fetcher import __version__

__all__ = ["DATASETS", "SOURCE_ID", "PncpLakeConverter", "contrato", "converter"]

SOURCE_ID = "pncp"
DATASETS = ["contratacoes", "contratos"]
PARTITION_KEYS: tuple[str, ...] = ("ano", "mes")
MANIFEST_SUFFIX = ".manifest.json"

OBJETOS: dict[str, frozenset[str]] = {
    "contratacoes": frozenset(
        {
            "orgaoEntidade",
            "unidadeOrgao",
            "orgaoSubRogado",
            "unidadeSubRogada",
            "orgaoEntidadeSucedido",
            "unidadeOrgaoSucedido",
            "amparoLegal",
        }
    ),
    "contratos": frozenset(
        {
            "orgaoEntidade",
            "unidadeOrgao",
            "orgaoSubRogado",
            "unidadeSubRogada",
            "tipoParteEnvolvida",
            "orgaoParteEnvolvida",
            "unidadeOrgaoParteEnvolvida",
            "tipoContrato",
            "categoriaProcesso",
        }
    ),
}
"""Campos que são objetos aninhados e viram colunas ``<objeto>_<campo>``. Um objeto
nulo (ou ausente) não deixa coluna nenhuma: as colunas dele ficam nulas."""

logger = logging.getLogger(__name__)

_JANELA = re.compile(r"_(\d{4})-(\d{2})-(\d{2})$")

CONTRACTS_PACKAGE = "pncp_fetcher"
CONTRACTS_DIR = "contratos"
CONTRACT_SUFFIX = ".columns.toml"


@cache
def contrato(dataset_id: str) -> DataContract:
    """Devolve o contrato de colunas empacotado de ``dataset_id`` (com cache).

    O contrato é ``contratos/<dataset_id>.columns.toml`` dentro do pacote, lido por
    :mod:`importlib.resources` para funcionar também a partir de um wheel.

    Raises:
        FileNotFoundError: O dataset não tem contrato empacotado.
        ContratoInvalido: O contrato quebra as regras de um contrato tipado.
    """
    recurso = (
        resources.files(CONTRACTS_PACKAGE)
        / CONTRACTS_DIR
        / f"{dataset_id}{CONTRACT_SUFFIX}"
    )
    if not recurso.is_file():
        raise FileNotFoundError(
            f"sem contrato de colunas empacotado para {dataset_id!r}"
        )
    return DataContract.from_toml(recurso.read_text(encoding="utf-8"))


def _uma_linha(exc: BaseException, limite: int = 600) -> str:
    """A mensagem de erro numa linha só (o motor lista as colunas nas seguintes)."""
    partes = [linha.strip() for linha in str(exc).splitlines() if linha.strip()]
    texto = " ".join(partes) if partes else repr(exc)
    return texto if len(texto) <= limite else texto[: limite - 1] + "…"


def particoes_do_nome(path: Path) -> dict[str, Any]:
    """``ano`` e ``mes`` da janela, pelo nome do bruto (``contratos_2026-12-23``)."""
    achado = _JANELA.search(file_key(path))
    if achado is None:
        raise ValueError(f"sem a data da janela no nome: {path.name}")
    return {"ano": int(achado[1]), "mes": achado[2]}


def texto_do_valor(valor: Any) -> str | None:
    """O valor JSON como texto para o contrato converter (``None`` fica nulo)."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, float):
        texto = repr(valor)
        # 1e-05 e 1e+20 não são lidos como decimal: escreve sem expoente
        return format(Decimal(texto), "f") if "e" in texto.lower() else texto
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False, separators=(",", ":"))
    return str(valor)


def achatar(registro: dict[str, Any], dataset: str) -> dict[str, str | None]:
    """O registro com os objetos aninhados em colunas ``<objeto>_<campo>``."""
    objetos = OBJETOS[dataset]
    plano: dict[str, str | None] = {}
    for chave, valor in registro.items():
        if chave in objetos:
            if valor is None:
                continue
            if not isinstance(valor, dict):
                raise ValueError(f"{chave}: esperava um objeto, veio {valor!r}")
            for sub, subvalor in valor.items():
                plano[f"{chave}_{sub}"] = texto_do_valor(subvalor)
        else:
            plano[chave] = texto_do_valor(valor)
    return plano


def quadro(path: Path, dataset: str) -> pl.DataFrame:
    """O DataFrame de um bruto, achatado e todo em texto (o contrato o converte)."""
    aberto = gzip.open if path.name.endswith(".gz") else open
    linhas: list[dict[str, str | None]] = []
    with aberto(path, "rt", encoding="utf-8") as fh:
        for linha in fh:
            if linha.strip():
                linhas.append(achatar(json.loads(linha), dataset))
    if not linhas:
        return pl.DataFrame()
    colunas: dict[str, None] = {}
    for registro in linhas:
        colunas.update(dict.fromkeys(registro))
    # a API omite o que é nulo (objetos inteiros, em especial): o contrato manda, e o
    # Parquet sai com o mesmo conjunto de colunas em todo arquivo
    for campo in contrato(dataset).fields:
        colunas.setdefault(campo.nome_na_fonte[0], None)
    dados = {c: [r.get(c) for r in linhas] for c in colunas}
    return pl.DataFrame(dados, schema=dict.fromkeys(colunas, pl.String))


def _arquivos(input_dir: Path, dataset: str) -> list[Path]:
    """Brutos de ``dataset`` (sem manifestos e restos), todas as versões."""
    pasta = input_dir / dataset
    if not pasta.is_dir():
        return []
    return sorted(
        p
        for p in pasta.iterdir()
        if p.is_file()
        and p.name.endswith((".jsonl", ".jsonl.gz"))
        and not p.name.startswith(".")
    )


def _writer(lake_dir: Path, dataset: str, *, force: bool) -> LakeWriter:
    chaves = list(PARTITION_KEYS)
    return LakeWriter(
        lake_dir / SOURCE_ID / dataset,
        DatasetDescriptor(
            source_id=SOURCE_ID,
            dataset_id=dataset,
            alias=dataset.replace("-", "_"),
            partition_keys=chaves,
            partition_types=partition_types_for(chaves),
            schema_version=SCHEMA_VERSION,
        ),
        force=force,
    )


class PncpLakeConverter:
    """Conversor do lake do PNCP (entry point ``quantilica.lake``)."""

    source_id = SOURCE_ID

    def datasets(self) -> list[str]:
        """Dataset ids this converter writes to the lake."""
        return list(DATASETS)

    def convert(
        self,
        input_dir: Path | str,
        lake_dir: Path | str,
        *,
        datasets: list[str] | None = None,
        force: bool = False,
    ) -> ConvertResult:
        """Converte a versão vigente de cada janela para o lake.

        Args:
            input_dir: Raiz do acervo bruto (``<dataset>/<arquivo>@AAAAMMDD.jsonl.gz``).
            lake_dir: Raiz do lake.
            datasets: Datasets a converter (todos, se ``None``).
            force: Reconverte mesmo com o sha256 já registrado no lake.

        Returns:
            ConvertResult: Arquivos convertidos, pulados e erros.
        """
        raiz, lago = Path(input_dir), Path(lake_dir)
        resultado = ConvertResult()
        if not raiz.is_dir():
            resultado.errors.append(f"diretório '{raiz}' não existe")
            return resultado
        alvos = list(DATASETS)
        if datasets:
            resultado.errors.extend(
                f"dataset desconhecido: {d}" for d in datasets if d not in DATASETS
            )
            alvos = [d for d in DATASETS if d in datasets]
        for dataset in alvos:
            vigentes = cast("list[Path]", select_current(_arquivos(raiz, dataset)))
            if not vigentes:
                continue
            escritor = _writer(lago, dataset, force=force)
            for path in vigentes:
                try:
                    self._converter_um(escritor, dataset, path, resultado)
                except Exception as exc:  # noqa: BLE001 - um arquivo não derruba os demais
                    resultado.errors.append(f"{path.name}: {_uma_linha(exc)}")
        return resultado

    def _converter_um(
        self, escritor: LakeWriter, dataset: str, path: Path, resultado: ConvertResult
    ) -> None:
        particoes = particoes_do_nome(path)
        c = contrato(dataset)
        if escritor.is_current(path, partitions=particoes, contract=c):
            resultado.skipped += 1
            return
        frame = quadro(path, dataset)
        if frame.is_empty():  # janela sem registro: nada a gravar
            resultado.skipped += 1
            return
        escrito = escritor.write_polars(
            frame,
            path,
            partitions=particoes,
            contract=c,
            converter=f"pncp-fetcher {__version__}",
        )
        if escrito.status == "skipped":
            resultado.skipped += 1
        else:
            resultado.converted += 1

    def inventory(self, input_dir: Path) -> list[Planned]:
        """Um ``Planned`` por arquivo bruto: o dataset que ele alimenta ou o motivo.

        Espelha :meth:`convert`: só a versão vigente de cada janela (a de maior
        carimbo ``@``) vira Parquet; as anteriores são ``"superado"``. Arquivo fora
        das pastas dos datasets, ou que não é JSONL, vem como ``"nao_tabular"``;
        manifestos, restos ``*.tmp`` e o checkpoint (``.coleta/``) não entram.
        """
        raiz = Path(input_dir)
        if not raiz.is_dir():
            return []
        planejado: list[Planned] = []
        for dataset in DATASETS:
            arquivos = _arquivos(raiz, dataset)
            vigentes = set(cast("list[Path]", select_current(arquivos)))
            for path in arquivos:
                if path in vigentes:
                    planejado.append(Planned(path, dataset=dataset))
                else:
                    planejado.append(Planned(path, skip_reason="superado"))
        listados = {p.path for p in planejado}
        for path in sorted(raiz.rglob("*")):
            if not path.is_file() or path.name.startswith("."):
                continue
            if path.name.endswith((MANIFEST_SUFFIX, ".tmp")) or path in listados:
                continue
            if ".coleta" in path.relative_to(raiz).parts:
                continue
            planejado.append(Planned(path, skip_reason="nao_tabular"))
        return planejado


converter = PncpLakeConverter()
