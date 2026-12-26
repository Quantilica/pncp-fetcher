---
dataset:
  id: contratacoes
  fonte: "pncp"
  titulo: "Contratações do PNCP"
  resumo: "Contratações públicas (licitações, dispensas, inexigibilidades e demais modalidades) publicadas no PNCP, uma linha por registro em cada janela diária de atualização em que ele foi lido."
  orgao: "Ministério da Gestão e da Inovação em Serviços Públicos (MGI), Portal Nacional de Contratações Públicas (PNCP)"
  pagina_oficial: "https://pncp.gov.br/"
  licenca: "Sem licença declarada; dados públicos pela Lei 12.527/2011 (LAI) e Decreto 8.777/2016"
  periodicidade: "diária"
  cobertura: {inicio: "2023-01", fim: em-curso}
  unidade: "uma contratação, como estava ao fim da janela diária em que foi lida"
  granularidade: {espacial: "nacional (órgão e unidade; município pelo código IBGE)", temporal: "dia da última atualização"}
  formato_bruto: "JSON paginado da API de consulta (/v1/contratacoes/atualizacao), uma consulta por modalidade, gravado como JSONL com gzip, um registro por linha, datas ISO sem fuso"
  lake: {estado: convertido, particoes: [ano, mes], chave: [numero_controle_pncp, data_hora_atualizacao_global], colunas: 66}
  unidades_de_medida:
    valor_total_estimado: "R$"
    valor_total_homologado: "R$"
    sequencial_compra: "sequencial"
    ano_compra: "ano"
    ano_compra_sucedida: "ano"
    sequencial_compra_sucedida: "sequencial"
  dados_pessoais: nenhum
  eras: []
  revisado_em: 2026-12-25
  versao_fetcher: 0.1.0
---

# Contratações do PNCP

## Resumo

As contratações que órgãos públicos registram no Portal Nacional de Contratações Públicas, de todas as modalidades da Lei 14.133/2021: órgão e unidade compradora, modalidade, modo de disputa, amparo legal, objeto, valores estimado e homologado, datas e situação. Cada linha é uma contratação como o PNCP a devolveu na janela diária de atualização em que o fetcher a leu.

## Ficha técnica

<!-- gerado:ficha -->

| Campo | Valor |
|---|---|
| Dataset | `pncp/contratacoes` |
| Órgão | Ministério da Gestão e da Inovação em Serviços Públicos (MGI), Portal Nacional de Contratações Públicas (PNCP) |
| Página oficial | https://pncp.gov.br/ |
| Licença | Sem licença declarada; dados públicos pela Lei 12.527/2011 (LAI) e Decreto 8.777/2016 |
| Periodicidade | diária |
| Cobertura | 2023-01 a em-curso |
| Unidade (uma linha) | uma contratação, como estava ao fim da janela diária em que foi lida |
| Granularidade | espacial: nacional (órgão e unidade; município pelo código IBGE); temporal: dia da última atualização |
| Formato bruto | JSON paginado da API de consulta (/v1/contratacoes/atualizacao), uma consulta por modalidade, gravado como JSONL com gzip, um registro por linha, datas ISO sem fuso |
| Estado no lake | convertido |
| Partições | `ano`, `mes` |
| Chave | `numero_controle_pncp`, `data_hora_atualizacao_global` |
| Colunas | 66 |
| Unidades de medida | `valor_total_estimado`: R$; `valor_total_homologado`: R$; `sequencial_compra`: sequencial; `ano_compra`: ano; `ano_compra_sucedida`: ano; `sequencial_compra_sucedida`: sequencial |
| Dados pessoais | nenhum |
| Eras | nenhuma |
| Revisado em | 2026-12-25 |
| Versão do fetcher | 0.1.0 |

## Origem e coleta

