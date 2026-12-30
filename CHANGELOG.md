# Changelog

Todas as alterações notáveis neste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/),
e este projeto adere ao [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [0.1.2] - 2026-12-30

### Corrigido
- `quantilica pncp check` volta a funcionar com o `quantilica-cli` 0.38.1 em diante: a opção nova que o `check` passa ao montar o catálogo derrubava o comando com `TypeError`. O `sync` não era afetado.

## [0.1.1] - 2026-12-26

### Corrigido
- Janela já coletada vale como pronta pelo manifesto (`.manifest.json`) mesmo sem o arquivo de dados no disco (apagado depois de enviado a outro armazenamento): o `sync` deixa de baixar de novo as janelas dos últimos dias a cada execução e o `backfill` relançado não refaz as janelas já coletadas. As regras são as de antes (`completa`, conferência, janela fechada, `PNCP_REVISAR_DIAS`); manifesto ilegível ou sem `completa` não vale. A conferência com o mesmo conteúdo anota a data no manifesto sem gravar versão nova, e uma coleta nova não reaproveita o nome de uma versão que só tem manifesto. O `convert` e o inventário continuam lendo só arquivos de dados. A anotação de `verificado_em` num manifesto cujo dado já saiu do disco é local: a cópia já enviada ao armazenamento guarda a data da primeira coleta.
- O sufixo de hora do carimbo de uma segunda coleta do mesmo dia (`@AAAAMMDDTHHMMSS`) usa o dia do próprio carimbo e a hora de Brasília, em vez de data e hora em UTC: uma coleta depois das 21 h passava à frente da coleta do dia seguinte e a versão vigente ficava a mais velha. Arquivos já gravados com a hora em UTC continuam sendo lidos; só o caso raro de segunda coleta depois das 21 h de Brasília carrega o carimbo do dia seguinte.
- O `backfill` para depois de três janelas com falha **seguidas**, como a mensagem já dizia: o contador contava as falhas do total e passa a ser zerado a cada janela coletada e a cada dataset (janela pulada como já pronta não conta nem zera). O resumo continua listando todas as janelas com falha.

## [0.1.0] - 2026-12-25

### Adicionado
- Versão inicial do pacote `pncp-fetcher` (`quantilica pncp`): coleta incremental diária das contratações e dos contratos do PNCP pelos endpoints `/atualizacao` da API de consulta (`contratacoes/atualizacao`, uma consulta por modalidade de 1 a 15, e `contratos/atualizacao`).
- Catálogo com uma janela por dia e por dataset, de 2023-01-01 até ontem (Brasília); o `list` mostra todas e o `sync` baixa só as dos últimos 7 dias fechados (`PNCP_JANELA_DIAS`). O dia aberto nunca é coletado.
- Frescor por janela: conferida de novo no dia seguinte (`PNCP_REVISAR_DIAS`) para pegar atualização atrasada, no máximo uma vez a cada 20 h, e fechada depois disso; versão nova do bruto só quando o conteúdo muda.
- Checkpoint por página em `<saída>/.coleta/`: uma janela interrompida recomeça da página em que parou, e a janela só é dada como completa quando os registros lidos fecham com o `totalRegistros` da API.
- Comando `backfill` (`--desde`, `--ate`, `--max-minutos`) para a carga histórica de 2023 em diante, retomável e fora do `sync`.
- Política de limite de taxa do host (`pncp.gov.br`): uma requisição por vez a cada 3 s (`PNCP_INTERVALO`) e, num `429` (corpo HTML, sem `Retry-After`), pausa do host por 60 s dobrando até 300 s; o disjuntor do core não é ligado.
- Bruto fiel: JSONL com gzip, um registro por linha como a API o devolveu, determinístico (mesmo conteúdo, mesmos bytes), com o registro repetido entre páginas reduzido à versão mais nova.
- Conversor do lake (com `inventory()`) para os datasets `contratacoes` (66 colunas) e `contratos` (70 colunas), tipados por contrato de colunas: valores em reais `decimal(20,4)`, instantes `timestamp`, datas `date`, códigos, CNPJ e CPF como texto; partição `ano`/`mes` do dia da janela.
- Documentação por dataset (`docs/`), esquema de referência e testes sem rede (servidor falso com paginação, `429` em HTML com e sem `Retry-After`, `500`, `204`, retomada de checkpoint, registro atualizado, viradas de mês e de ano, lake tipado e o kit do fetcher).
- **Limite conhecido:** cada registro aparece no lake uma vez por janela em que foi lido; a versão vigente é a de maior `data_hora_atualizacao_global` por `numero_controle_pncp`.
- **Fora desta versão:** itens e resultados de cada compra, atas, PCA e 2021–2022.
