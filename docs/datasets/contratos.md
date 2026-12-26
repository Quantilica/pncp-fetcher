---
dataset:
  id: contratos
  fonte: "pncp"
  titulo: "Contratos e empenhos do PNCP"
  resumo: "Contratos, empenhos e outros instrumentos de contratação publicados no PNCP, uma linha por registro em cada janela diária de atualização em que ele foi lido."
  orgao: "Ministério da Gestão e da Inovação em Serviços Públicos (MGI), Portal Nacional de Contratações Públicas (PNCP)"
  pagina_oficial: "https://pncp.gov.br/"
  licenca: "Sem licença declarada; dados públicos pela Lei 12.527/2011 (LAI) e Decreto 8.777/2016"
  periodicidade: "diária"
  cobertura: {inicio: "2023-01", fim: em-curso}
  unidade: "um contrato ou empenho, como estava ao fim da janela diária em que foi lido"
  granularidade: {espacial: "nacional (órgão e unidade; município pelo código IBGE)", temporal: "dia da última atualização"}
  formato_bruto: "JSON paginado da API de consulta (/v1/contratos/atualizacao), gravado como JSONL com gzip, um registro por linha, datas ISO sem fuso"
  lake: {estado: convertido, particoes: [ano, mes], chave: [numero_controle_pncp, data_hora_atualizacao_global], colunas: 70}
  unidades_de_medida:
    valor_inicial: "R$"
    valor_parcela: "R$"
    valor_global: "R$"
    valor_acumulado: "R$"
    quantidade_parcelas: "parcela"
    numero_retificacao: "retificação"
    sequencial_contrato: "sequencial"
    ano_contrato: "ano"
    ano_contrato_sucedido: "ano"
    sequencial_contrato_sucedido: "sequencial"
  dados_pessoais:
    - {coluna: numero_identificacao_fornecedor, categoria: "CPF do fornecedor pessoa física (tipo_pessoa_fornecedor = PF), sem máscara"}
    - {coluna: nome_fornecedor, categoria: "nome do fornecedor pessoa física"}
    - {coluna: numero_identificacao_subcontratada, categoria: "CPF da subcontratada pessoa física, sem máscara"}
    - {coluna: nome_subcontratada, categoria: "nome da subcontratada pessoa física"}
  eras: []
  revisado_em: 2026-12-25
  versao_fetcher: 0.1.0
---

# Contratos e empenhos do PNCP

## Resumo

Os contratos, empenhos, termos de adesão, cartas-contrato, convênios e demais instrumentos que órgãos públicos publicam no Portal Nacional de Contratações Públicas, com órgão, unidade, fornecedor, objeto, valores, vigência e a ligação com a contratação que os originou. Cada linha é um registro como o PNCP o devolveu na janela diária de atualização em que o fetcher o leu.

## Ficha técnica

<!-- gerado:ficha -->

| Campo | Valor |
|---|---|
| Dataset | `pncp/contratos` |
| Órgão | Ministério da Gestão e da Inovação em Serviços Públicos (MGI), Portal Nacional de Contratações Públicas (PNCP) |
| Página oficial | https://pncp.gov.br/ |
| Licença | Sem licença declarada; dados públicos pela Lei 12.527/2011 (LAI) e Decreto 8.777/2016 |
| Periodicidade | diária |
| Cobertura | 2023-01 a em-curso |
| Unidade (uma linha) | um contrato ou empenho, como estava ao fim da janela diária em que foi lido |
| Granularidade | espacial: nacional (órgão e unidade; município pelo código IBGE); temporal: dia da última atualização |
| Formato bruto | JSON paginado da API de consulta (/v1/contratos/atualizacao), gravado como JSONL com gzip, um registro por linha, datas ISO sem fuso |
| Estado no lake | convertido |
| Partições | `ano`, `mes` |
| Chave | `numero_controle_pncp`, `data_hora_atualizacao_global` |
| Colunas | 70 |
| Unidades de medida | `valor_inicial`: R$; `valor_parcela`: R$; `valor_global`: R$; `valor_acumulado`: R$; `quantidade_parcelas`: parcela; `numero_retificacao`: retificação; `sequencial_contrato`: sequencial; `ano_contrato`: ano; `ano_contrato_sucedido`: ano; `sequencial_contrato_sucedido`: sequencial |
| Dados pessoais | `numero_identificacao_fornecedor` (CPF do fornecedor pessoa física (tipo_pessoa_fornecedor = PF), sem máscara); `nome_fornecedor` (nome do fornecedor pessoa física); `numero_identificacao_subcontratada` (CPF da subcontratada pessoa física, sem máscara); `nome_subcontratada` (nome da subcontratada pessoa física) |
| Eras | nenhuma |
| Revisado em | 2026-12-25 |
| Versão do fetcher | 0.1.0 |

