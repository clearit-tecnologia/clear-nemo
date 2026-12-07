import { Link } from "react-router-dom";
import { api } from "../api/api";
import type { Frase, Urgencia } from "../api/modelos";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { FraseResumo } from "../componentes/FraseResumo";
import { SeloPresumido } from "../componentes/Selos";
import { dataHora, plural } from "../util/formato";
import { usarSessao } from "../util/sessao";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import "../estilos/inicio.css";

const LIMITE_DESTAQUE = 3;

/** Mais de 3 frases urgentes: as 3 primeiras em destaque; o resto (na ordem da API) em "Também importante hoje". */
export function agrupar(frases: Frase[]): { destaque: Frase[]; demais: Frase[] } {
  const urgentes = frases.filter((f) => f.urgencia === "alta");
  if (urgentes.length <= LIMITE_DESTAQUE) return { destaque: frases, demais: [] };
  const destaque = urgentes.slice(0, LIMITE_DESTAQUE);
  return { destaque, demais: frases.filter((f) => !destaque.includes(f)) };
}

const ROTULO_CONTA: Record<Urgencia, [string, string]> = {
  alta: ["urgente", "urgentes"],
  media: ["de atenção", "de atenção"],
  baixa: ["para saber", "para saber"],
};

function Numeros({ frases, total }: { frases: Frase[]; total: number }) {
  const contas = (["alta", "media", "baixa"] as const)
    .map((u) => [u, frases.filter((f) => f.urgencia === u).length] as const)
    .filter(([, n]) => n > 0);
  return (
    <ul className="abertura__numeros" aria-label="Resumo em números">
      <li className="chip">
        <strong>{total.toLocaleString("pt-BR")}</strong> {total === 1 ? "assunto" : "assuntos"}
      </li>
      {contas.map(([u, n]) => (
        <li key={u} className={`chip chip--${u}`}>
          <span className="chip__ponto" aria-hidden="true" />
          <strong>{n.toLocaleString("pt-BR")}</strong> {ROTULO_CONTA[u][n === 1 ? 0 : 1]}
        </li>
      ))}
    </ul>
  );
}

/** Curva decorativa da abertura (SVG no próprio componente; cor via CSS, sem atributo style). */
function Curva() {
  return (
    <svg className="abertura__curva" viewBox="0 0 400 200" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      <path d="M400 0v200H170c60-20 95-70 120-120C315 30 350 6 400 0Z" fill="currentColor" />
    </svg>
  );
}

/** Início = Resumo do dia: "você precisa ver isso por causa disso", em linguagem natural e em ordem. */
export function Inicio() {
  const sessao = usarSessao();
  const { recurso, recarregar } = usarRecurso((s) => api.resumoDoDia(s), "resumo");
  usarTituloDocumento("Início");

  const r = recurso.estado === "ok" ? recurso.dados : null;
  const titulo = r ? `${r.saudacao}, ${sessao.primeiro_nome}.` : "Resumo do dia";
  const grupos = r ? agrupar(r.frases) : null;
  let indice = 0;

  return (
    <div className="pagina pagina--leitura inicio">
      <div className="abertura">
        <Curva />
        <div className="abertura__texto">
          <h1 className="titulo-pagina titulo-saudacao" tabIndex={-1}>
            {titulo}
          </h1>
          {r ? (
            <p className="pagina__sub">
              {r.desde_ultima_visita ? (
                <>
                  Desde a sua última visita (<time dateTime={r.desde}>{dataHora(r.desde)}</time>):
                </>
              ) : (
                "Nas últimas 24 horas:"
              )}
            </p>
          ) : null}
          {r && r.frases.length > 0 ? <Numeros frases={r.frases} total={r.total_frases} /> : null}
        </div>
      </div>

      {recurso.estado === "carregando" ? <Carregando texto="Carregando o resumo do dia…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {r && r.frases.length === 0 ? (
        <EstadoVazio>
          <p>{r.vazio_texto ?? "Nada novo que precise da sua atenção."}</p>
          <p>
            <Link to="/feed">Abrir o feed</Link>
          </p>
        </EstadoVazio>
      ) : null}

      {grupos && grupos.destaque.length > 0 ? (
        <ol className="lista-frases" aria-label="O que você precisa ver">
          {grupos.destaque.map((f) => {
            const i = indice++;
            return (
              <li key={`${f.tipo}-${f.item_id ?? f.acao.href}-${i}`}>
                <FraseResumo frase={f} indice={i} />
              </li>
            );
          })}
        </ol>
      ) : null}

      {grupos && grupos.demais.length > 0 ? (
        <section className="tambem" aria-labelledby="tambem-titulo">
          <h2 id="tambem-titulo" className="tambem__titulo">
            Também importante hoje
          </h2>
          <ol className="lista-frases lista-frases--compacta">
            {grupos.demais.map((f) => {
              const i = indice++;
              return (
                <li key={`${f.tipo}-${f.item_id ?? f.acao.href}-${i}`}>
                  <FraseResumo frase={f} indice={i} compacta />
                </li>
              );
            })}
          </ol>
        </section>
      ) : null}

      {r && r.ha_mais ? (
        <p className="ver-tudo">
          Mostrando {r.frases.length} de {plural(r.total_frases, "assunto", "assuntos")}.{" "}
          <Link to="/feed">Ver tudo no feed</Link>
        </p>
      ) : null}

      {r && r.presumidos.length > 0 ? (
        <aside className="presumidos" aria-label="Valores presumidos">
          <ul>
            {r.presumidos.map((p) => (
              <li key={p.id}>
                <SeloPresumido id={p.id} /> {p.descricao}
              </li>
            ))}
          </ul>
        </aside>
      ) : null}
    </div>
  );
}
