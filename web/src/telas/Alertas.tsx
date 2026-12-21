import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA } from "../util/rotulos";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { Alerta } from "../api/modelos";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { Filtros } from "../componentes/Filtros";
import { LinkPainel } from "../componentes/LinkPainel";
import { Pilula, SeloPresumido } from "../componentes/Selos";
import { dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const ESTADOS = [
  { valor: "nao_lidos", rotulo: "Não lidos" },
  { valor: "lidos", rotulo: "Lidos" },
];

/** Lido/não lido e prioridade (sempre com texto). */
export function TopoAlerta({ a }: { a: Alerta }) {
  return (
    <p className="cartao__topo">
      {a.lido ? (
        <span className="etiqueta">Lido</span>
      ) : (
        <Pilula nivel="media" prefixo="Situação" rotulo="Não lido" />
      )}
      {a.prioridade === "urgente" ? <Pilula nivel="alta" prefixo="Prioridade" rotulo="Urgente" /> : null}
      <span className="etiqueta">{a.tipo_rotulo}</span>
      <span className="prazo">{dataHora(a.criado_em)}</span>
      {a.previa ? <span className="etiqueta">Prévia</span> : null}
    </p>
  );
}

function CartaoAlerta({ a, selecionado, alternar }: { a: Alerta; selecionado: boolean; alternar: () => void }) {
  const id = `alerta-${a.id}`;
  return (
    <article className={`cartao ${a.lido ? "cartao--compacta" : "cartao--lista cartao--nao-lido"}`} aria-labelledby={id}>
      <TopoAlerta a={a} />
      <h3 className="cartao__titulo" id={id}>
        <Link to={`/alertas/${encodeURIComponent(a.id)}`}>{a.titulo}</Link>
      </h3>
      {a.resumo ? <p>{a.resumo}</p> : null}
      {a.continuacao_de ? (
        <p className="nota">
          Continuação de: <span className="trecho-fonte">{a.continuacao_de.titulo}</span>
        </p>
      ) : null}
      <p className="cartao__rodape">
        {a.link ? (
          <LinkPainel href={a.link} className="link-discreto" aria-describedby={id}>
            {a.link_rotulo ?? "Abrir"}
          </LinkPainel>
        ) : null}
        {!a.lido ? (
          <label className="opcao opcao--caixa">
            <input type="checkbox" checked={selecionado} onChange={alternar} aria-describedby={id} />
            Selecionar
          </label>
        ) : null}
      </p>
    </article>
  );
}

export function Alertas() {
  usarTituloDocumento("Alertas");
  const [params, setParams] = useSearchParams();
  const estado = params.get("estado") ?? "";
  const tipo = params.get("tipo") ?? "";
  const pagina = Math.max(1, Number.parseInt(params.get("pagina") ?? "1", 10) || 1);
  const { recurso, recarregar } = usarRecurso(
    (s) => api.alertas({ estado: estado || null, tipo: tipo || null, pagina }, s),
    `alertas|${estado}|${tipo}|${pagina}`,
  );
  const [selecionados, setSelecionados] = useState<string[]>([]);
  const [mensagem, setMensagem] = useState("");
  const [erro, setErro] = useState("");
  const l = recurso.estado === "ok" ? recurso.dados : null;

  function hrefPagina(p: number) {
    const q = new URLSearchParams();
    if (estado) q.set("estado", estado);
    if (tipo) q.set("tipo", tipo);
    if (p > 1) q.set("pagina", String(p));
    const t = q.toString();
    return t ? `/alertas?${t}` : "/alertas";
  }

  async function marcar(todos: boolean) {
    setMensagem("");
    setErro("");
    try {
      const r = await api.marcarLidos(todos ? { ids: null, filtros: tipo ? { tipo } : null } : { ids: selecionados, filtros: null });
      setMensagem(`${r.mensagem} Restam ${r.nao_lidos.toLocaleString("pt-BR")} não lidos.`);
      setSelecionados([]);
      recarregar();
    } catch (x) {
      setErro(x instanceof ErroApi ? x.message : "Não foi possível marcar agora.");
    }
  }

  return (
    <div className="pagina pagina--leitura">
      <CabecalhoPagina titulo={NOMES_TELA.alertas} sub="O que o Nemo avisou: relevância alta, prazos, diagnósticos e falhas de coleta.">
        {l?.falhas_envio?.map((aviso) => <p role="alert" key={aviso}>{aviso}</p>)}
        {l ? (
          <ul className="contagens" aria-label="Contagem de alertas">
            <li className={`chip${l.contagem.nao_lidos ? " chip--media" : ""}`}>
              {l.contagem.nao_lidos ? <span className="chip__ponto" aria-hidden="true" /> : null}
              <strong>{l.contagem.nao_lidos.toLocaleString("pt-BR")}</strong> não {l.contagem.nao_lidos === 1 ? "lido" : "lidos"}
            </li>
            <li className="chip">
              <strong>{l.contagem.total.toLocaleString("pt-BR")}</strong> no total
            </li>
          </ul>
        ) : null}
      </CabecalhoPagina>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {erro ? (
        <p className="mensagem mensagem--erro" role="alert">
          {erro}
        </p>
      ) : null}

      <Filtros
        rotulo="Filtrar os alertas"
        campos={[
          { nome: "estado", rotulo: "Situação", opcoes: ESTADOS, vazio: "Todos" },
          { nome: "tipo", rotulo: "Tipo", opcoes: l?.tipos ?? [], vazio: "Todos os tipos" },
        ]}
        valores={{ estado, tipo }}
        aoAplicar={(v) => setParams(Object.fromEntries(Object.entries(v).filter(([, x]) => x)))}
        hrefLimpar="/alertas"
      />

      {recurso.estado === "carregando" ? <Carregando texto="Carregando os alertas…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {l ? (
        <>
          {l.contagem.nao_lidos ? (
            <div className="barra-acoes" role="group" aria-label="Marcar como lidos">
              <button type="button" className="botao botao--secundario" disabled={!selecionados.length} onClick={() => marcar(false)}>
                Marcar selecionados como lidos{selecionados.length ? ` (${selecionados.length})` : ""}
              </button>
              <button type="button" className="botao botao--secundario" onClick={() => marcar(true)}>
                {tipo ? "Marcar todos deste tipo como lidos" : "Marcar todos como lidos"}
              </button>
            </div>
          ) : null}

          {l.resumos.length ? (
            <details className="divulgacao divulgacao--cartao divulgacao--leve">
              <summary>
                Resumos periódicos <span className="divulgacao__conta">({l.resumos.length})</span>
              </summary>
              <ul className="lista-simples">
                {l.resumos.map((r) => (
                  <li key={r.id}>
                    <Link to={`/alertas/${encodeURIComponent(r.id)}`}>{r.titulo}</Link>{" "}
                    <span className="nota">
                      · {r.tipo_rotulo} · {dataHora(r.criado_em)}
                      {r.previa ? " · prévia" : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          ) : null}

          <section className="secao" aria-labelledby="lista-alertas-titulo">
            <h2 id="lista-alertas-titulo" className="sr-only">
              Lista de alertas
            </h2>
            {l.alertas.length ? (
              <ol className="lista-cartoes">
                {l.alertas.map((a) => (
                  <li key={a.id}>
                    <CartaoAlerta
                      a={a}
                      selecionado={selecionados.includes(a.id)}
                      alternar={() => setSelecionados((s) => (s.includes(a.id) ? s.filter((x) => x !== a.id) : [...s, a.id]))}
                    />
                  </li>
                ))}
              </ol>
            ) : (
              <EstadoVazio>
                <p>Nenhum alerta com esses filtros.</p>
              </EstadoVazio>
            )}
          </section>

          {pagina > 1 || l.tem_proxima ? (
            <nav className="paginacao" aria-label="Páginas dos alertas">
              {pagina > 1 ? (
                <Link to={hrefPagina(pagina - 1)} className="paginacao__link" rel="prev">
                  Página anterior
                </Link>
              ) : (
                <span className="paginacao__vazio" aria-hidden="true" />
              )}
              <span className="paginacao__atual" aria-current="page">
                Página {pagina}
              </span>
              {l.tem_proxima ? (
                <Link to={hrefPagina(pagina + 1)} className="paginacao__link" rel="next">
                  Próxima página
                </Link>
              ) : (
                <span className="paginacao__vazio" aria-hidden="true" />
              )}
            </nav>
          ) : null}

          {l.presumidos.length ? (
            <aside className="presumidos" aria-label="Valores presumidos">
              <ul>
                {l.presumidos.map((x) => (
                  <li key={x.id}>
                    <SeloPresumido id={x.id} /> {x.descricao}
                  </li>
                ))}
              </ul>
            </aside>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
