import { Link } from "react-router-dom";
import { api } from "../api/api";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { FraseResumo } from "../componentes/FraseResumo";
import { SeloPresumido } from "../componentes/Selos";
import { dataHora, plural } from "../util/formato";
import { usarSessao } from "../util/sessao";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

/** Início = Resumo do dia: "você precisa ver isso por causa disso", em linguagem natural e em ordem. */
export function Inicio() {
  const sessao = usarSessao();
  const { recurso, recarregar } = usarRecurso((s) => api.resumoDoDia(s), "resumo");
  usarTituloDocumento("Início");

  const r = recurso.estado === "ok" ? recurso.dados : null;
  const titulo = r ? `${r.saudacao}, ${sessao.primeiro_nome}.` : "Resumo do dia";

  return (
    <div className="pagina pagina--leitura">
      <div className="pagina__cabeca">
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

      {r && r.frases.length > 0 ? (
        <>
          <ol className="lista-frases" aria-label="O que você precisa ver">
            {r.frases.map((f, i) => (
              <li key={`${f.tipo}-${f.item_id ?? f.acao.href}-${i}`}>
                <FraseResumo frase={f} indice={i} />
              </li>
            ))}
          </ol>
          {r.ha_mais ? (
            <p className="ver-tudo">
              Mostrando {r.frases.length} de {plural(r.total_frases, "assunto", "assuntos")}.{" "}
              <Link to="/feed">Ver tudo no feed</Link>
            </p>
          ) : null}
        </>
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
