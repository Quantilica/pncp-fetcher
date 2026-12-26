"""Servidor falso da API de consulta do PNCP (sem rede) e construtores de registros.

O servidor sabe o que a API real faz e que a sondagem de 25/12/2026 mediu: ``204`` sem
corpo para consulta sem resultado e para página além da última, ``403`` quando falta
``codigoModalidadeContratacao``, ``400`` para ``tamanhoPagina`` fora de 10 a 50
(contratações) ou 10 a 500 (contratos), e paginação com ``totalRegistros``,
``totalPaginas``, ``numeroPagina`` e ``paginasRestantes``. O ``roteiro`` força respostas
antes do comportamento normal: 429 com corpo HTML (com e sem ``Retry-After``) e 500.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

PREFIXO = "/api/consulta/v1/"
HTML_429 = (
    "<html><head><title>Erro</title></head><body><h1>Limite de Requisições "
    "Excedido</h1></body></html>"
)
PAGINA_MAXIMA = {"contratacoes/atualizacao": 50, "contratos/atualizacao": 500}


def contratacao(
    numero: int,
    dia: str = "2026-12-23",
    *,
    modalidade: int = 6,
    atualizacao: str | None = None,
    situacao: int = 1,
    valor: float = 74748.13,
) -> dict[str, Any]:
    """Uma contratação como a API a devolve (objetos aninhados e lista de fontes)."""
    quando = atualizacao or f"{dia}T08:00:{numero % 60:02d}"
    return {
        "numeroControlePNCP": f"05550055000199-1-{numero:06d}/2026",
        "sequencialCompra": numero,
        "numeroCompra": f"{numero:04d}",
        "anoCompra": 2026,
        "processo": f"26.2.{numero:09d}-3",
        "situacaoCompraId": situacao,
        "situacaoCompraNome": "Divulgada no PNCP" if situacao == 1 else "Revogada",
        "orgaoEntidade": {
            "cnpj": "05550055000199",
            "esferaId": "M",
            "poderId": "E",
            "razaoSocial": "INSTITUTO DE PREVIDENCIA DE CANOAS",
        },
        "unidadeOrgao": {
            "codigoIbge": "4304606",
            "codigoUnidade": "000194",
            "municipioNome": "Canoas",
            "nomeUnidade": "Instituto de Previdência de Canoas",
            "ufNome": "Rio Grande do Sul",
            "ufSigla": "RS",
        },
        "orgaoSubRogado": None,
        "unidadeSubRogada": None,
        "tipoInstrumentoConvocatorioCodigo": 1,
        "tipoInstrumentoConvocatorioNome": "Edital",
        "modalidadeId": modalidade,
        "modalidadeNome": "Pregão - Eletrônico" if modalidade == 6 else "Dispensa",
        "justificativaPresencial": None,
        "modoDisputaId": 1,
        "modoDisputaNome": "Aberto",
        "amparoLegal": {
            "codigo": 1,
            "descricao": "pregão: modalidade obrigatória para bens comuns",
            "nome": "Lei 14.133/2021, Art. 28, I",
        },
        "fontesOrcamentarias": [
            {"codigo": 4, "nome": "Federal", "descricao": "Recurso federal"}
        ]
        if numero % 2
        else [],
        "objetoCompra": f"Aquisição de aparelhos, lote {numero}",
        "informacaoComplementar": None,
        "srp": bool(numero % 2),
        "dataAberturaProposta": f"{dia}T08:00:00" if numero % 3 else None,
        "dataEncerramentoProposta": "2027-01-06T13:01:00" if numero % 3 else None,
        "dataPublicacaoPncp": f"{dia}T00:00:38",
        "dataInclusao": f"{dia}T00:00:38",
        "dataAtualizacao": quando,
        "dataAtualizacaoGlobal": quando,
        "linkSistemaOrigem": "https://exemplo.invalid/editais/1",
        "linkProcessoEletronico": None,
        "usuarioNome": "PROCERGS",
        "valorTotalEstimado": valor,
        "valorTotalHomologado": None,
        "emendaParlamentar": None,
    }


def contrato(
    numero: int,
    dia: str = "2026-12-23",
    *,
    atualizacao: str | None = None,
    valor: float = 3180998.0,
    pessoa: str = "PJ",
) -> dict[str, Any]:
    """Um contrato como a API o devolve."""
    quando = atualizacao or f"{dia}T09:00:{numero % 60:02d}"
    return {
        "sequencialContrato": numero,
        "orgaoEntidade": {
            "cnpj": "07854402000100",
            "esferaId": "M",
            "poderId": "E",
            "razaoSocial": "EMPRESA MUNICIPAL DE AGUA",
        },
        "unidadeOrgao": {
            "codigoIbge": "4202008",
            "codigoUnidade": "15",
            "municipioNome": "Balneário Camboriú",
            "nomeUnidade": "EMASA",
            "ufNome": "Santa Catarina",
            "ufSigla": "SC",
        },
        "orgaoSubRogado": None,
        "unidadeSubRogada": None,
        "tipoContrato": {"id": 1, "nome": "Contrato (termo inicial)"},
        "numeroContratoEmpenho": f"{numero}/2025",
        "anoContrato": 2025,
        "processo": "PE 046/2025",
        "categoriaProcesso": {"id": 2, "nome": "Compras"},
        "receita": False,
        "tipoPessoa": pessoa,
        "niFornecedor": "00331788007555" if pessoa == "PJ" else "09367651591",
        "nomeRazaoSocialFornecedor": "AIR LIQUIDE BRASIL LTDA",
        "codigoPaisFornecedor": None,
        "tipoPessoaSubContratada": None,
        "niFornecedorSubContratado": None,
        "nomeFornecedorSubContratado": None,
        "objetoContrato": f"Fornecimento de oxigênio, parcela {numero}",
        "informacaoComplementar": None,
        "frutoAdesao": None,
        "temRemanejamento": None,
        "valorInicial": valor,
        "numeroParcelas": 1,
        "valorParcela": valor,
        "valorGlobal": valor,
        "valorAcumulado": None,
        "dataAssinatura": "2025-12-23",
        "dataVigenciaInicio": "2025-12-23",
        "dataVigenciaFim": "2027-08-23",
        "dataPublicacaoPncp": "2026-01-21T17:04:18",
        "dataAtualizacao": "2026-01-21T17:04:18",
        "dataAtualizacaoGlobal": quando,
        "usuarioNome": "Pública Tecnologia Ltda.",
        "identificadorCipi": None,
        "urlCipi": None,
        "emendaParlamentar": None,
        "numeroControlePNCP": f"07854402000100-2-{numero:06d}/2025",
        "numeroControlePncpCompra": "07854402000100-1-000156/2025",
        "numeroControlePncpAta": None,
        "numeroRetificacao": 0,
    }


class FakePncp:
    """A API falsa. ``dados[(endpoint, 'AAAAMMDD', modalidade)]`` são os registros."""

    def __init__(self) -> None:
        self.dados: dict[tuple[str, str, int | None], list[dict[str, Any]]] = {}
        self.requisicoes: list[dict[str, str]] = []
        self.roteiro: deque[tuple[int, str, dict[str, str]]] = deque()
        self.cai_apos: int | None = None
        """Depois de tantas requisições normais, responde 500 a todas."""
        self.normais = 0
        self.dias_com_erro: set[str | tuple[str, str]] = set()
        """Dias (``AAAAMMDD``) ou pares ``(endpoint, dia)`` que respondem sempre 500."""
        self._servidor: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # -- roteiro -------------------------------------------------------------

    def agendar_429_html(self, retry_after: str | None = None, vezes: int = 1) -> None:
        """Os próximos pedidos levam 429 com corpo HTML (``Retry-After`` opcional)."""
        cab = {"Retry-After": retry_after} if retry_after else {}
        for _ in range(vezes):
            self.roteiro.append((429, HTML_429, cab))

    def agendar_500(self, vezes: int = 1) -> None:
        """Os próximos pedidos levam 500 com corpo de texto."""
        for _ in range(vezes):
            self.roteiro.append((500, "erro interno", {}))

    def poe(
        self,
        endpoint: str,
        dia: str,
        registros: list[dict[str, Any]],
        modalidade: int | None = None,
    ) -> None:
        """Define os registros da janela (``dia`` em ``AAAA-MM-DD``) de um endpoint."""
        self.dados[(endpoint, dia.replace("-", ""), modalidade)] = list(registros)

    def paginas_pedidas(self) -> int:
        """Quantas requisições chegaram."""
        return len(self.requisicoes)

    # -- servidor ------------------------------------------------------------

    @property
    def base_url(self) -> str:
        """Base da API falsa (com o prefixo ``/api/consulta/v1``)."""
        assert self._servidor is not None
        return (
            f"http://127.0.0.1:{self._servidor.server_address[1]}{PREFIXO.rstrip('/')}"
        )

    def iniciar(self) -> None:
        """Sobe o servidor numa thread."""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                fake._atender(self)

            def log_message(self, *args: Any) -> None:  # silencia o stderr
                return

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(
            target=self._servidor.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        )
        self._thread.start()

    def parar(self) -> None:
        """Derruba o servidor."""
        if self._servidor is not None:
            self._servidor.shutdown()
            self._servidor.server_close()

    def _responder(
        self,
        h: BaseHTTPRequestHandler,
        status: int,
        corpo: str = "",
        cab: dict[str, str] | None = None,
        tipo: str = "application/json",
    ) -> None:
        dados = corpo.encode("utf-8")
        h.send_response(status)
        h.send_header("Content-Type", tipo)
        h.send_header("Content-Length", str(len(dados)))
        for k, v in (cab or {}).items():
            h.send_header(k, v)
        h.end_headers()
        if status != 204:
            h.wfile.write(dados)

    def _atender(self, h: BaseHTTPRequestHandler) -> None:
        partes = urlsplit(h.path)
        q = {k: v[0] for k, v in parse_qs(partes.query).items()}
        endpoint = partes.path.removeprefix(PREFIXO)
        self.requisicoes.append({"endpoint": endpoint, **q})
        if self.roteiro:
            status, corpo, cab = self.roteiro.popleft()
            self._responder(
                h, status, corpo, cab, "text/html" if status == 429 else "text/plain"
            )
            return
        dia_pedido = q.get("dataInicial", "")
        if dia_pedido in self.dias_com_erro or (
            (endpoint, dia_pedido) in self.dias_com_erro
        ):
            self._responder(h, 500, "erro interno", tipo="text/plain")
            return
        if self.cai_apos is not None and self.normais >= self.cai_apos:
            self._responder(h, 500, "erro interno", tipo="text/plain")
            return
        self.normais += 1
        maximo = PAGINA_MAXIMA.get(endpoint)
        if maximo is None:
            self._responder(h, 404, "{}")
            return
        modalidade = q.get("codigoModalidadeContratacao")
        if endpoint.startswith("contratacoes") and modalidade is None:
            self._responder(h, 403, "Forbidden", tipo="text/plain")
            return
        try:
            tamanho, pagina = int(q["tamanhoPagina"]), int(q["pagina"])
            dia = q["dataInicial"]
            assert len(dia) == 8 and q["dataFinal"] == dia
        except (KeyError, ValueError, AssertionError):
            self._responder(h, 422, "{}")
            return
        if not 10 <= tamanho <= maximo or pagina < 1:
            self._responder(h, 400, "{}")
            return
        registros = self.dados.get(
            (endpoint, dia, int(modalidade) if modalidade else None), []
        )
        paginas = -(-len(registros) // tamanho)
        if not registros or pagina > paginas:
            self._responder(h, 204)
            return
        corpo = {
            "data": registros[(pagina - 1) * tamanho : pagina * tamanho],
            "totalRegistros": len(registros),
            "totalPaginas": paginas,
            "numeroPagina": pagina,
            "paginasRestantes": paginas - pagina,
            "empty": False,
        }
        self._responder(h, 200, json.dumps(corpo, ensure_ascii=False))
