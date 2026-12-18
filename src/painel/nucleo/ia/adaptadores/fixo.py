"""Adaptador `fixo`: respostas gravadas, para testes, desenvolvimento e avaliação (plano 002 §6.4).

Duas fontes de resposta:
- sequência injetada (`respostas`): cada chamada consome o próximo item (texto, `RespostaBruta`
  ou exceção a levantar);
- diretório (`diretorio`): `<diretorio>/<tarefa>/<sha256 da entrada canônica>.json`, cujo conteúdo é
  a saída bruta do LLM. A chave é o mesmo `ia_chamada.entrada_sha256`, então qualquer chamada
  registrada pode ser reproduzida (ADR-18).

Entrada sem resposta gravada é erro (falhar alto). Recusado em produção.

Streaming (007): `gerar_estruturado_stream` entrega a mesma saída fatiada em pedaços (palavras), com `atraso_ms`
entre eles; o atraso é interrompido por `FluxoBruto.fechar()` (cancelamento).
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import ClassVar

from painel.nucleo.config import ConfiguracaoInvalida
from painel.nucleo.ia.adaptador import chave_entrada
from painel.nucleo.ia.tipos import FluxoBruto, PedidoEstruturado, PedidoTexto, RespostaBruta, Saude

Resposta = str | RespostaBruta | BaseException
_TAREFA = re.compile(r"^[a-z0-9_.]+$")


class RespostaNaoGravada(RuntimeError):
    """O adaptador fixo não tem resposta para esta entrada."""


class AdaptadorFixo:
    nome: ClassVar[str] = "fixo"
    modelo = "fixo"
    modelo_sha256 = None

    def __init__(
        self,
        *,
        ambiente: str,
        respostas: Iterable[Resposta] | None = None,
        diretorio: Path | None = None,
        atraso_ms: int = 0,
    ) -> None:
        if ambiente == "producao":
            raise ConfiguracaoInvalida("o adaptador fixo (respostas gravadas) é proibido em produção")
        if respostas is None and diretorio is None:
            raise ConfiguracaoInvalida("adaptador fixo sem respostas: informe a sequência ou PAINEL_LLM_FIXO_DIR")
        self._respostas = list(respostas) if respostas is not None else None
        self.diretorio = Path(diretorio) if diretorio is not None else None
        self._trava = threading.Lock()
        self.atraso_ms = max(0, int(atraso_ms))

    def _proxima(self, tarefa: str, chave: str) -> Resposta:
        if self._respostas is not None:
            with self._trava:
                if not self._respostas:
                    raise RespostaNaoGravada(f"sequência de respostas esgotada (tarefa {tarefa})")
                return self._respostas.pop(0)
        assert self.diretorio is not None
        if not _TAREFA.match(tarefa):
            raise ValueError(f"nome de tarefa inválido: {tarefa!r}")
        caminho = self.diretorio / tarefa / f"{chave}.json"
        if not caminho.is_file():
            raise RespostaNaoGravada(f"sem resposta gravada para a entrada {chave} (esperada em {caminho})")
        return caminho.read_text(encoding="utf-8")

    def gerar_estruturado(self, p: PedidoEstruturado) -> RespostaBruta:
        r = self._proxima(p.tarefa, chave_entrada(p.mensagens, p.json_schema))
        if isinstance(r, BaseException):
            raise r
        if isinstance(r, RespostaBruta):
            return r
        return RespostaBruta(r, self.modelo, None, None, None, 0)

    def gerar_estruturado_stream(self, p: PedidoEstruturado) -> FluxoBruto:
        def gerar(fluxo: FluxoBruto) -> Iterator[str]:
            r = self.gerar_estruturado(p)
            for pedaco in re.findall(r"\S+\s*|\s+", r.texto):
                if self.atraso_ms and fluxo.esperar_fechamento(self.atraso_ms / 1000):
                    return  # fechado durante o atraso: o `FluxoBruto` levanta `IACancelada`
                yield pedaco
            fluxo.resposta = r

        return FluxoBruto(gerar)

    def gerar_texto_stream(self, p: PedidoTexto) -> Iterator[str]:
        r = self._proxima(p.tarefa, chave_entrada(p.mensagens, None))
        if isinstance(r, BaseException):
            raise r
        texto = r.texto if isinstance(r, RespostaBruta) else r
        yield from re.findall(r"\S+\s*|\s+", texto)

    def saude(self) -> Saude:
        return Saude(True)
