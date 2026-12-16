// Blocos do Painel que vieram da 008 (T05, T06; React na T08): linha do tempo de vigências, Zona Franca / Suframa,
// plano de ação e descartados. Os dados e a ordem vêm prontos do servidor (`/api/dashboard`, `/api/vigencias`); aqui
// só se exibe. Títulos de fonte ficam em `.trecho-fonte` (texto literal; ADR-95).
import { useId, useState } from "react";
import type { AcaoPlano, DataLinha, ItemResumo, LinhaDoTempo, PlanoAcao, ResumoDescartados, ZonaFranca } from "../api/modelos";
import { EstadoVazio } from "./Estados";
import { LinkPainel } from "./LinkPainel";
import { SeloRelevancia } from "./Selos";
import { ROTULO_SITUACAO_PRAZO, dataCurta, plural } from "../util/formato";

const RELEVANCIAS = new Set(["alta", "media", "baixa", "nao_se_aplica"]);

/* ---------- lista de itens resumidos (Zona Franca e página /zona-franca) ---------- */

export function ListaItensResumo({ itens, rotulo }: { itens: ItemResumo[]; rotulo: string }) {
  return (
    <ul className="lista-resumo" aria-label={rotulo}>
      {itens.map((i) => (
        <li key={i.item_id}>
          {i.relevancia && RELEVANCIAS.has(i.relevancia) ? (
            <SeloRelevancia valor={i.relevancia as "alta" | "media" | "baixa" | "nao_se_aplica"} />
          ) : null}
          <LinkPainel href={i.href}>
            <span className="trecho-fonte">{i.titulo}</span>
          </LinkPainel>
          <span className="nota">
            {[i.fonte_nome, i.publicado_em ? dataCurta(i.publicado_em) : null].filter(Boolean).join(" · ")}
          </span>
          {i.sinal_buscar_ato ? <span className="etiqueta">Fonte complementar: buscar o ato oficial</span> : null}
          {i.em_avaliacao ? <span className="etiqueta">Em avaliação</span> : null}
        </li>
      ))}
    </ul>
  );
}

/* ---------- linha do tempo de vigências (CA008-05) ---------- */

function quando(dias: number): string {
  if (dias === 0) return "hoje";
  if (dias === 1) return "amanhã";
  if (dias === -1) return "ontem";
  return dias > 0 ? `em ${dias} dias` : `há ${-dias} dias`;
}

