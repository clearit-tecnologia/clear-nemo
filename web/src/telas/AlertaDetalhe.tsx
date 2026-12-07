import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { CorpoBlocos } from "../api/modelos";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { dataCurta, dataHora } from "../util/formato";
import { hrefSeguro } from "../util/rotas";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { TopoAlerta } from "./Alertas";

/** Link de conteúdo: só `/...` (vira rota do painel) ou `https://`; qualquer outra coisa vira texto. */
function LinkDeConteudo({ href, children, className }: { href: string | null | undefined; children: string; className?: string }) {
  const seguro = hrefSeguro(href);
  if (!seguro) return <span className={className}>{children}</span>;
  return (
    <LinkPainel href={seguro} className={className}>
      {children}
    </LinkPainel>
  );
}

/**
 * O corpo do alerta vem em blocos de texto puro (`corpo_blocos`). O `corpo_html` da API nunca é usado:
 * nada aqui injeta HTML; todo texto passa pelo React (escapado).
 */
export function CorpoAlerta({ c }: { c: CorpoBlocos }) {
  return (
    <div className="corpo-alerta">
      <h2>{c.titulo}</h2>
      {c.paragrafos.map((p, i) => (
        <p key={i}>{p}</p>
      ))}
      {c.campos.length ? (
        <dl className="pares">
          {c.campos.map((f, i) => (
            <div key={i}>
              <dt>{f.rotulo}</dt>
              <dd>{f.valor}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {c.link ? (
        <p>
          <LinkDeConteudo href={c.link.href} className="botao botao--secundario">
            {c.link.rotulo}
          </LinkDeConteudo>
        </p>
      ) : null}
      {c.secoes.map((s, i) => (
        <section key={i} className="corpo-alerta__secao" aria-label={s.titulo}>
          <h3>{s.titulo}</h3>
          {s.paragrafos.map((p, j) => (
            <p key={j}>{p}</p>
          ))}
          {s.itens.length ? (
            <ul className="lista-simples">
              {s.itens.map((it, j) => (
                <li key={j}>
                  <LinkDeConteudo href={it.href}>{it.texto}</LinkDeConteudo>
                  {it.detalhe ? <span className="nota"> · {it.detalhe}</span> : null}
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ))}
      {c.rodape ? <p className="nota">{c.rodape}</p> : null}
    </div>
  );
}

export function AlertaDetalhe() {
  const { id = "" } = useParams();
  const { recurso, recarregar } = usarRecurso((s) => api.alerta(id, s), `alerta|${id}`);
  const [mensagem, setMensagem] = useState("");
  const [erro, setErro] = useState("");
  const d = recurso.estado === "ok" ? recurso.dados : null;
  usarTituloDocumento(d ? d.alerta.titulo : "Alerta");

  async function naoLido() {
    setErro("");
    try {
      const r = await api.marcarNaoLido(id);
      setMensagem(r.mensagem);
    } catch (x) {
      setErro(x instanceof ErroApi ? x.message : "Não foi possível marcar agora.");
    }
  }

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/alertas">Voltar aos alertas</Link>
      </p>
      <div className="abertura">
        {d ? <TopoAlerta a={d.alerta} /> : null}
        <h1 className="titulo-pagina abertura__titulo" tabIndex={-1}>
          {d ? d.alerta.titulo : "Alerta"}
        </h1>
        {d && d.alerta.entregas.length ? (
          <p className="nota">Entregue por: {d.alerta.entregas.map((e) => `${e.canal_rotulo} (${e.resultado_rotulo})`).join(", ")}.</p>
        ) : null}
      </div>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {erro ? (
        <p className="mensagem mensagem--erro" role="alert">
          {erro}
        </p>
      ) : null}
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o alerta…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {d ? (
        <>
          <article className="cartao cartao--detalhe" aria-label="Conteúdo do alerta">
            {d.corpo_blocos ? (
              <CorpoAlerta c={d.corpo_blocos} />
            ) : (
              <p>{d.alerta.resumo ?? "O conteúdo deste alerta não está disponível em texto."}</p>
            )}
            <div className="o-que-fazer__acoes">
              {d.alerta.link ? (
                <LinkPainel href={d.alerta.link} className="botao botao--primario">
                  {d.alerta.link_rotulo ?? "Abrir"}
                </LinkPainel>
              ) : null}
              <button type="button" className="botao botao--secundario" onClick={naoLido}>
                Marcar como não lido
              </button>
            </div>
          </article>

          {d.itens.length ? (
            <section className="secao secao--cartao" aria-labelledby="itens-alerta-titulo">
              <h2 id="itens-alerta-titulo">Itens do alerta</h2>
              <ul className="lista-simples">
                {d.itens.map((it, i) => (
                  <li key={i}>
                    <LinkPainel href={it.link}>
                      <span className="trecho-fonte">{it.titulo}</span>
                    </LinkPainel>
                    {it.data_referencia ? <span className="nota"> · {dataCurta(it.data_referencia)}</span> : null}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {d.continuacoes.length ? (
            <section className="secao secao--cartao" aria-labelledby="continuacoes-titulo">
              <h2 id="continuacoes-titulo">Continuações</h2>
              <ul className="lista-simples">
                {d.continuacoes.map((c) => (
                  <li key={c.id}>
                    <Link to={`/alertas/${encodeURIComponent(c.id)}`}>{c.titulo}</Link>
                    <span className="nota"> · {dataHora(c.criado_em)}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
