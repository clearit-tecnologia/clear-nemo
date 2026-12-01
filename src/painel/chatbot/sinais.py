"""Sinais de mercado (D007-02): manchetes de fontes complementares, num bloco à parte, nunca como citação.

Casamento pelo título e por `metadados->>'resumo'` da ocorrência, com o mesmo critério de cobertura de lexemas da
busca. No máximo `sinais.maximo` (3), dos mais recentes. Princípio 1: só `papel = 'complementar'`; nada daqui entra no
prompt nem fundamenta a resposta.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg

from painel.chatbot import CONFIG_TEXTO, ConfigChatbot


@dataclass(frozen=True)
class Sinal:
    titulo: str
    fonte_nome: str | None
    publicado_em: datetime | None
    url: str | None

    def como_dict(self) -> dict:
        return {
            "titulo": self.titulo,
            "fonte_nome": self.fonte_nome,
            "publicado_em": self.publicado_em.isoformat() if self.publicado_em else None,
            "url": self.url,
        }


_SQL = f"""
SELECT x.titulo, x.fonte_nome, x.publicado_em, x.url FROM (
  SELECT i.id, i.titulo, i.publicado_em, o.url, fv.nome AS fonte_nome,
         to_tsvector('{CONFIG_TEXTO}',
                     chatbot.sem_acento(i.titulo || ' ' || coalesce(o.metadados->>'resumo', ''))) AS tsv
    FROM coleta.item i
    JOIN LATERAL (SELECT oc.url, oc.metadados, oc.fonte_versao_id FROM coleta.ocorrencia oc
                   WHERE oc.item_id = i.id ORDER BY oc.capturado_em DESC, oc.id DESC LIMIT 1) o ON true
    JOIN coleta.fonte_versao fv ON fv.id = o.fonte_versao_id
   WHERE i.papel = 'complementar'
) x
WHERE cardinality(ARRAY(SELECT unnest(%(lex)s::text[]) INTERSECT SELECT unnest(tsvector_to_array(x.tsv))))::real
      / cardinality(%(lex)s::text[]) >= %(minimo)s
ORDER BY x.publicado_em DESC NULLS LAST, x.id
LIMIT %(maximo)s
"""


def buscar(con: psycopg.Connection, lex: list[str], cfg: ConfigChatbot) -> list[Sinal]:
    if not lex or cfg.sinais.maximo == 0:
        return []
    linhas = con.execute(
        _SQL, {"lex": lex, "minimo": cfg.busca.cobertura_minima, "maximo": cfg.sinais.maximo}
    ).fetchall()
    return [Sinal(**linha) for linha in linhas]