## Origem e coleta

- **Origem:** `GET https://pncp.gov.br/api/consulta/v1/contratos/atualizacao?dataInicial=AAAAMMDD&dataFinal=AAAAMMDD&pagina=N&tamanhoPagina=500`, sem autenticação. Uma consulta por dia; 500 registros por página (o máximo).
- **No bruto:** `contratos/contratos_AAAA-MM-DD@AAAAMMDD.jsonl.gz`; o dia do nome é o da janela (a data da atualização), o carimbo é o dia da coleta. Um registro por linha, como a API o devolveu (objetos aninhados mantidos), ordenado e com `gzip` sem data, para que o mesmo conteúdo dê os mesmos bytes.
- **Janela.** O endpoint `/atualizacao` devolve os contratos cuja `dataAtualizacaoGlobal` caiu no dia, em ordem crescente dela. Um contrato novo entra na janela do dia da publicação; um contrato alterado depois sai da janela anterior e entra na do dia da alteração. A API não marca exclusão: um registro excluído deixa de aparecer.
- **Frescor.** O dia aberto (hoje) não é coletado. Uma janela é conferida de novo no dia seguinte (`PNCP_REVISAR_DIAS`, 1 por padrão), no máximo uma vez a cada 20 h; depois está fechada e não é pedida mais. A conferência que traz o mesmo conteúdo só anota a data; conteúdo diferente vira uma versão nova ao lado da anterior. O que prova que a janela foi coletada é o manifesto (`.manifest.json`) ao lado do arquivo: se o dado foi apagado do disco depois de enviado a outro armazenamento, o manifesto sozinho basta para a janela fechada não ser pedida de novo.
- **Atualização × publicação.** Em 23/12/2026, 61 % das linhas eram contratos publicados no próprio dia e 39 % eram contratos antigos atualizados; só o endpoint de atualização mostra esses últimos.
- **Volume (23/12/2026, uma quarta-feira):** 9.790 contratos em 20 páginas, 135 s e 2,4 MB de bruto; em 24/12 (véspera de Natal), 1.904. A carga histórica de 2023 em diante é o comando `backfill`, explícito.
- **Limite de taxa:** ver a [página da fonte](../README.md). Nesta coleta o dataset ainda não tomou `429`; uma página de 500 registros leva em média 7 s (135 s para as 20 páginas, com 2 s de espaçamento).

## Conteúdo

