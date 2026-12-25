# Changelog

Todas as alterações notáveis neste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/),
e este projeto adere ao [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [0.1.0] - 2026-12-25

### Adicionado
- Versão inicial do pacote `pncp-fetcher` (`quantilica pncp`).
- Suporte a `list`, `check`, `sync` e verificação de frescor via SDK `FetcherApp`.
- Casca da CLI (`cli.py`), `convert` do plugin e testes de molde (`tests/test_kit.py`) vêm do kit do fetcher (`quantilica-core` 0.40.0).

- Conversor Universal Hive Parquet Lake com `DatasetSpec` em `lake.py`, contrato de colunas tipado por dataset (`contratos/*.columns.toml`) e dataset de exemplo (`principal`) com documentação e testes de lake tipado.