function Datas({ datas, rotulo }: { datas: DataLinha[]; rotulo: string }) {
  return (
    <ol className="lista-resumo linha-tempo" aria-label={rotulo}>
      {datas.map((d) => (
        <li key={`${d.item_id}-${d.tipo_data}-${d.data}`} className={d.dias >= 0 && d.dias <= 7 ? "linha-tempo__item--proximo" : undefined}>
          <span className="nota">
            <time dateTime={d.data}>{dataCurta(d.data)}</time> · <span className="etiqueta">{d.tipo_rotulo}</span> ·{" "}
            {quando(d.dias)}
          </span>
          <LinkPainel href={d.href}>
            <span className="trecho-fonte">{d.titulo}</span>
          </LinkPainel>
          {d.trecho ? (
            <q className="trecho-fonte nota">{d.trecho}</q>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

/** Bloco do Painel (`completo` falso: só os próximos dias) e corpo da página `/vigencias` (`completo`). */
export function LinhaDoTempoVigencias({ linha }: { linha: LinhaDoTempo }) {
  const j = linha.janela_dias;
  return (
    <section className="secao secao--cartao" id="bloco-vigencias" aria-labelledby="vigencias-titulo">
      <h2 id="vigencias-titulo">Linha do tempo de vigências</h2>
      {linha.completo ? (
        <>
          <h3>Entraram em vigor nos últimos {j} dias</h3>
          {linha.recentes.length ? (
            <Datas datas={linha.recentes} rotulo={`Últimos ${j} dias`} />
          ) : (
            <p className="nota">Nenhuma data no período.</p>
          )}
        </>
      ) : null}
      <h3>Próximos {j} dias</h3>
      {linha.proximos.length ? (
        <>
          <Datas datas={linha.proximos} rotulo={`Próximos ${j} dias`} />
          {!linha.completo && linha.total_proximos > linha.proximos.length ? (
            <p className="nota">
              Mostrando {linha.proximos.length} de {linha.total_proximos.toLocaleString("pt-BR")}.
            </p>
          ) : null}
        </>
      ) : (
        <p className="nota">Nenhuma vigência nem prazo nos próximos {j} dias.</p>
      )}
      {linha.completo ? (
        <>
          <h3>Depois</h3>
          {linha.depois.length ? (
            <Datas datas={linha.depois} rotulo="Depois" />
          ) : (
            <p className="nota">Nenhuma data depois de {j} dias.</p>
          )}
        </>
      ) : null}
      {linha.total_nao_identificadas ? (
        <>
          <h3>Vigência não identificada ({linha.total_nao_identificadas.toLocaleString("pt-BR")})</h3>
          <p className="nota">O sistema não achou a data de vigência no texto. Confira no item.</p>
          <ul className="lista-resumo" aria-label="Vigência não identificada">
            {linha.nao_identificadas.map((s) => (
              <li key={s.item_id}>
                <LinkPainel href={s.href}>
                  <span className="trecho-fonte">{s.titulo}</span>
                </LinkPainel>
              </li>
            ))}
          </ul>
          {linha.total_nao_identificadas > linha.nao_identificadas.length ? (
            <p className="nota">
              Mostrando {linha.nao_identificadas.length} de {linha.total_nao_identificadas.toLocaleString("pt-BR")}.
            </p>
          ) : null}
        </>
      ) : null}
      {!linha.completo ? (
        <p>
          <LinkPainel href="/vigencias">Ver a linha do tempo completa</LinkPainel>
        </p>
      ) : null}
    </section>
  );
}

/* ---------- Zona Franca / Suframa (CA008-03) ---------- */

export function ZonaFrancaBloco({ zf }: { zf: ZonaFranca }) {
  return (
    <section className="secao secao--cartao" id="bloco-zona-franca" aria-labelledby="zona-franca-titulo">
      <h2 id="zona-franca-titulo">Zona Franca / Suframa</h2>
      <h3>
        Mapa de Benefícios{zf.mapa_revisao !== null ? <span className="nota"> (revisão {zf.mapa_revisao})</span> : null}
      </h3>
      {zf.beneficios.length ? (
        <ul className="lista-resumo" aria-label="Benefícios do Mapa">
          {zf.beneficios.map((b) => (
            <li key={b.codigo}>
              <LinkPainel href={b.href}>{b.nome}</LinkPainel>
              <span className="nota">
                <span className="etiqueta">
                  <span className="sr-only">Status: </span>
                  {b.status_rotulo}
                </span>{" "}
                {b.tributo} · Base legal: {b.base_legal}
                {b.evidencia_verificada === "sem_extracao" ? " · evidência sem texto extraído" : ""}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="nota">Mapa de Benefícios ainda não carregado.</p>
      )}
      {zf.total_sugestoes ? (
        <>
          <p>
            <LinkPainel href={zf.href_mapa}>
              {plural(zf.total_sugestoes, "sugestão de status pendente", "sugestões de status pendentes")}
            </LinkPainel>
          </p>
          <ul className="lista-resumo" aria-label="Sugestões de status pendentes">
            {zf.sugestoes.map((s, i) => (
              <li key={`${s.beneficio_codigo}-${i}`}>
                <span className="etiqueta">Sugestão da IA</span> {s.beneficio_nome}: {s.status_rotulo}
                {s.item_titulo ? (
                  <>
                    {" · "}
                    {s.item_href ? (
                      <LinkPainel href={s.item_href}>
                        <span className="trecho-fonte">{s.item_titulo}</span>
                      </LinkPainel>
                    ) : (
                      <span className="trecho-fonte">{s.item_titulo}</span>
                    )}
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <h3>Alterações da LC 214 por capítulo</h3>
      {zf.alteracoes.length ? (
        <ListaItensResumo itens={zf.alteracoes} rotulo="Alterações da LC 214 por capítulo" />
      ) : (
        <p className="nota">Nenhuma alteração de capítulo na trilha Zona Franca.</p>
      )}
      <h3>Itens da trilha Zona Franca</h3>
      {zf.itens.length ? (
        <ListaItensResumo itens={zf.itens} rotulo="Itens da trilha Zona Franca" />
      ) : (
        <p className="nota">Nenhum item na trilha Zona Franca.</p>
      )}
      <p>
        <LinkPainel href={zf.href_itens}>
          Ver os {(zf.total_itens + zf.total_alteracoes).toLocaleString("pt-BR")} itens da trilha
        </LinkPainel>
        {" · "}
        <LinkPainel href={zf.href_mapa}>Abrir o Mapa de Benefícios</LinkPainel>
      </p>
    </section>
  );
}

/* ---------- Plano de ação (CA008-06) ---------- */

function Acao({ a }: { a: AcaoPlano }) {
  return (
    <li className={a.atrasada ? "acao-plano acao-plano--atrasada" : "acao-plano"}>
      <p className="cartao__topo">
        {a.comece_por_aqui ? <span className="etiqueta etiqueta--destaque">Comece por aqui</span> : null}
        <span className="etiqueta">
          <span className="sr-only">Status: </span>
          {a.status_rotulo}
        </span>
        {a.atrasada ? (
          <strong className="etiqueta etiqueta--alerta">
            <span aria-hidden="true">⚠ </span>Atrasada
          </strong>
        ) : a.situacao_prazo ? (
          <span className="etiqueta">{ROTULO_SITUACAO_PRAZO[a.situacao_prazo] ?? a.situacao_prazo}</span>
        ) : null}
      </p>
      <LinkPainel href={a.href}>{a.descricao}</LinkPainel>
      <span className="nota">
        {[
          a.prazo ? `Prazo: ${dataCurta(a.prazo)}` : null,
          `Responsável: ${a.executor ?? "—"}`,
          `Acompanhante: ${a.acompanhante ?? "—"}`,
        ]
          .filter(Boolean)
          .join(" · ")}
      </span>
      {a.motivo ? (
        <span className="nota">
          <span className="sr-only">Motivo da posição: </span>
          {a.motivo}
        </span>
      ) : null}
    </li>
  );
}

export function PlanoAcaoBloco({ plano }: { plano: PlanoAcao }) {
  const [minhas, setMinhas] = useState(false);
  const idFiltro = useId();
  const lista = minhas ? plano.minhas : plano.acoes;
  const total = minhas ? plano.total_minhas : plano.total_abertas;
  const n = (s: string) => (plano.por_status[s] ?? 0).toLocaleString("pt-BR");
  return (
    <section className="secao secao--cartao" id="bloco-plano" aria-labelledby="plano-titulo">
      <h2 id="plano-titulo">Plano de ação</h2>
      {plano.aviso ? <p className="mensagem mensagem--aviso">{plano.aviso}</p> : null}
      <p className="nota">
        <LinkPainel href="/acoes?estado=a_fazer">{n("a_fazer")} a fazer</LinkPainel> ·{" "}
        <LinkPainel href="/acoes?estado=em_andamento">{n("em_andamento")} em andamento</LinkPainel> ·{" "}
        <LinkPainel href="/acoes?estado=concluida">{n("concluida")} concluídas</LinkPainel> ·{" "}
        <LinkPainel href="/acoes?estado=cancelada">{n("cancelada")} canceladas</LinkPainel>
        {plano.atrasadas ? (
          <>
            {" · "}
            <strong>
              <span aria-hidden="true">⚠ </span>
              {plural(plano.atrasadas, "atrasada", "atrasadas")}
            </strong>
          </>
        ) : null}
      </p>
      <div className="grupo-botoes" role="group" aria-labelledby={idFiltro}>
        <span id={idFiltro} className="sr-only">
          Filtro do plano de ação
        </span>
        <button type="button" className="botao botao--secundario" aria-pressed={!minhas} onClick={() => setMinhas(false)}>
          Todas as ações
        </button>
        <button type="button" className="botao botao--secundario" aria-pressed={minhas} onClick={() => setMinhas(true)}>
          Minhas ações ({plano.total_minhas.toLocaleString("pt-BR")})
        </button>
      </div>
      {lista.length ? (
        <ol className="lista-resumo" aria-label={minhas ? "Minhas ações" : "Ações na ordem sugerida de início"}>
          {lista.map((a) => (
            <Acao key={a.acao_id} a={a} />
          ))}
        </ol>
      ) : (
        <EstadoVazio>
          <p>{minhas ? "Nenhuma ação aberta com você como acompanhante." : "Nenhuma ação aberta."}</p>
        </EstadoVazio>
      )}
      {total > lista.length ? (
        <p className="nota">
          Mostrando {lista.length} de {total.toLocaleString("pt-BR")}.
        </p>
      ) : null}
      <p>
        <LinkPainel href={minhas && plano.href_minhas ? plano.href_minhas : plano.href}>Abrir o plano de ação</LinkPainel>
      </p>
    </section>
  );
}

/* ---------- Descartados (recolhido; spec 004 §5.4) ---------- */

export function DescartadosBloco({ ds }: { ds: ResumoDescartados }) {
  return (
    <section className="secao secao--cartao" id="bloco-descartados" aria-labelledby="descartados-titulo">
      <h2 id="descartados-titulo">Descartados</h2>
      <details>
        <summary>
          {plural(ds.total, "descartado", "descartados")}
          {ds.total_sinalizados
            ? ` · ${ds.total_sinalizados.toLocaleString("pt-BR")} com sinalização de prazo aguardando decisão`
            : ""}
        </summary>
        {ds.sinalizados.length ? (
          <>
            <p className="nota">
              Descartados por regra, mas com data próxima: cabe ao time fiscal confirmar o descarte ou reclassificar.
            </p>
            <ul className="lista-resumo" aria-label="Descartados com sinalização de prazo">
              {ds.sinalizados.map((s) => (
                <li key={s.item_id}>
                  <LinkPainel href={s.href}>
                    <span className="trecho-fonte">{s.titulo}</span>
                  </LinkPainel>
                  <span className="nota">
                    {s.tipo_rotulo}
                    {s.data ? ` em ${dataCurta(s.data)}` : ""}
                    {s.dias !== null ? ` · ${s.dias < 0 ? "já passou" : quando(s.dias)}` : ""}
                  </span>
                </li>
              ))}
            </ul>
            {ds.total_sinalizados > ds.sinalizados.length ? (
              <p className="nota">
                Mostrando {ds.sinalizados.length} de {ds.total_sinalizados.toLocaleString("pt-BR")}.
              </p>
            ) : null}
          </>
        ) : null}
        <p>
          <LinkPainel href={ds.href}>
            Ver os descartados{ds.total_sinalizados ? " e decidir as sinalizações" : ""}
          </LinkPainel>
        </p>
      </details>
    </section>
  );
}