- Uma linha por contrato (ou empenho) e por janela de atualização lida. O `numero_controle_pncp` (`<CNPJ do órgão>-2-<sequencial>/<ano>`) identifica o registro; a ligação com a contratação é o `numero_controle_pncp_compra` (dataset `contratacoes`).
- **O mesmo registro pode aparecer em mais de uma janela**, uma linha por vez em que foi lido com a `data_hora_atualizacao_global` de então. Dentro de uma janela ele aparece uma vez. A versão vigente é a de maior `data_hora_atualizacao_global`.
- **Cobertura real:** a verificação de 25/12/2026 coletou as janelas de 23 e 24/12/2026. As datas de assinatura vão de 2021 a 2027 (a janela mostra o que foi atualizado, não só o que foi assinado no dia), e há fins de vigência improváveis (2061, 2206, 3926) que a fonte publica como estão.
- **Tipos de registro** (`nome_tipo_contrato`, 23/12/2026): contrato (termo inicial) 59 %, empenho 33 %, outros 6 %, carta contrato 1 %, termo de adesão, comodato, concessão, arrendamento e convênio.
- **Fornecedor** (`tipo_pessoa_fornecedor`, 23/12/2026): PJ 96,6 % (CNPJ de 14 dígitos), PF 3,1 % (CPF de 11 dígitos) e PE 0,3 % (identificador estrangeiro, 9 dígitos).

## Variáveis

Tabela derivada do contrato de colunas do fetcher: a coluna "Na fonte" mostra a chave do JSON (objetos aninhados como `<objeto>_<campo>`) e "Coluna no lake" o nome gravado no Parquet.

