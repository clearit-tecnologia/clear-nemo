import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type FiltrosFeed } from "../api/api";
import type { Aba, Efeito, Feed as DadosFeed, NivelFiltro } from "../api/modelos";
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

const NIVEIS: ReadonlyArray<{ valor: NivelFiltro; rotulo: string }> = [
  { valor: "alta", rotulo: "Alta" },
  { valor: "media", rotulo: "Média" },
  { valor: "baixa", rotulo: "Baixa" },
];

export const EFEITOS: ReadonlyArray<{ valor: Efeito; rotulo: string }> = [
  { valor: "positivo", rotulo: "Positivo" },
  { valor: "negativo", rotulo: "Negativo" },
  { valor: "misto", rotulo: "Misto" },
  { valor: "neutro", rotulo: "Neutro" },
  { valor: "a_avaliar", rotulo: "A avaliar" },
];

function hrefFeed(f: FiltrosFeed, pagina = 1): string {
  const q = new URLSearchParams();
  if (f.aba !== "governo") q.set("aba", f.aba);
  if (f.tema) q.set("tema", f.tema);
  if (f.fonte) q.set("fonte", f.fonte);
  if (f.relevancia) q.set("relevancia", f.relevancia);
  if (f.efeito && f.aba === "governo") q.set("efeito", f.efeito);
  if (pagina > 1) q.set("pagina", String(pagina));
  const s = q.toString();
  return s ? `/feed?${s}` : "/feed";
}

function filtrosDaUrl(params: URLSearchParams): FiltrosFeed {
  const aba: Aba = params.get("aba") === "mercado" ? "mercado" : "governo";
  const relevancia = NIVEIS.find((n) => n.valor === params.get("relevancia"))?.valor ?? null;
  const efeito = aba === "governo" ? (EFEITOS.find((e) => e.valor === params.get("efeito"))?.valor ?? null) : null;
  return { aba, tema: params.get("tema") || null, fonte: params.get("fonte") || null, relevancia, efeito };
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
  const filtros = filtrosDaUrl(params);
  const { aba, tema } = filtros;
  const pagina = Math.max(1, Number.parseInt(params.get("pagina") ?? "1", 10) || 1);
  const chave = hrefFeed(filtros, pagina);

  const { recurso, recarregar } = usarRecurso((s) => api.feed({ ...filtros, pagina }, s), chave);
  const [escolha, setEscolha] = useState(filtros);
  useEffect(() => setEscolha(filtrosDaUrl(params)), [chave]); // a URL é a fonte da verdade dos filtros

  const f = recurso.estado === "ok" ? recurso.dados : null;
  const filtrando = Boolean(tema || filtros.fonte || filtros.relevancia || filtros.efeito);

  function aplicarFiltro(e: FormEvent) {
    e.preventDefault();
    setParams(new URLSearchParams(hrefFeed({ ...escolha, aba }).split("?")[1] ?? ""));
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
                to={hrefFeed({ aba: a.aba, tema, relevancia: filtros.relevancia })}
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
        <select id="filtro-tema" value={escolha.tema ?? ""} onChange={(e) => setEscolha({ ...escolha, tema: e.target.value || null })}>
          <option value="">Todos os temas</option>
          {(f?.temas ?? []).map((t) => (
            <option key={t.codigo} value={t.codigo}>
              {t.nome}
            </option>
          ))}
        </select>
        <label htmlFor="filtro-fonte">Fonte</label>
        <select id="filtro-fonte" value={escolha.fonte ?? ""} onChange={(e) => setEscolha({ ...escolha, fonte: e.target.value || null })}>
          <option value="">Todas as fontes</option>
          {(f?.fontes ?? []).map((t) => (
            <option key={t.codigo} value={t.codigo}>
              {t.nome}
            </option>
          ))}
        </select>
        <label htmlFor="filtro-relevancia">Relevância</label>
        <select
          id="filtro-relevancia"
          value={escolha.relevancia ?? ""}
          onChange={(e) => setEscolha({ ...escolha, relevancia: NIVEIS.find((n) => n.valor === e.target.value)?.valor ?? null })}
        >
          <option value="">Todas</option>
          {NIVEIS.map((n) => (
            <option key={n.valor} value={n.valor}>
              {n.rotulo}
            </option>
          ))}
        </select>
        {aba === "governo" ? (
          <>
            <label htmlFor="filtro-efeito">Efeito (diagnóstico aprovado)</label>
            <select
              id="filtro-efeito"
              value={escolha.efeito ?? ""}
              onChange={(e) => setEscolha({ ...escolha, efeito: EFEITOS.find((x) => x.valor === e.target.value)?.valor ?? null })}
            >
              <option value="">Todos</option>
              {EFEITOS.map((x) => (
                <option key={x.valor} value={x.valor}>
                  {x.rotulo}
                </option>
              ))}
            </select>
          </>
        ) : null}
        <button type="submit" className="botao botao--secundario">
          Aplicar
        </button>
        {filtrando ? (
          <Link to={hrefFeed({ aba })} className="link-discreto">
            Limpar filtros
          </Link>
        ) : null}
      </form>

      <p className="nota feed__descartados">
        O que as regras descartaram fica em <Link to="/descartados">Descartados</Link>.
      </p>

      {aba === "mercado" ? (
        <p className="aviso-discreto">
          Fonte complementar — não fundamenta diagnóstico. Confirme sempre no ato oficial antes de agir.
        </p>
      ) : null}

      {recurso.estado === "carregando" ? <Carregando texto="Carregando o feed…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {f ? (
        <>
          <Contagens c={f.contagens} />
          {f.principais.length === 0 && f.baixa.length === 0 ? (
            <EstadoVazio>
              <p>{filtrando ? "Nenhum item com estes filtros." : "Nenhum item nesta aba por enquanto."}</p>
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
          <Paginacao paginacao={f.paginacao} hrefDaPagina={(p) => hrefFeed(filtros, p)} rotulo="Páginas do feed" />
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
