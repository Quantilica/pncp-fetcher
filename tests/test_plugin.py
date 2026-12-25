"""Plugin do fetcher: política de frescor declarada e saída padrão do SDK."""

from __future__ import annotations

from pathlib import Path

from quantilica.core.sync import FreshnessPolicy

from pncp_fetcher.plugin import fetcher


def test_politica_de_frescor_declarada() -> None:
    """A política é uma escolha da fonte: o plugin a declara, não herda o padrão."""
    assert fetcher.freshness_policy is not None
    assert isinstance(fetcher.freshness_policy, FreshnessPolicy)


def test_saida_padrao_e_a_do_sdk() -> None:
    """Sem ``default_output`` no plugin, o SDK usa ``/data/<id>`` (norma de CLI)."""
    assert fetcher.default_output == Path("/data/pncp")
