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
# Listar as janelas diárias (uma por dia e por dataset, de 2023 até ontem)
quantilica pncp list

# Ver, sem requisição, o que o sync pediria
quantilica pncp check

# Coletar os últimos dias fechados (7 por padrão) para o diretório bruto
quantilica pncp sync -o /data/pncp

# Converter o acervo bruto para o Universal Hive Parquet Lake
quantilica pncp convert /data/pncp /data/lake

# Carga histórica explícita, retomável (nunca roda no sync): 2023 em diante
quantilica pncp backfill --desde 2023-01-01 -o /data/pncp
```

## Como a coleta funciona

A fonte é a API REST de consulta do PNCP, sem autenticação. O pacote usa os endpoints `/atualizacao`: para cada dia, a lista dos registros cuja última atualização caiu nesse dia (contratações, uma consulta por modalidade; contratos). Cada dia vira um arquivo bruto, `<dataset>/<dataset>_AAAA-MM-DD@AAAAMMDD.jsonl.gz`, com um registro por linha como a API o devolveu.

- **Dia aberto não é coletado.** O `sync` vai até ontem (Brasília). Um dia é conferido de novo nos `PNCP_REVISAR_DIAS` dias seguintes (1 por padrão), no máximo uma vez a cada 20 h, para pegar o que chegou atrasado; depois disso a janela está **fechada** e nunca mais é pedida.
- **O manifesto prova a coleta.** Ao lado de cada arquivo fica o `.manifest.json`, com o carimbo, a conferência e se os registros lidos fecharam com o total declarado. Se o arquivo de dados for apagado depois de enviado a outro armazenamento, o manifesto que ficou basta: o `sync` e o `backfill` seguem as mesmas regras (janela fechada não é pedida de novo, janela em revisão é conferida). Manifesto ilegível ou sem o campo `completa` não vale como prova, e o `convert` só lê arquivos de dados que existem. A conferência que traz o mesmo conteúdo anota `verificado_em` no manifesto que ficou no disco; é uma anotação local, e a cópia já enviada ao armazenamento guarda a data da primeira coleta.
- **Versão nova só se o dado mudou.** A conferência que traz o mesmo conteúdo só anota a data no manifesto; conteúdo diferente vira uma versão nova ao lado da anterior, e o lake lê a mais nova.
- **Checkpoint por página.** Cada página lida de um dia fechado vai para `<saída>/.coleta/` antes da seguinte; se a execução cai, a próxima recomeça da página em que parou e, ao fim do dia, a pasta some. O `backfill` usa o mesmo mecanismo, janela por janela, e uma janela já fechada é pulada.
- **Ritmo.** Uma requisição por vez, a cada 3 s (`PNCP_INTERVALO`). O `429` da API (corpo HTML, sem `Retry-After`) pausa o host por 60 s, dobrando até 300 s.

| Variável | Padrão | Para quê |
|---|---|---|
| `PNCP_INTERVALO` | `3.0` | Segundos entre requisições (mínimo 0,5). |
| `PNCP_JANELA_DIAS` | `7` | Dias fechados, até ontem, que o `sync` percorre. |
| `PNCP_REVISAR_DIAS` | `1` | Revisitas de cada janela depois da primeira coleta (0 coleta uma vez). |
| `PNCP_MODALIDADES` | `1,2,...,15` | Modalidades de contratação consultadas. |
| `PNCP_API_URL` | API de produção | Troca a base da API (servidor falso dos testes). |

## Estrutura do pacote

O pacote nasce com o kit do fetcher: a casca da CLI (`cli.py`), o `convert` do plugin e os testes de molde (`tests/test_kit.py`) vêm de `quantilica-core` (`quantilica.core.standalone`, `quantilica.core.lazy_convert` e `quantilica.core.testing`) e não são copiados para o repositório. O que é da fonte fica aqui:

- `constants.py`: os fatos da API (endpoints, tamanhos de página, modalidades) e a configuração por variável de ambiente;
- `client.py`: a política do host (ritmo e pausa no `429`) e a leitura de uma página;
- `coleta.py`: a coleta de uma janela diária, com checkpoint por página;
- `bruto.py`: a gravação do JSONL (versão nova só se o dado mudou);
- `catalog.py`, `plugin.py` (`FetcherInfo`, frescor por janela, `backfill`) e `storage.py` (nome dos arquivos brutos);
- `lake.py` (conversor com `inventory()`) e `contratos/<dataset_id>.columns.toml` (o contrato de colunas tipado de cada dataset, que dá o nome, o tipo e a descrição de cada coluna do Parquet).

## Dados e documentação

A pasta [`docs/`](docs/README.md) documenta a fonte e cada dataset (`docs/datasets/<dataset_id>.md`, com o esquema de referência do lake). O `<dataset_id>` é o mesmo nome do grupo do catálogo, da pasta dos arquivos baixados e da pasta no lake. O teste de documentação do kit (`tests/test_kit.py`, via `assert_fetcher_docs`) verifica as páginas e os identificadores.

Os arquivos baixados ficam em `<saida>/<dataset_id>/<dataset_id>_<token>[_<slug>]@<carimbo>.<ext>` (por exemplo, `contratos/contratos_2026-12-23@20261225.jsonl.gz`). O `DataRepository` de `storage.py` herda essa convenção de `quantilica.core.storage.ConventionalDataRepository`: o prefixo do arquivo é sempre a pasta, o dia é `AAAA-MM-DD` e o id da entrada é o nome sem o carimbo e sem a extensão. O teste `tests/test_catalog.py` confere isso para cada entrada do catálogo.

## Licença

Distribuído sob licença MIT. Consulte [LICENSE](LICENSE) para mais detalhes.