- **Origem:** `GET https://pncp.gov.br/api/consulta/v1/contratacoes/atualizacao?dataInicial=AAAAMMDD&dataFinal=AAAAMMDD&codigoModalidadeContratacao=M&pagina=N&tamanhoPagina=50`, sem autenticação. Uma consulta por dia **e por modalidade** (a API exige o código; sem ele responde `403`); 50 registros por página (o máximo).
- **Modalidades consultadas:** 1 a 15. O manual da API lista 1 a 14; a 15 (chamada pública) traz dados (3 contratações em 23/12/2026). Os códigos 2 (diálogo competitivo), 3 (concurso) e 13 (leilão presencial) quase não têm registro (nenhum em 23/12/2026; 1 de 3 e 1 de 13 em 24/12/2026), e 0, 16, 17, 20 e 99 respondem `204`.
- **No bruto:** `contratacoes/contratacoes_AAAA-MM-DD@AAAAMMDD.jsonl.gz`; o dia do nome é o da janela (a data da atualização), o carimbo é o dia da coleta. Um registro por linha, como a API o devolveu (objetos aninhados mantidos), ordenado e com `gzip` sem data. As modalidades de um dia ficam no mesmo arquivo.
- **Janela.** O endpoint `/atualizacao` devolve as contratações cuja `dataAtualizacaoGlobal` caiu no dia, em ordem crescente dela. Uma contratação nova entra na janela do dia da publicação (em 23/12/2026, 39 % das linhas eram contratações publicadas no próprio dia, 12 % foram publicadas nos 7 dias anteriores e 49 % eram mais antigas, a mais velha de 2023: a janela de atualização é cerca de 2,5 vezes a de publicação). Uma contratação alterada depois sai da janela anterior e entra na do dia da alteração.
- **Alteração, retificação e exclusão.** A API não marca exclusão: um registro excluído deixa de aparecer. A situação vem em `codigo_situacao_compra` (1 divulgada, 2 revogada, 3 anulada, 4 suspensa); revogada, anulada e suspensa são estados da contratação, e ela continua publicada.
- **Frescor.** O dia aberto (hoje) não é coletado. Uma janela é conferida de novo no dia seguinte (`PNCP_REVISAR_DIAS`, 1 por padrão), no máximo uma vez a cada 20 h; depois está fechada e não é pedida mais. A conferência que traz o mesmo conteúdo só anota a data; conteúdo diferente vira uma versão nova ao lado da anterior. O que prova que a janela foi coletada é o manifesto (`.manifest.json`) ao lado do arquivo: se o dado foi apagado do disco depois de enviado a outro armazenamento, o manifesto sozinho basta para a janela fechada não ser pedida de novo.
- **Volume (23/12/2026, uma quarta-feira):** 9.410 contratações em 199 requisições, 680 s e 2,4 MB de bruto (pregão eletrônico 3.758, dispensa 3.519, inexigibilidade 1.188, concorrência eletrônica 589, credenciamento 235, pregão presencial 77 e o resto 44), com 4 respostas `429` (cada uma resolvida por uma pausa de 60 s). Em 24/12 (véspera de Natal), 3.054 contratações em 73 requisições e 253 s, sem nenhum `429` (espaçamento de 3,5 s). A carga histórica de 2023 em diante é o comando `backfill`, explícito.

## Conteúdo

- Uma linha por contratação e por janela de atualização lida. O `numero_controle_pncp` (`<CNPJ do órgão>-1-<sequencial>/<ano>`) identifica a contratação; os contratos dela ficam em `contratos` (`numero_controle_pncp_compra`).
- **A mesma contratação pode aparecer em mais de uma janela**, uma linha por vez em que foi lida, com a `data_hora_atualizacao_global` de então. Dentro de uma janela ela aparece uma vez. A versão vigente é a de maior `data_hora_atualizacao_global`.
- **Situação (23/12/2026):** divulgada 97,4 %, suspensa 1,5 %, revogada 0,7 %, anulada 0,4 %.
- **Cobertura real:** a verificação de 25/12/2026 coletou as janelas de 23 e 24/12/2026.
- Não estão aqui os itens e os resultados de cada compra (uma requisição por compra na API; ficam para versões futuras), as atas de registro de preços nem o plano de contratações anual.