| Coluna no lake | Na fonte | Tipo | Descrição | Unidade / códigos | Período |
|---|---|---|---|---|---|
| `numero_controle_pncp` | `numeroControlePNCP` | texto | Número de controle PNCP do contrato ou empenho (CNPJ do órgão, tipo 2, sequencial e ano, por exemplo 07854402000100-2-000136/2025). Identifica o registro; ele aparece em mais de uma linha quando foi atualizado em mais de uma janela. | — | 2026-12 |
| `numero_controle_pncp_compra` | `numeroControlePncpCompra` | texto | Número de controle PNCP da contratação que originou o contrato. | — | 2026-12 |
| `numero_controle_pncp_ata` | `numeroControlePncpAta` | texto | Número de controle PNCP da ata de registro de preços de origem, quando houver. | — | 2026-12 |
| `numero_controle_pncp_sucedido` | `numeroControlePNCPSucedido` | texto | Número de controle PNCP do contrato que este sucede, quando houver. | — | 2026-12 |
| `numero_retificacao` | `numeroRetificacao` | inteiro | Número da retificação do registro (0 quando nunca foi retificado). | retificação | 2026-12 |
| `sequencial_contrato` | `sequencialContrato` | inteiro | Sequencial do contrato no órgão e no ano. | sequencial | 2026-12 |
| `cnpj_orgao` | `orgaoEntidade_cnpj` | texto | CNPJ do órgão responsável pelo contrato, só dígitos, como a fonte publica. | — | 2026-12 |
| `nome_orgao` | `orgaoEntidade_razaoSocial` | texto | Razão social do órgão responsável pelo contrato. | — | 2026-12 |
| `codigo_poder_orgao` | `orgaoEntidade_poderId` | texto | Poder do órgão responsável pelo contrato (E executivo, L legislativo, J judiciário; N também aparece na fonte). | — | 2026-12 |
| `codigo_esfera_orgao` | `orgaoEntidade_esferaId` | texto | Esfera do órgão responsável pelo contrato (F federal, E estadual, M municipal, D distrital; N também aparece na fonte). | — | 2026-12 |
| `sigla_uf` | `unidadeOrgao_ufSigla` | texto | Sigla da UF da unidade contratante. | — | 2026-12 |
| `nome_uf` | `unidadeOrgao_ufNome` | texto | Nome da UF da unidade contratante. | — | 2026-12 |
| `nome_municipio` | `unidadeOrgao_municipioNome` | texto | Nome do município da unidade contratante. | — | 2026-12 |
| `codigo_municipio_ibge` | `unidadeOrgao_codigoIbge` | texto | Código IBGE do município da unidade contratante (7 dígitos), como texto. | — | 2026-12 |
| `codigo_unidade` | `unidadeOrgao_codigoUnidade` | texto | Código da unidade contratante no órgão, como texto. | — | 2026-12 |
| `nome_unidade` | `unidadeOrgao_nomeUnidade` | texto | Nome da unidade contratante. | — | 2026-12 |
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
| `codigo_tipo_parte_envolvida` | `tipoParteEnvolvida_id` | texto | Código do papel de outro órgão no contrato: 1 gerenciadora, 2 participante, 3 não participante. | — | 2026-12 |
| `nome_tipo_parte_envolvida` | `tipoParteEnvolvida_nome` | texto | Nome do papel do outro órgão no contrato. | — | 2026-12 |
| `cnpj_orgao_parte_envolvida` | `orgaoParteEnvolvida_cnpj` | texto | CNPJ do outro órgão envolvido, só dígitos. | — | 2026-12 |
| `nome_orgao_parte_envolvida` | `orgaoParteEnvolvida_nome` | texto | Nome do outro órgão envolvido. | — | 2026-12 |
| `codigo_unidade_parte_envolvida` | `unidadeOrgaoParteEnvolvida_codigoUnidade` | texto | Código da unidade do outro órgão envolvido, como texto. | — | 2026-12 |
| `nome_unidade_parte_envolvida` | `unidadeOrgaoParteEnvolvida_nome` | texto | Nome da unidade do outro órgão envolvido. | — | 2026-12 |
| `orgao_sucedido` | `orgaoEntidadeSucedido` | texto | Órgão do contrato sucedido, em texto JSON, como a fonte publica (a OpenAPI não descreve os campos). | — | 2026-12 |
| `unidade_sucedida` | `unidadeOrgaoSucedido` | texto | Unidade do contrato sucedido, em texto JSON, como a fonte publica (a OpenAPI não descreve os campos). | — | 2026-12 |
| `ano_contrato_sucedido` | `anoSucedido` | inteiro | Ano do contrato sucedido. | ano | 2026-12 |
| `sequencial_contrato_sucedido` | `sequencialSucedido` | inteiro | Sequencial do contrato sucedido. | sequencial | 2026-12 |
| `codigo_tipo_contrato` | `tipoContrato_id` | texto | Código do tipo do registro: 1 contrato (termo inicial), 2 comodato, 3 arrendamento, 4 concessão, 5 termo de adesão, 6 convênio, 7 empenho, 8 outros, 12 carta contrato. | — | 2026-12 |
| `nome_tipo_contrato` | `tipoContrato_nome` | texto | Nome do tipo do registro (por exemplo Contrato (termo inicial), Empenho, Termo de Adesão). | — | 2026-12 |
| `numero_contrato_empenho` | `numeroContratoEmpenho` | texto | Número do contrato ou do empenho no órgão, como texto. | — | 2026-12 |
| `ano_contrato` | `anoContrato` | inteiro | Ano do contrato. | ano | 2026-12 |
| `processo` | `processo` | texto | Número do processo administrativo, como o órgão informou. | — | 2026-12 |
| `codigo_categoria_processo` | `categoriaProcesso_id` | texto | Código da categoria do processo: 1 cessão, 2 compras, 3 informática (TIC), 4 internacional, 5 locação de imóveis, 6 mão de obra, 7 obras, 8 serviços, 9 serviços de engenharia, 10 serviços de saúde, 11 alienação de bens móveis e imóveis. | — | 2026-12 |
| `nome_categoria_processo` | `categoriaProcesso_nome` | texto | Nome da categoria do processo (Compras, Serviços, Obras, entre outras). | — | 2026-12 |
| `e_receita` | `receita` | lógico | Verdadeiro quando o contrato gera receita para o órgão. | — | 2026-12 |
| `tipo_pessoa_fornecedor` | `tipoPessoa` | texto | Tipo do fornecedor: PJ (pessoa jurídica), PF (pessoa física) ou PE (pessoa estrangeira). | — | 2026-12 |
| `numero_identificacao_fornecedor` | `niFornecedor` | texto | Número de identificação do fornecedor: CNPJ (14 dígitos) em PJ, CPF (11 dígitos) em PF, ou o identificador estrangeiro. Dado pessoal quando o fornecedor é PF; publicado pela fonte e mantido aqui como ela o publica. | — | 2026-12 |
| `nome_fornecedor` | `nomeRazaoSocialFornecedor` | texto | Nome ou razão social do fornecedor. Dado pessoal quando o fornecedor é PF. | — | 2026-12 |
| `codigo_pais_fornecedor` | `codigoPaisFornecedor` | texto | Código do país do fornecedor estrangeiro. | — | 2026-12 |
| `tipo_pessoa_subcontratada` | `tipoPessoaSubContratada` | texto | Tipo da subcontratada: PJ, PF ou PE. | — | 2026-12 |
| `numero_identificacao_subcontratada` | `niFornecedorSubContratado` | texto | Número de identificação da subcontratada (CNPJ, CPF ou identificador estrangeiro). Dado pessoal quando é PF. | — | 2026-12 |
| `nome_subcontratada` | `nomeFornecedorSubContratado` | texto | Nome ou razão social da subcontratada. Dado pessoal quando é PF. | — | 2026-12 |
| `objeto_contrato` | `objetoContrato` | texto | Objeto do contrato, como o órgão descreveu. | — | 2026-12 |
| `informacao_complementar` | `informacaoComplementar` | texto | Informação complementar do contrato. | — | 2026-12 |
| `e_fruto_de_adesao` | `frutoAdesao` | lógico | Verdadeiro quando o contrato resulta de adesão a ata de registro de preços; vazio quando a fonte não informa. | — | 2026-12 |
| `possui_remanejamento` | `temRemanejamento` | lógico | Verdadeiro quando há remanejamento; vazio quando a fonte não informa. | — | 2026-12 |
| `valor_inicial` | `valorInicial` | decimal | Valor inicial do contrato, em reais, com até quatro casas decimais (a fonte publica até quatro; na maioria dos registros são duas). | R$ | 2026-12 |
| `quantidade_parcelas` | `numeroParcelas` | inteiro | Número de parcelas do contrato. | parcela | 2026-12 |
| `valor_parcela` | `valorParcela` | decimal | Valor de cada parcela, em reais, com até quatro casas decimais (a fonte publica até quatro; na maioria dos registros são duas). | R$ | 2026-12 |
| `valor_global` | `valorGlobal` | decimal | Valor global do contrato, em reais, com até quatro casas decimais (a fonte publica até quatro; na maioria dos registros são duas). | R$ | 2026-12 |
| `valor_acumulado` | `valorAcumulado` | decimal | Valor acumulado do contrato (com aditivos), em reais, com até quatro casas decimais (a fonte publica até quatro; na maioria dos registros são duas); vazio quando a fonte não informa. | R$ | 2026-12 |
| `data_assinatura` | `dataAssinatura` | data | Assinatura do contrato. | — | 2026-12 |
| `data_vigencia_inicio` | `dataVigenciaInicio` | data | Início da vigência. | — | 2026-12 |
| `data_vigencia_fim` | `dataVigenciaFim` | data | Fim da vigência. | — | 2026-12 |
| `data_hora_publicacao_pncp` | `dataPublicacaoPncp` | data e hora | Publicação do registro no PNCP, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `data_hora_atualizacao` | `dataAtualizacao` | data e hora | Última atualização do registro, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `data_hora_atualizacao_global` | `dataAtualizacaoGlobal` | data e hora | Última atualização do registro ou de qualquer parte dele; é o campo que define a janela do endpoint de atualização e decide qual linha é a mais nova, em horário de Brasília (a fonte não informa o fuso). | — | 2026-12 |
| `nome_usuario` | `usuarioNome` | texto | Nome do usuário (sistema ou órgão) que enviou o registro ao PNCP. | — | 2026-12 |
| `identificador_cipi` | `identificadorCipi` | texto | Identificador do contrato no Cadastro Integrado de Projetos de Investimento (CIPI), quando houver. | — | 2026-12 |
| `url_cipi` | `urlCipi` | texto | Endereço do projeto no CIPI, quando houver. | — | 2026-12 |
| `e_emenda_parlamentar` | `emendaParlamentar` | lógico | Verdadeiro quando o contrato usa recurso de emenda parlamentar; vazio quando a fonte não informa. | — | 2026-12 |

