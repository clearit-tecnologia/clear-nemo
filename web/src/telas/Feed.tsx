import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/api";
import type { Aba, Feed as DadosFeed } from "../api/modelos";
import { CartaoDecisao } from "../componentes/CartaoDecisao";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { Paginacao } from "../componentes/Paginacao";
import { plural } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const ABAS: ReadonlyArray<{ aba: Aba; rotulo: string; descricao: string }> = [
  { aba: "governo", rotulo: "Governo", descricao: "fontes oficiais" },
  { aba: "mercado", rotulo: "Mercado", descricao: "fontes complementares" },
];

function hrefFeed(aba: Aba, tema: string | null, pagina = 1): string {
  const q = new URLSearchParams();
  if (aba !== "governo") q.set("aba", aba);
  if (tema) q.set("tema", tema);
  if (pagina > 1) q.set("pagina", String(pagina));
  const s = q.toString();
  return s ? `/feed?${s}` : "/feed";
}

function Contagens({ c }: { c: DadosFeed["contagens"] }) {
  const niveis = [
    ["alta", c.alta, "alta"],
    ["media", c.media, "média"],
    ["baixa", c.baixa, "baixa"],
  ] as const;
  return (
    <ul className="contagens" aria-label="Itens por relevância">
      {niveis.map(([n, q, rotulo]) => (
        <li key={n} className={`chip chip--${n}`}>
          <span className="chip__ponto" aria-hidden="true" />
          <strong>{q.toLocaleString("pt-BR")}</strong> {rotulo}
        </li>
      ))}
      {c.sinalizacoes ? (
        <li className="chip">{plural(c.sinalizacoes, "sinalização de prazo", "sinalizações de prazo")}</li>
      ) : null}
      {c.pendentes ? <li className="chip">{plural(c.pendentes, "em avaliação", "em avaliação")}</li> : null}
    </ul>
  );
}

export function Feed() {
  usarTituloDocumento("Feed");
  const [params, setParams] = useSearchParams();
  const aba: Aba = params.get("aba") === "mercado" ? "mercado" : "governo";
  const tema = params.get("tema") || null;
  const pagina = Math.max(1, Number.parseInt(params.get("pagina") ?? "1", 10) || 1);

  const { recurso, recarregar } = usarRecurso((s) => api.feed({ aba, tema, pagina }, s), `${aba}|${tema ?? ""}|${pagina}`);
  const [temaEscolhido, setTemaEscolhido] = useState(tema ?? "");
  useEffect(() => setTemaEscolhido(tema ?? ""), [tema]);

  const f = recurso.estado === "ok" ? recurso.dados : null;

  function aplicarFiltro(e: FormEvent) {
    e.preventDefault();
    const q = new URLSearchParams();
    if (aba !== "governo") q.set("aba", aba);
    if (temaEscolhido) q.set("tema", temaEscolhido);
    setParams(q);
  }

  return (
    <div className="pagina pagina--leitura">
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          Feed
        </h1>
        <p className="pagina__sub">Cada item diz por que você precisa vê-lo, o que fazer e de onde veio.</p>
      </div>

      <nav className="abas segmentado" aria-label="Origem das fontes">
        <ul>
          {ABAS.map((a) => (
            <li key={a.aba}>
              <Link
                to={hrefFeed(a.aba, tema)}
                className="abas__link"
                aria-current={a.aba === aba ? "page" : undefined}
              >
                {a.rotulo} <span className="abas__desc">({a.descricao})</span>
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      <form className="filtro" onSubmit={aplicarFiltro} role="search" aria-label="Filtrar o feed">
        <label htmlFor="filtro-tema">Tema</label>
        <select id="filtro-tema" value={temaEscolhido} onChange={(e) => setTemaEscolhido(e.target.value)}>
          <option value="">Todos os temas</option>
          {(f?.temas ?? []).map((t) => (
            <option key={t.codigo} value={t.codigo}>
              {t.nome}
            </option>
          ))}
        </select>
        <button type="submit" className="botao botao--secundario">
          Aplicar
        </button>
        {tema ? (
          <Link to={hrefFeed(aba, null)} className="link-discreto">
            Limpar filtro
          </Link>
        ) : null}
      </form>

      <p className="nota feed__descartados">
        O que as regras descartaram fica em <Link to="/descartados">Descartados</Link>.
      </p>

      {aba === "mercado" ? (
        <p className="aviso-discreto">Fontes complementares: confirme sempre no ato oficial antes de agir.</p>
      ) : null}

      {recurso.estado === "carregando" ? <Carregando texto="Carregando o feed…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {f ? (
        <>
          <Contagens c={f.contagens} />
          {f.principais.length === 0 && f.baixa.length === 0 ? (
            <EstadoVazio>
              <p>{tema ? "Nenhum item deste tema." : "Nenhum item nesta aba por enquanto."}</p>
            </EstadoVazio>
          ) : null}
          {f.principais.length ? (
            <ol className="lista-cartoes" aria-label="Itens de relevância alta e média">
              {f.principais.map((i) => (
                <li key={i.item_id}>
                  <CartaoDecisao item={i} />
                </li>
              ))}
            </ol>
          ) : null}
          <Paginacao paginacao={f.paginacao} hrefDaPagina={(p) => hrefFeed(aba, tema, p)} rotulo="Páginas do feed" />
          {f.baixa.length ? (
            <details className="divulgacao divulgacao--cartao divulgacao--leve">
              <summary>
                Relevância baixa <span className="divulgacao__conta">({f.baixa.length})</span>
              </summary>
              <ol className="lista-cartoes lista-cartoes--compacta">
                {f.baixa.map((i) => (
                  <li key={i.item_id}>
                    <CartaoDecisao item={i} variante="compacta" />
                  </li>
                ))}
              </ol>
            </details>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