## Variáveis

Tabela derivada do contrato de colunas do fetcher: a coluna "Na fonte" mostra a chave do JSON (objetos aninhados como `<objeto>_<campo>`) e "Coluna no lake" o nome gravado no Parquet.

| Coluna no lake | Na fonte | Tipo | Descrição | Unidade / códigos | Período |
|---|---|---|---|---|---|
| `numero_controle_pncp` | `numeroControlePNCP` | texto | Número de controle PNCP da contratação (CNPJ do órgão, tipo, sequencial e ano, por exemplo 05550055000199-1-000029/2026). Identifica a contratação; o mesmo número aparece em mais de uma linha quando a contratação foi atualizada em mais de uma janela. | — | 2026-12 |
| `numero_controle_pncp_sucedido` | `numeroControlePNCPSucedido` | texto | Número de controle PNCP da contratação que esta sucede, quando houver. | — | 2026-12 |
| `sequencial_compra` | `sequencialCompra` | inteiro | Sequencial da contratação no órgão e no ano. | sequencial | 2026-12 |
| `numero_compra` | `numeroCompra` | texto | Número da contratação no órgão, como texto (pode ter zeros à esquerda). | — | 2026-12 |
| `ano_compra` | `anoCompra` | inteiro | Ano da contratação. | ano | 2026-12 |
| `processo` | `processo` | texto | Número do processo administrativo da contratação, como o órgão informou. | — | 2026-12 |
| `codigo_situacao_compra` | `situacaoCompraId` | texto | Código da situação da contratação: 1 divulgada no PNCP, 2 revogada, 3 anulada, 4 suspensa (conferido nos dados de 23/12/2026). | — | 2026-12 |
| `nome_situacao_compra` | `situacaoCompraNome` | texto | Nome da situação da contratação. | — | 2026-12 |
| `cnpj_orgao` | `orgaoEntidade_cnpj` | texto | CNPJ do órgão responsável pela contratação, só dígitos, como a fonte publica. | — | 2026-12 |
| `nome_orgao` | `orgaoEntidade_razaoSocial` | texto | Razão social do órgão responsável pela contratação. | — | 2026-12 |
| `codigo_poder_orgao` | `orgaoEntidade_poderId` | texto | Poder do órgão responsável pela contratação (E executivo, L legislativo, J judiciário; N também aparece na fonte). | — | 2026-12 |
| `codigo_esfera_orgao` | `orgaoEntidade_esferaId` | texto | Esfera do órgão responsável pela contratação (F federal, E estadual, M municipal, D distrital; N também aparece na fonte). | — | 2026-12 |
| `sigla_uf` | `unidadeOrgao_ufSigla` | texto | Sigla da UF da unidade compradora. | — | 2026-12 |
| `nome_uf` | `unidadeOrgao_ufNome` | texto | Nome da UF da unidade compradora. | — | 2026-12 |
| `nome_municipio` | `unidadeOrgao_municipioNome` | texto | Nome do município da unidade compradora. | — | 2026-12 |
| `codigo_municipio_ibge` | `unidadeOrgao_codigoIbge` | texto | Código IBGE do município da unidade compradora (7 dígitos), como texto. | — | 2026-12 |
| `codigo_unidade` | `unidadeOrgao_codigoUnidade` | texto | Código da unidade compradora no órgão, como texto. | — | 2026-12 |
| `nome_unidade` | `unidadeOrgao_nomeUnidade` | texto | Nome da unidade compradora. | — | 2026-12 |
| `cnpj_orgao_subrogado` | `orgaoSubRogado_cnpj` | texto | CNPJ do órgão sub-rogado, só dígitos, como a fonte publica. | — | 2026-12 |
| `nome_orgao_subrogado` | `orgaoSubRogado_razaoSocial` | texto | Razão social do órgão sub-rogado. | — | 2026-12 |
| `codigo_poder_orgao_subrogado` | `orgaoSubRogado_poderId` | texto | Poder do órgão sub-rogado (E executivo, L legislativo, J judiciário; N também aparece na fonte). | — | 2026-12 |
| `codigo_esfera_orgao_subrogado` | `orgaoSubRogado_esferaId` | texto | Esfera do órgão sub-rogado (F federal, E estadual, M municipal, D distrital; N também aparece na fonte). | — | 2026-12 |
| `sigla_uf_subrogado` | `unidadeSubRogada_ufSigla` | texto | Sigla da UF da unidade sub-rogada. | — | 2026-12 |
| `nome_uf_subrogado` | `unidadeSubRogada_ufNome` | texto | Nome da UF da unidade sub-rogada. | — | 2026-12 |
| `nome_municipio_subrogado` | `unidadeSubRogada_municipioNome` | texto | Nome do município da unidade sub-rogada. | — | 2026-12 |
| `codigo_municipio_ibge_subrogado` | `unidadeSubRogada_codigoIbge` | texto | Código IBGE do município da unidade sub-rogada (7 dígitos), como texto. | — | 2026-12 |
| `codigo_unidade_subrogado` | `unidadeSubRogada_codigoUnidade` | texto | Código da unidade sub-rogada no órgão, como texto. | — | 2026-12 |
| `nome_unidade_subrogado` | `unidadeSubRogada_nomeUnidade` | texto | Nome da unidade sub-rogada. | — | 2026-12 |
| `cnpj_orgao_sucedido` | `orgaoEntidadeSucedido_cnpj` | texto | CNPJ do órgão sucedido, só dígitos, como a fonte publica. | — | 2026-12 |
| `nome_orgao_sucedido` | `orgaoEntidadeSucedido_razaoSocial` | texto | Razão social do órgão sucedido. | — | 2026-12 |
| `codigo_poder_orgao_sucedido` | `orgaoEntidadeSucedido_poderId` | texto | Poder do órgão sucedido (E executivo, L legislativo, J judiciário; N também aparece na fonte). | — | 2026-12 |
| `codigo_esfera_orgao_sucedido` | `orgaoEntidadeSucedido_esferaId` | texto | Esfera do órgão sucedido (F federal, E estadual, M municipal, D distrital; N também aparece na fonte). | — | 2026-12 |
| `sigla_uf_sucedido` | `unidadeOrgaoSucedido_ufSigla` | texto | Sigla da UF da unidade sucedida. | — | 2026-12 |
| `nome_uf_sucedido` | `unidadeOrgaoSucedido_ufNome` | texto | Nome da UF da unidade sucedida. | — | 2026-12 |
| `nome_municipio_sucedido` | `unidadeOrgaoSucedido_municipioNome` | texto | Nome do município da unidade sucedida. | — | 2026-12 |
| `codigo_municipio_ibge_sucedido` | `unidadeOrgaoSucedido_codigoIbge` | texto | Código IBGE do município da unidade sucedida (7 dígitos), como texto. | — | 2026-12 |
| `codigo_unidade_sucedido` | `unidadeOrgaoSucedido_codigoUnidade` | texto | Código da unidade sucedida no órgão, como texto. | — | 2026-12 |
| `nome_unidade_sucedido` | `unidadeOrgaoSucedido_nomeUnidade` | texto | Nome da unidade sucedida. | — | 2026-12 |
| `ano_compra_sucedida` | `anoSucedido` | inteiro | Ano da contratação sucedida. | ano | 2026-12 |
| `sequencial_compra_sucedida` | `sequencialSucedido` | inteiro | Sequencial da contratação sucedida. | sequencial | 2026-12 |
| `codigo_tipo_instrumento_convocatorio` | `tipoInstrumentoConvocatorioCodigo` | texto | Código do tipo de instrumento convocatório: 1 edital, 2 aviso de contratação direta, 3 ato que autoriza a contratação direta, 4 edital de chamamento público. | — | 2026-12 |
| `nome_tipo_instrumento_convocatorio` | `tipoInstrumentoConvocatorioNome` | texto | Nome do tipo de instrumento convocatório. | — | 2026-12 |
| `codigo_modalidade` | `modalidadeId` | texto | Código da modalidade de contratação: 1 leilão eletrônico, 2 diálogo competitivo, 3 concurso, 4 concorrência eletrônica, 5 concorrência presencial, 6 pregão eletrônico, 7 pregão presencial, 8 dispensa, 9 inexigibilidade, 10 manifestação de interesse, 11 pré-qualificação, 12 credenciamento, 13 leilão presencial, 14 inaplicabilidade da licitação, 15 chamada pública (2, 3 e 13 não apareceram nos dados de 23/12/2026). | — | 2026-12 |
| `nome_modalidade` | `modalidadeNome` | texto | Nome da modalidade de contratação. | — | 2026-12 |
| `descricao_justificativa_presencial` | `justificativaPresencial` | texto | Justificativa para a contratação presencial, quando houver. | — | 2026-12 |
| `codigo_modo_disputa` | `modoDisputaId` | texto | Código do modo de disputa: 1 aberto, 2 fechado, 3 aberto-fechado, 4 dispensa com disputa, 5 não se aplica, 6 fechado-aberto. | — | 2026-12 |
| `nome_modo_disputa` | `modoDisputaNome` | texto | Nome do modo de disputa. | — | 2026-12 |
| `codigo_amparo_legal` | `amparoLegal_codigo` | texto | Código do amparo legal da contratação. | — | 2026-12 |
| `nome_amparo_legal` | `amparoLegal_nome` | texto | Nome do amparo legal (por exemplo Lei 14.133/2021, Art. 28, I). | — | 2026-12 |
| `descricao_amparo_legal` | `amparoLegal_descricao` | texto | Descrição do amparo legal. | — | 2026-12 |
| `fontes_orcamentarias` | `fontesOrcamentarias` | texto | Fontes orçamentárias da contratação: a lista da fonte, em texto JSON (cada item traz codigo, nome, descricao e dataInclusao); [] quando não há. | — | 2026-12 |
| `objeto_compra` | `objetoCompra` | texto | Objeto da contratação, como o órgão descreveu. | — | 2026-12 |
| `informacao_complementar` | `informacaoComplementar` | texto | Informação complementar da contratação. | — | 2026-12 |
| `e_registro_de_precos` | `srp` | lógico | Verdadeiro quando a contratação é por sistema de registro de preços (SRP). | — | 2026-12 |
| `data_hora_abertura_proposta` | `dataAberturaProposta` | data e hora | Abertura do recebimento de propostas, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `data_hora_encerramento_proposta` | `dataEncerramentoProposta` | data e hora | Encerramento do recebimento de propostas, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `data_hora_publicacao_pncp` | `dataPublicacaoPncp` | data e hora | Publicação da contratação no PNCP, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `data_hora_inclusao` | `dataInclusao` | data e hora | Inclusão da contratação no PNCP, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `data_hora_atualizacao` | `dataAtualizacao` | data e hora | Última atualização da contratação, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `data_hora_atualizacao_global` | `dataAtualizacaoGlobal` | data e hora | Última atualização da contratação ou de qualquer parte dela (itens, resultados, documentos); é o campo que define a janela do endpoint de atualização e decide qual linha é a mais nova, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `link_sistema_origem` | `linkSistemaOrigem` | texto | Endereço da contratação no sistema de origem. | — | 2026-12 |
| `link_processo_eletronico` | `linkProcessoEletronico` | texto | Endereço do processo eletrônico. | — | 2026-12 |
| `nome_usuario` | `usuarioNome` | texto | Nome do usuário (sistema ou órgão) que enviou a contratação ao PNCP. | — | 2026-12 |
| `valor_total_estimado` | `valorTotalEstimado` | decimal | Valor total estimado da contratação, em reais, com até quatro casas decimais (os contratos da fonte têm até quatro; nas contratações de 23/12/2026 eram até duas). | R$ | 2026-12 |
| `valor_total_homologado` | `valorTotalHomologado` | decimal | Valor total homologado da contratação, em reais, com até quatro casas decimais (os contratos da fonte têm até quatro; nas contratações de 23/12/2026 eram até duas); vazio enquanto não há homologação. | R$ | 2026-12 |
| `e_emenda_parlamentar` | `emendaParlamentar` | lógico | Verdadeiro quando a contratação usa recurso de emenda parlamentar; vazio quando a fonte não informa. | — | 2026-12 |