## No lake

- Dataset `pncp/contratos`, particionado por `ano` e `mes` **do dia da janela** (a data da atualização, lida do nome do arquivo bruto), não da publicação (`data_hora_publicacao_pncp`); um Parquet por janela vigente.
- O Parquet é tipado pelo contrato de colunas do fetcher (`contratos/contratos.columns.toml`), com nomes descritivos em português. Os objetos aninhados do JSON viram colunas (`orgaoEntidade.cnpj` é `cnpj_orgao`); `orgaoEntidadeSucedido` e `unidadeOrgaoSucedido`, que a OpenAPI não descreve, ficam como texto JSON. Todos os campos do JSON entram; um campo novo na API faz a conversão do arquivo falhar até entrar no contrato.
- Valores em reais são `decimal(20,4)`: a fonte publica até quatro casas (em 23/12/2026, 3,4 % das parcelas tinham mais de duas). Datas são `date`; instantes (`data_hora_*`) são `timestamp` em horário de Brasília, sem fuso, como a fonte os publica. CNPJ, CPF, códigos e identificadores são texto, com os zeros à esquerda; campos nulos da fonte são nulos.
- Colunas dos objetos que a API só manda em parte dos registros (sub-rogado, parte envolvida) ficam nulas nos demais.

## Cuidados de uso

