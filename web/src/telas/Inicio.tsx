import { DecoracaoMar } from "../componentes/Mar";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/api";
import type { ContagensResumo, Frase } from "../api/modelos";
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

type Conta = { chave: keyof ContagensResumo; um: string; varios: string; para: string; nivel?: "alta" | "media" };

/** Números da abertura: vêm de `contagens` (consulta), no mesmo retrato do resumo. */
const CONTAS: ReadonlyArray<Conta> = [
  { chave: "acoes_atrasadas", um: "ação atrasada", varios: "ações atrasadas", para: "/acoes?estado=abertas", nivel: "alta" },
  { chave: "revisoes_pendentes", um: "revisão pendente", varios: "revisões pendentes", para: "/revisao?estado=aguardando_revisao", nivel: "media" },
  { chave: "acoes_vencendo_7d", um: "ação vence em 7 dias", varios: "ações vencem em 7 dias", para: "/acoes?estado=abertas", nivel: "media" },
  { chave: "normas_alta_novas", um: "norma nova de relevância alta", varios: "normas novas de relevância alta", para: "/feed" },
  { chave: "alertas_nao_lidos", um: "alerta não lido", varios: "alertas não lidos", para: "/alertas?estado=nao_lidos" },
];

function Numeros({ contagens, total }: { contagens: ContagensResumo; total: number }) {
  return (
    <ul className="abertura__numeros" aria-label="Resumo em números">
      <li className="chip">
        <strong>{total.toLocaleString("pt-BR")}</strong> {total === 1 ? "assunto" : "assuntos"}
      </li>
      {CONTAS.filter((c) => contagens[c.chave] > 0).map((c) => {
        const n = contagens[c.chave];
        return (
          <li key={c.chave}>
            <Link to={c.para} className={`chip chip--link${c.nivel ? ` chip--${c.nivel}` : ""}`}>
              {c.nivel ? <span className="chip__ponto" aria-hidden="true" /> : null}
              <strong>{n.toLocaleString("pt-BR")}</strong> {n === 1 ? c.um : c.varios}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** Início = Resumo do dia: "você precisa ver isso por causa disso", em linguagem natural e em ordem. */
export function Inicio() {
  const sessao = usarSessao();
  const [params] = useSearchParams();
  const todas = params.get("todas") === "1";
  const { recurso, recarregar } = usarRecurso((s) => api.resumoDoDia(s, todas), `resumo|${todas}`);
  usarTituloDocumento("Início");

  const r = recurso.estado === "ok" ? recurso.dados : null;
  const titulo = r ? `${r.saudacao}, ${sessao.primeiro_nome}.` : "Resumo do dia";
  const grupos = r ? agrupar(r.frases) : null;
  let indice = 0;

  return (
    <div className="pagina pagina--leitura inicio">
      <div className="abertura">
        <DecoracaoMar />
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
          {r && r.frases.length > 0 ? <Numeros contagens={r.contagens} total={r.total_frases} /> : null}
        </div>
      </div>

      {recurso.estado === "carregando" ? <Carregando texto="Carregando o resumo do dia…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {r && r.frases.length === 0 ? (
        <EstadoVazio>
          <p>{r.vazio_texto ?? "Nada novo que precise da sua atenção."}</p>
          <p>
            <Link to="/feed">Abrir as novidades</Link>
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

      {r && r.ha_mais && !todas ? (
        <p className="ver-tudo">
          Mostrando {r.frases.length} de {plural(r.total_frases, "assunto", "assuntos")}.{" "}
          <Link to="/?todas=1">Ver tudo</Link>
        </p>
      ) : null}
      {r && todas ? (
        <p className="ver-tudo">
          Mostrando todos os {plural(r.frases.length, "assunto", "assuntos")}. <Link to="/">Mostrar só os principais</Link>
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
