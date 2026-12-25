# Portal Nacional de Contratações Públicas (`pncp`)

O `pncp-fetcher` coleta dados abertos de **Portal Nacional de Contratações Públicas** e os converte para o lake em Parquet particionado.

| Dataset | O que é | Origem | Período | Página |
|---|---|---|---|---|
| `principal` | Exemplo do molde: itens com valor e quantidade (troque pelos datasets da fonte) | `principal-<AAAA>.csv` | 2024 | [principal](datasets/principal.md) |

<!-- Uma linha por dataset, com o link para datasets/<dataset_id>.md. O <dataset_id> segue
a norma de identificadores: kebab-case, sem período, sem repetir "pncp", é o nome do
group do catálogo, da pasta do bruto e da pasta do lake. -->

## Como a fonte publica

Descreva o órgão e o sistema, como e quando os dados são publicados (periodicidade, formatos, codificação) e a licença.

## Quebras que valem para mais de um conjunto

Registre aqui as mudanças de leiaute ou de metodologia que atingem vários datasets. O que vale para um só vai na seção "Conteúdo" da página dele.