- **Duplicidade entre janelas.** Para um valor por contrato, tome a linha de maior `data_hora_atualizacao_global` por `numero_controle_pncp`; somar o lake inteiro conta o mesmo contrato mais de uma vez. As janelas relidas depois (a revisita) perdem os registros que já mudaram de dia, mas as janelas fechadas guardam a versão da época.
- **Empenho não é contrato.** `nome_tipo_contrato = Empenho` (33 % em 23/12/2026) e `Outros` misturam-se aos contratos; some valores por tipo.
- **Valores extremos.** O maior `valor_global` de 23/12/2026 foi R$ 45,6 bilhões; há contratos com valor zero. Confira o objeto antes de agregar.
- **Tipo de fornecedor × identificador.** `tipo_pessoa_fornecedor` nem sempre casa com o tamanho de `numero_identificacao_fornecedor`: nas janelas de 23 e 24/12/2026, 4 de 401 fornecedores PF tinham 14 dígitos (CNPJ de microempreendedor, por exemplo), 50 de 68 PE tinham 14 e 2 de 11.225 PJ tinham 11. Para separar CPF de CNPJ, use o tamanho do identificador.
- **Pessoa física.** `numero_identificacao_fornecedor` traz CPF (sem máscara) quando `tipo_pessoa_fornecedor = PF`; o lake guarda o que a fonte publica.
- **Exclusão.** A API não sinaliza registro excluído; ele só deixa de aparecer nas janelas seguintes. O lake nunca apaga linha.

## Exemplos

```python
import polars as pl

caminho = "lake/pncp/contratos/**/*.parquet"
contratos = pl.read_parquet(caminho, hive_partitioning=True)

# versão vigente de cada contrato
vigentes = (
    contratos.sort("data_hora_atualizacao_global")
    .group_by("numero_controle_pncp")
    .last()
)

# valor global contratado por UF, só contratos (termo inicial)
(
    vigentes.filter(pl.col("codigo_tipo_contrato") == "1")
    .group_by("sigla_uf")
    .agg(pl.col("valor_global").sum())
    .sort("valor_global", descending=True)
)
```

## Referências

- Portal Nacional de Contratações Públicas: https://pncp.gov.br/
- API de consulta (OpenAPI): https://pncp.gov.br/api/consulta/v3/api-docs
