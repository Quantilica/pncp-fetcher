# Portal Nacional de Contratações Públicas (`pncp`)

O `pncp-fetcher` coleta dados abertos do **Portal Nacional de Contratações Públicas** (PNCP) e os converte para o lake em Parquet particionado.

| Dataset | O que é | Origem | Período | Página |
|---|---|---|---|---|
| `contratacoes` | Contratações (licitações, dispensas, inexigibilidades e demais) atualizadas em cada dia | `GET /v1/contratacoes/atualizacao`, uma janela por dia | 2023 em diante | [contratacoes](datasets/contratacoes.md) |
| `contratos` | Contratos e empenhos atualizados em cada dia | `GET /v1/contratos/atualizacao`, uma janela por dia | 2023 em diante | [contratos](datasets/contratos.md) |

## Como a fonte publica

O PNCP, mantido pelo Ministério da Gestão e da Inovação em Serviços Públicos, reúne as contratações da Lei 14.133/2021 de órgãos federais, estaduais e municipais. Os dados abertos vêm de uma **API REST de consulta** sem autenticação (`https://pncp.gov.br/api/consulta/v1`; a especificação OpenAPI está em `/api/consulta/v3/api-docs`), que devolve JSON paginado. A sondagem de 25/12/2026 conferiu o que segue.

- **Janela por data.** Os endpoints de consulta recebem `dataInicial` e `dataFinal` (`AAAAMMDD`, inclusivas). O pacote usa os endpoints `/atualizacao`, que devolvem os registros cuja `dataAtualizacaoGlobal` cai no dia: um registro novo entra na janela do dia da publicação, e um registro alterado depois sai da janela anterior e entra na do dia da alteração. A janela mostra sempre o estado atual do registro, em ordem crescente de `dataAtualizacaoGlobal`. Por isso a união das janelas de dias seguidos tem a versão mais recente de todo registro que mudou, de qualquer idade, sem depender de revisitar as janelas antigas.
- **Páginas.** `pagina` começa em 1; `tamanhoPagina` vai de 10 a 50 em `/contratacoes/*` e de 10 a 500 em `/contratos/*`. A resposta traz `totalRegistros`, `totalPaginas`, `numeroPagina` e `paginasRestantes`. Uma consulta sem resultado e uma página além da última respondem `204`, sem corpo.
- **Modalidade.** `/contratacoes/*` exige `codigoModalidadeContratacao`; sem ele a API responde `403`, que não é bloqueio. Os códigos em uso são 1 a 15. O plano de safra e o manual da API listam 1 a 14; a **15 (chamada pública)** traz dados (3 contratações em 23/12/2026) e entra na consulta. 0, 16, 17, 20 e 99 respondem `204`.
- **Identificação.** O `numeroControlePNCP` identifica a contratação e o contrato (`<CNPJ do órgão>-<tipo>-<sequencial>/<ano>`; tipo 1 é contratação, 2 é contrato).
- **Alteração.** Não há marca de exclusão nem de versão: o registro alterado vem inteiro, com `dataAtualizacao` e `dataAtualizacaoGlobal` novas. A contratação traz `situacaoCompraId` (1 divulgada, 2 revogada, 3 anulada, 4 suspensa); o contrato traz `numeroRetificacao`. Um registro excluído simplesmente deixa de aparecer (e a coleta não o apaga do bruto).
- **Volume.** Um dia útil de dezembro de 2026 (23/12) teve 9.790 contratos e milhares de contratações atualizados. Os números estão na página de cada dataset.
- **Limite de taxa.** A API não declara limite e não manda `Retry-After`. Ela responde `429` com corpo HTML ("Limite de Requisições Excedido") quando o ritmo passa de um limite não documentado; a liberação leva cerca de 100 s. Medido em 25/12/2026: com 2 s entre requisições, 4 respostas `429` em 219 requisições seguidas (a primeira depois de cerca de 54), cada uma resolvida por uma pausa de 60 s; com 3 s, nenhuma em 199 requisições seguidas (a mesma janela de 23/12) nem em outras 77 (24/12), e a coleta inteira da janela saiu mais rápida (596 s contra 680 s). O pacote espaça as requisições em 3 s (`PNCP_INTERVALO`), faz uma por vez e, num `429`, pausa o host inteiro por 60 s, dobrando até 300 s.

## Relações com outras fontes

Os CNPJ de órgão e de fornecedor (14 dígitos, texto) cruzam com `rfb-cnpj`; o `codigo_municipio_ibge` (7 dígitos), com `ibge-referencia`. Os contratos ligam-se às contratações pelo `numero_controle_pncp_compra`.

## Quebras que valem para mais de um conjunto

- **Dados pessoais.** Em `contratos`, fornecedores e subcontratadas que são pessoa física (`tipo_pessoa_fornecedor = PF`, cerca de 3 % dos contratos de 23/12/2026) trazem CPF e nome. O lake guarda o que a fonte publica, sem máscara; o tratamento de exibição é de quem serve o dado.
- **Fora da R1.** Itens e resultados (uma requisição por compra), atas de registro de preços (`/atas`, que com uma janela de um dia devolveu 487.200 registros na sondagem de 27/10/2026 e ainda não foi entendido), o plano de contratações anual (`/pca`, que respondeu `500`) e 2021–2022.
