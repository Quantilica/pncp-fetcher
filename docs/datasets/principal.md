---
dataset:
  id: principal
  fonte: "pncp"
  titulo: "Dados principais (exemplo do molde)"
  resumo: "Exemplo do molde: uma linha por item, com valor e quantidade; substitua pelo primeiro dataset da fonte."
  orgao: "Minist\u00e9rio da Gest\u00e3o e da Inova\u00e7\u00e3o em Servi\u00e7os P\u00fablicos (MGI), Portal Nacional de Contrata\u00e7\u00f5es P\u00fablicas (PNCP)"
  pagina_oficial: "https://pncp.gov.br/"
  licenca: "Sem licen\u00e7a declarada; dados p\u00fablicos pela Lei 12.527/2011 (LAI) e Decreto 8.777/2016"
  periodicidade: "di\u00e1ria"
  cobertura: {inicio: "2024", fim: em-curso}
  unidade: "um item"
  granularidade: {espacial: "nacional", temporal: "ano"}
  formato_bruto: "CSV UTF-8, separador ponto e vírgula, datas DD/MM/AAAA, vírgula decimal"
  lake: {estado: convertido, particoes: [ano], chave: [codigo_item], colunas: 6}
  unidades_de_medida:
    valor_item: "R$"
    quantidade_item: "unidade"
  dados_pessoais: nenhum
  eras: []
  revisado_em: 2026-12-25
  versao_fetcher: 0.1.0
---

# Dados principais (exemplo do molde)

## Resumo

Dataset de exemplo que o molde gera junto com o conversor, o contrato de colunas e os testes. Substitua esta página, o contrato (`contratos/principal.columns.toml`), o `DatasetSpec` em `lake.py`, a entrada do catálogo e o esquema de referência pelos do primeiro dataset da fonte; para cada dataset novo, copie o conjunto.

## Ficha técnica

<!-- gerado:ficha -->

| Campo | Valor |
|---|---|
| Dataset | `pncp/principal` |
| Órgão | Ministério da Gestão e da Inovação em Serviços Públicos (MGI), Portal Nacional de Contratações Públicas (PNCP) |
| Página oficial | https://pncp.gov.br/ |
| Licença | Sem licença declarada; dados públicos pela Lei 12.527/2011 (LAI) e Decreto 8.777/2016 |
| Periodicidade | diária |
| Cobertura | 2024 a em-curso |
| Unidade (uma linha) | um item |
| Granularidade | espacial: nacional; temporal: ano |
| Formato bruto | CSV UTF-8, separador ponto e vírgula, datas DD/MM/AAAA, vírgula decimal |
| Estado no lake | convertido |
| Partições | `ano` |
| Chave | `codigo_item` |
| Colunas | 6 |
| Unidades de medida | `valor_item`: R$; `quantidade_item`: unidade |
| Dados pessoais | nenhum |
| Eras | nenhuma |
| Revisado em | 2026-12-25 |
| Versão do fetcher | 0.1.0 |

## Origem e coleta

- **Origem:** endereço de exemplo (`https://exemplo.invalid/principal-<AAAA>.csv`); troque pelo da fonte.
- **No bruto:** `principal/principal_<AAAA>@<AAAAMMDD>.csv`; o carimbo `@AAAAMMDD` é o `Last-Modified` da fonte.
- **Frescor.** Política `HEAD_OR_MANIFEST` do plugin; confira com a fonte real.

## Conteúdo

- Uma linha por item; um arquivo por ano.
- Descreva aqui a cobertura real (o que a fonte anuncia e o que veio) e as quebras de layout, com a data.

## Variáveis

Tabela derivada do contrato de colunas do fetcher: a coluna "Na fonte" mostra o cabeçalho do CSV e "Coluna no lake" o nome gravado no Parquet.

| Coluna no lake | Na fonte | Tipo | Descrição | Unidade / códigos | Período |
|---|---|---|---|---|---|
| `codigo_item` | `CodigoItem` | texto | Código do item, como a fonte o publica; texto, com os zeros à esquerda. | — | — |
| `nome_item` | `NomeItem` | texto | Nome do item. | — | — |
| `data_registro` | `DataRegistro` | data | Data em que o item foi registrado. | — | — |
| `valor_item` | `Valor` | decimal | Valor do item, em reais, com duas casas decimais; vazio quando a fonte não informa. | R$ | — |
| `quantidade_item` | `Quantidade` | inteiro | Quantidade de unidades do item. | unidade | — |
| `e_ativo` | `Ativo` | lógico | Verdadeiro quando o item está ativo (Sim na fonte) e falso quando não está (Não). | — | — |

## No lake

- Dataset `pncp/principal`, particionado por `ano`; um Parquet por arquivo bruto vigente.
- O Parquet é tipado pelo contrato de colunas do fetcher (`contratos/principal.columns.toml`), com nomes descritivos em português.
- Colunas que não são texto: data (`date`): `data_registro`; decimal (`decimal(18,2)`): `valor_item`; inteiro (`int32`): `quantidade_item`; lógico (`bool`): `e_ativo`.
- O código do item é `string`, com os zeros à esquerda; o campo vazio vira nulo. Uma coluna nova na fonte faz a conversão do arquivo falhar até entrar no contrato.

## Cuidados de uso

- Página de exemplo: registre aqui o que leva quem usa o dado a errar (escala, período parcial, códigos que mudam), cada item com a evidência (data, versão do fetcher, comparação feita).

## Exemplos

```python
import polars as pl

caminho = "lake/pncp/principal/**/*.parquet"
itens = pl.read_parquet(caminho, hive_partitioning=True)
itens.group_by("ano").agg(pl.col("valor_item").sum())
```

## Referências

- Página oficial da fonte: https://pncp.gov.br/