## No lake

- Dataset `pncp/contratacoes`, particionado por `ano` e `mes` **do dia da janela** (a data da atualização, lida do nome do arquivo bruto), não da publicação (`data_hora_publicacao_pncp`); um Parquet por janela vigente.
- O Parquet é tipado pelo contrato de colunas do fetcher (`contratos/contratacoes.columns.toml`), com nomes descritivos em português. Os objetos aninhados do JSON viram colunas (`orgaoEntidade.cnpj` é `cnpj_orgao`, `unidadeOrgao.ufSigla` é `sigla_uf`); a lista `fontesOrcamentarias` fica como texto JSON (`[]` quando vazia). Todos os campos do JSON entram; um campo novo na API faz a conversão do arquivo falhar até entrar no contrato.
- Valores em reais são `decimal(20,4)` (a fonte publica até quatro casas nos contratos; nas contratações de 23/12/2026 eram até duas). Instantes (`data_hora_*`) são `timestamp` em horário de Brasília, sem fuso, como a fonte os publica. CNPJ, códigos e identificadores são texto, com os zeros à esquerda; campos nulos da fonte são nulos (`valor_total_homologado` é nulo em 37 % das linhas de 23/12/2026, as ainda não homologadas).
- Objetos que a API só manda em parte dos registros (sub-rogado, sucedido) deixam as colunas nulas nos demais.

