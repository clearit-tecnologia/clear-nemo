import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA } from "../util/rotulos";
import { useId, useRef, useState, type FormEvent } from "react";
import { api, ErroApi } from "../api/api";
import type { OpcaoStatusBeneficio, PaginaMapa, ResultadoMapa, SugestaoMapa } from "../api/modelos";
import { descritoPor, ErroCampo, ErrosGerais, usarFocoNoErro } from "../componentes/Campo";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";
import { Citacao } from "../componentes/Citacao";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { ListaPresumidos, SeloSePresumido } from "../componentes/Presumidos";
import { SeloIa, SeloTom } from "../componentes/Selos";
import { dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

export const PRESUMIDO_BENEFICIOS = "003-d006-beneficios";
export const PRESUMIDO_TRECHO = "003-d011-trecho";

/** Selo do status do benefício, com o tom definido pela API (`status_opcoes`). */
export function SeloStatus({ status, rotulo, opcoes }: { status: string; rotulo: string; opcoes: OpcaoStatusBeneficio[] }) {
  const tom = opcoes.find((o) => o.valor === status)?.tom ?? "neutro";
  return <SeloTom rotulo={rotulo} tom={tom} prefixo="Status" />;
}

export function regiao(valor: string[]): string {
  return valor.length ? valor.join(", ") : "—";
}

/** `/mapa` (spec 003 §5.2; CA003-05, CA003-07, CA003-17): benefícios vigentes e sugestões da IA. */
export function Mapa() {
  usarTituloDocumento("Mapa de Benefícios");
  const { recurso, recarregar, definir } = usarRecurso((s) => api.mapa(s), "mapa");
  const [mensagem, setMensagem] = useState("");
  const m = recurso.estado === "ok" ? recurso.dados : null;

  function concluir(r: ResultadoMapa) {
    setMensagem(r.mensagem);
    definir(r.mapa);
  }

  return (
    <div className="pagina">
      <CabecalhoPagina
        titulo={NOMES_TELA.mapa}
        sub={
          m ? (
            <>
              Revisão <strong>{m.revisao}</strong> do Mapa. Benefícios da Zona Franca derivados do Perfil Fiscal.{" "}
              <SeloSePresumido id={PRESUMIDO_BENEFICIOS} presumidos={m.presumidos} />
            </>
          ) : null
        }
      >
        <p className="nota">
          Mudança de status só por administradora, com justificativa e evidência de fonte oficial (voltar para “Em dúvida” só
          exige justificativa).
        </p>
      </CabecalhoPagina>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o Mapa…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {m ? (
        <>
          <section className="secao" aria-labelledby="mapa-beneficios">
            <h2 id="mapa-beneficios">Benefícios ({m.beneficios.length.toLocaleString("pt-BR")})</h2>
            {m.beneficios.length ? (
              <div className="tabela-rolavel" role="region" aria-label="Benefícios" tabIndex={0}>
                <table className="tabela">
                  <caption className="sr-only">Benefícios do Mapa vigente</caption>
                  <thead>
                    <tr>
                      <th scope="col">Benefício</th>
                      <th scope="col">Tributo</th>
                      <th scope="col">Região</th>
                      <th scope="col">Status</th>
                      <th scope="col">Base legal</th>
                      <th scope="col">Evidência</th>
                    </tr>
                  </thead>
                  <tbody>
                    {m.beneficios.map((b) => (
                      <tr key={b.codigo}>
                        <td>
                          <LinkPainel href={b.href}>{b.nome || b.codigo}</LinkPainel> <code>{b.codigo}</code>
                        </td>
                        <td>{b.tributo}</td>
                        <td>{regiao(b.regiao)}</td>
                        <td>
                          <SeloStatus status={b.status} rotulo={b.status_rotulo} opcoes={m.status_opcoes} />
                          {b.substituido_por ? (
                            <span className="nota">
                              {" "}
                              por <LinkPainel href={`/mapa/beneficios/${encodeURIComponent(b.substituido_por)}`}>{b.substituido_por}</LinkPainel>
                            </span>
                          ) : null}
                        </td>
                        <td>{b.base_legal || "—"}</td>
                        <td>
                          {b.sem_extracao ? (
                            <SeloTom rotulo="Sem extração de texto" tom="aviso" />
                          ) : (
                            <>
                              <span aria-hidden="true">—</span>
                              <span className="sr-only">sem observação</span>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EstadoVazio>
                <p>Nenhum benefício no Mapa.</p>
              </EstadoVazio>
            )}
          </section>

          <section className="secao" aria-labelledby="mapa-sugestoes">
            <h2 id="mapa-sugestoes">Sugestões da IA aguardando decisão ({m.sugestoes.length.toLocaleString("pt-BR")})</h2>
            {m.sugestoes.length ? (
              <>
                <p className="nota">
                  A sugestão da IA não muda o status até você decidir.
                  {!m.pode_alterar ? " Só administradoras decidem as sugestões." : null}
                </p>
                <ul className="lista-cartoes">
                  {m.sugestoes.map((s) => (
                    <li key={s.id}>
                      <CartaoSugestao s={s} mapa={m} aoConcluir={concluir} aoRecarregar={recarregar} />
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="nota">Nenhuma sugestão pendente.</p>
            )}
          </section>
          <ListaPresumidos presumidos={m.presumidos} />
        </>
      ) : null}
    </div>
  );
}

function CartaoSugestao({
  s,
  mapa,
  aoConcluir,
  aoRecarregar,
}: {
  s: SugestaoMapa;
  mapa: PaginaMapa;
  aoConcluir: (r: ResultadoMapa) => void;
  aoRecarregar: () => void;
}) {
  const b = useId();
  const titulo = `${b}-titulo`;
  return (
    <article className="cartao" aria-labelledby={titulo}>
      <p className="selos">
        <SeloIa rotulo="Sugestão da IA" />
      </p>
      <h3 className="cartao__titulo" id={titulo}>
        <LinkPainel href={s.beneficio_href}>
          {mapa.beneficios.find((x) => x.codigo === s.beneficio_codigo)?.nome || s.beneficio_codigo}
        </LinkPainel>
        : sugerido{" "}
        <SeloStatus status={s.status_sugerido} rotulo={s.status_rotulo} opcoes={mapa.status_opcoes} />
      </h3>
      <p className="nota">
        Item:{" "}
        {s.item_href ? (
          <LinkPainel href={s.item_href}>
            <span className="trecho-fonte">{s.item_titulo ?? "item citado"}</span>
          </LinkPainel>
        ) : (
          <span className="trecho-fonte">{s.item_titulo ?? "item sem título"}</span>
        )}{" "}
        · {dataHora(s.criado_em)}
      </p>
      <Citacao texto={s.trecho} />
      <p className="nota">Trecho citado pela IA.</p>
      {mapa.pode_alterar ? <FormSugestao s={s} mapa={mapa} aoConcluir={aoConcluir} aoRecarregar={aoRecarregar} /> : null}
    </article>
  );
}

function FormSugestao({
  s,
  mapa,
  aoConcluir,
  aoRecarregar,
}: {
  s: SugestaoMapa;
  mapa: PaginaMapa;
  aoConcluir: (r: ResultadoMapa) => void;
  aoRecarregar: () => void;
}) {
  const b = useId();
  const [justificativa, setJustificativa] = useState("");
  const [substituto, setSubstituto] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState("");
  const [enviando, setEnviando] = useState(false);
  const decisao = useRef<"aceitar" | "recusar">("aceitar");
  const form = useRef<HTMLFormElement>(null);
  usarFocoNoErro(form, erros);
  const substituicao = s.status_sugerido === "substituido";

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito("");
    const e: Record<string, string> = {};
    const j = validarJustificativa(justificativa);
    if (j) e.justificativa = j;
    if (substituicao && decisao.current === "aceitar" && !substituto) e.substituido_por = "Escolha o benefício substituto para aceitar.";
    setErros(e);
    if (Object.keys(e).length) return;
    setEnviando(true);
    try {
      aoConcluir(
        await api.decidirSugestao(s.id, {
          decisao: decisao.current,
          justificativa: justificativa.trim(),
          evidencia_item_id: s.item_id,
          evidencia_trecho: s.trecho,
          substituido_por: substituicao && decisao.current === "aceitar" ? substituto || null : null,
        }),
      );
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) setConflito(x.message || "A sugestão já foi decidida.");
      else if (x instanceof ErroApi && x.status === 422) setErros(x.campos);
      else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível registrar a decisão agora." });
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form ref={form} className="formulario formulario-003 painel-acao" onSubmit={enviar} noValidate aria-label={`Decidir a sugestão para ${s.beneficio_codigo}`}>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>{conflito} Recarregue o Mapa para ver a situação atual.</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar o Mapa
          </button>
        </div>
      ) : null}
      <ErrosGerais erros={erros} campos={(k) => k === "justificativa" || (substituicao && k === "substituido_por")} />
      {substituicao ? (
        <div className="campo">
          <label htmlFor={`${b}-substituto`}>Substituído por (ao aceitar)</label>
          <select
            id={`${b}-substituto`}
            value={substituto}
            onChange={(e) => setSubstituto(e.target.value)}
            aria-invalid={erros.substituido_por ? true : undefined}
            aria-describedby={descritoPor(`${b}-substituto`, erros.substituido_por)}
          >
            <option value="">Selecione</option>
            {mapa.beneficios
              .filter((x) => x.codigo !== s.beneficio_codigo)
              .map((x) => (
                <option key={x.codigo} value={x.codigo}>
                  {x.nome || x.codigo}
                </option>
              ))}
          </select>
          <ErroCampo id={`${b}-substituto`} erro={erros.substituido_por} />
        </div>
      ) : null}
      <CampoJustificativa
        id={`${b}-justificativa`}
        valor={justificativa}
        aoMudar={setJustificativa}
        erro={erros.justificativa}
        linhas={2}
        dica="A evidência é o trecho citado pela IA."
      />
      <div className="pagina__acoes">
        <button type="submit" className="botao botao--primario" disabled={enviando} onClick={() => (decisao.current = "aceitar")}>
          Aceitar{" "}<span className="sr-only">a sugestão para {s.beneficio_codigo}</span>
        </button>
        <button type="submit" className="botao botao--secundario" disabled={enviando} onClick={() => (decisao.current = "recusar")}>
          Recusar{" "}<span className="sr-only">a sugestão para {s.beneficio_codigo}</span>
        </button>
      </div>
    </form>
  );
}
