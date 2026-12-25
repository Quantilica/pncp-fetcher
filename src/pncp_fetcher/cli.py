"""Standalone command-line interface for pncp-fetcher."""

from __future__ import annotations

from quantilica.core.standalone import load_host_app, standalone_main

app, _PLUGIN_ERROR = load_host_app(f"{__package__}.plugin")


def main(argv: list[str] | None = None) -> None:
    """Execute the command-line interface."""
    standalone_main(app, _PLUGIN_ERROR, install_name="pncp", argv=argv)


if __name__ == "__main__":
    main()