## Cuidados de uso

- **Duplicidade entre janelas.** Para um valor por contratação, tome a linha de maior `data_hora_atualizacao_global` por `numero_controle_pncp`; somar o lake inteiro conta a mesma contratação mais de uma vez.
- **Valor estimado não é gasto.** `valor_total_estimado` é a estimativa do órgão; `valor_total_homologado` só existe depois da homologação.
- **Situação.** Contratação revogada, anulada ou suspensa continua no dado; filtre `codigo_situacao_compra = '1'` para as divulgadas.
- **Data da janela não é data da contratação.** A partição `ano`/`mes` é a da atualização; use `data_hora_publicacao_pncp` ou `ano_compra` para o período da contratação.

## Exemplos

```python
import polars as pl

caminho = "lake/pncp/contratacoes/**/*.parquet"
compras = pl.read_parquet(caminho, hive_partitioning=True)

# versão vigente de cada contratação
vigentes = (
    compras.sort("data_hora_atualizacao_global").group_by("numero_controle_pncp").last()
)

# valor estimado das contratações divulgadas, por modalidade
(
    vigentes.filter(pl.col("codigo_situacao_compra") == "1")
    .group_by("nome_modalidade")
    .agg(pl.col("valor_total_estimado").sum(), pl.len().alias("contratacoes"))
    .sort("valor_total_estimado", descending=True)
)
```

## Referências

- Portal Nacional de Contratações Públicas: https://pncp.gov.br/
- API de consulta (OpenAPI): https://pncp.gov.br/api/consulta/v3/api-docs
