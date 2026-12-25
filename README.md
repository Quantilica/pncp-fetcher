# pncp-fetcher

[![CI](https://github.com/Quantilica/pncp-fetcher/actions/workflows/test.yml/badge.svg)](https://github.com/Quantilica/pncp-fetcher/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)

Coletor e conversor Lake Hive para dados abertos de **Portal Nacional de Contratações Públicas** (`pncp`), parte do ecossistema [Quantilica](https://quantilica.com).

## Instalação

### Via CLI Quantilica (recomendado)

```bash
quantilica install pncp
```

Para instalar com suporte à conversão Parquet Lake:

```bash
quantilica install pncp --extra analysis
```

### Como biblioteca Python

```bash
uv add pncp-fetcher --index https://index.quantilica.com/simple/
```

Com o extra de análise analítica:

```bash
uv add 'pncp-fetcher[analysis]' --index https://index.quantilica.com/simple/
```

### Verificar a procedência

Os wheels e sdists das releases têm atestação de build (SLSA, assinada pelo workflow de release deste repositório). Para conferir um arquivo baixado:

```bash
gh attestation verify <arquivo>.whl --repo Quantilica/pncp-fetcher
```

## Uso via CLI

```bash
# Listar conjuntos disponíveis
quantilica pncp list

# Verificar novos arquivos e frescor
quantilica pncp check

# Sincronizar arquivos para o diretório local bruto
quantilica pncp sync -o /data/pncp

# Converter acervo bruto para o Universal Hive Parquet Lake
quantilica pncp convert /data/pncp /data/lake
```

## Estrutura do pacote

O pacote nasce com o kit do fetcher: a casca da CLI (`cli.py`), o `convert` do plugin e os testes de molde (`tests/test_kit.py`) vêm de `quantilica-core` (`quantilica.core.standalone`, `quantilica.core.lazy_convert` e `quantilica.core.testing`) e não são copiados para o repositório. O que é da fonte fica aqui: `catalog.py` (grupos e entradas), `plugin.py` (`FetcherInfo`, política de frescor), `storage.py` (nome dos arquivos brutos), `lake.py` (um `DatasetSpec` por dataset) e `contratos/<dataset_id>.columns.toml` (o contrato de colunas tipado de cada dataset, que dá o nome, o tipo e a descrição de cada coluna do Parquet).

O dataset `principal` é um exemplo completo (entrada de catálogo, contrato, `DatasetSpec`, página em `docs/datasets/`, esquema de referência e testes de lake tipado): troque-o pelo primeiro dataset da fonte e copie o conjunto para cada dataset novo.

## Dados e documentação

A pasta [`docs/`](docs/README.md) documenta a fonte e cada dataset (`docs/datasets/<dataset_id>.md`, com o esquema de referência do lake). O `<dataset_id>` é o mesmo nome do grupo do catálogo, da pasta dos arquivos baixados e da pasta no lake. O teste de documentação do kit (`tests/test_kit.py`, via `assert_fetcher_docs`) verifica as páginas e os identificadores.

Os arquivos baixados ficam em `<saida>/<dataset_id>/<dataset_id>_<token>[_<slug>]@<carimbo>.<ext>` (por exemplo, `vendas/vendas_2026-T3@20261015.csv`). O `DataRepository` de `storage.py` herda essa convenção de `quantilica.core.storage.ConventionalDataRepository`: o prefixo do arquivo é sempre a pasta, o trimestre é `T3` (sem zero) e o id da entrada é o nome sem o carimbo e sem a extensão. O teste `tests/test_catalog.py` confere isso para cada entrada do catálogo.

## Licença

Distribuído sob licença MIT. Consulte [LICENSE](LICENSE) para mais detalhes.
