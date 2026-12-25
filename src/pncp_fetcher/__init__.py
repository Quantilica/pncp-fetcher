"""Coletor e conversor Lake Hive dos dados abertos do PNCP (Portal Nacional de
Contratações Públicas): contratações e contratos."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("pncp-fetcher")
except PackageNotFoundError:
    __version__ = "0.0.0"

__all__ = ["__version__"]
