import { useId, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { DetalheCargaReferencia, ResultadoCargaReferencia } from "../api/modelos";
import { descritoPor, ErroCampo, ErrosGerais, usarFocoNoErro } from "../componentes/Campo";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { SeloTom } from "../componentes/Selos";
import { dataHora, plural } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { mensagemDaNavegacao } from "./Perfil";

const pct = (n: number) => `${n.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;
const num = (n: number) => n.toLocaleString("pt-BR");

/** `/referencias/cargas/:id` (spec 003 §5.3; D003-01; CA003-08 a 12): comparação, erros por linha e decisão. */
export function ReferenciaCarga() {
  const { id = "" } = useParams();
  const local = useLocation();
  const { recurso, recarregar, definir } = usarRecurso((s) => api.carga(id, s), `carga|${id}`);
  const [mensagem, setMensagem] = useState(() => mensagemDaNavegacao(local.state));
  const d = recurso.estado === "ok" ? recurso.dados : null;
  const c = d?.carga;
  const titulo = c ? `Carga nº ${c.numero} · ${c.tabela_rotulo}` : "Carga de referência";
  usarTituloDocumento(titulo);

  function concluir(r: ResultadoCargaReferencia) {
    setMensagem(r.mensagem);
    definir(r.carga);
  }

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/referencias">Voltar às referências</Link>
      </p>
      <div className="pagina__cabeca">
        {c ? (
          <p className="selos">
            <SeloTom rotulo={c.resultado_selo.rotulo} tom={c.resultado_selo.tom} prefixo="Validação" />
            {c.decisao_selo ? <SeloTom rotulo={c.decisao_selo.rotulo} tom={c.decisao_selo.tom} prefixo="Decisão" /> : null}
          </p>
        ) : null}
        <h1 className="titulo-pagina" tabIndex={-1}>
          {titulo}
        </h1>
      </div>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando a carga…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {d && c ? (
        <>
          {c.resultado === "rejeitada" ? (
            <div className="mensagem mensagem--erro">
              <p>
                <strong>Carga rejeitada na validação:</strong> {c.motivo_rejeicao || "veja os erros por linha."} Corrija o arquivo e{" "}
                <Link to="/referencias/enviar">envie uma nova carga</Link>.
              </p>
            </div>
          ) : null}

          <dl className="pares">
            <div>
              <dt>Enviada por</dt>
              <dd>{c.autor ?? "—"}</dd>
            </div>
            <div>
              <dt>Enviada em</dt>
              <dd>{dataHora(c.criado_em) || "—"}</dd>
            </div>
            <div>
              <dt>Linhas aceitas</dt>
              <dd>{num(c.aceitas)}</dd>
            </div>
            <div>
              <dt>Linhas rejeitadas</dt>
              <dd>{num(c.rejeitadas)}</dd>
            </div>
            <div>
              <dt>Pendências geradas</dt>
              <dd>{num(c.pendencias)}</dd>
            </div>
          </dl>

          {d.comparacao ? (
            <section className="secao" aria-labelledby="carga-comparacao">
              <h2 id="carga-comparacao">Comparação com a tabela vigente</h2>
              <ul className="numeros">
                <li>
                  <strong>{num(d.comparacao.proposta)}</strong> na proposta
                </li>
                <li>
                  <strong>{num(d.comparacao.vigentes)}</strong> vigentes hoje
                </li>
                <li>
                  <strong>{num(d.comparacao.incluidos)}</strong> incluídos
                </li>
                <li>
                  <strong>{num(d.comparacao.alterados)}</strong> alterados
                </li>
                <li>
                  <strong>{num(d.comparacao.inalterados)}</strong> inalterados
                </li>
                <li>
                  <strong>{num(d.comparacao.ausentes)}</strong> ausentes do arquivo
                </li>
                <li className={d.comparacao.acima_do_limite ? "numeros__alerta" : undefined}>
                  <strong>{pct(d.comparacao.queda_pct)}</strong> de queda se remover os ausentes (limite {pct(d.limite_queda_pct)})
                  {d.comparacao.acima_do_limite ? <span className="sr-only">: acima do limite</span> : null}
                </li>
              </ul>
            </section>
          ) : null}

          <section className="secao" aria-labelledby="carga-erros">
            <h2 id="carga-erros">Erros por linha</h2>
            {d.erros_linha === null ? (
              <p className="nota">Os erros por linha mostram dados individualizados e são restritos às administradoras.</p>
            ) : d.erros_linha.length ? (
              <div className="tabela-rolavel" role="region" aria-label="Tabela de erros por linha" tabIndex={0}>
                <table className="tabela">
                  <caption className="sr-only">Erros por linha do arquivo</caption>
                  <thead>
                    <tr>
                      <th scope="col" className="tabela__numero">
                        Linha
                      </th>
                      <th scope="col">Coluna</th>
                      <th scope="col">Problema</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.erros_linha.map((e, i) => (
                      <tr key={`${e.linha}|${e.coluna ?? ""}|${i}`}>
                        <td className="tabela__numero">{num(e.linha)}</td>
                        <td>{e.coluna ? <code>{e.coluna}</code> : "—"}</td>
                        <td>{e.mensagem}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="nota">Nenhuma linha rejeitada.</p>
            )}
          </section>

          {c.decisao ? (
            <div className="mensagem mensagem--aviso secao">
              <p>
                <strong>Decisão registrada:</strong> carga {c.decisao_selo?.rotulo.toLowerCase() ?? c.decisao}. Uma nova mudança exige
                nova carga.
              </p>
            </div>
          ) : c.resultado === "aguardando_aprovacao" && d.pode_decidir ? (
            <FormDecisao key={c.id} d={d} aoConcluir={concluir} aoRecarregar={recarregar} />
          ) : c.resultado === "aguardando_aprovacao" ? (
            <p className="nota secao">A carga aguarda a decisão de uma administradora.</p>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

function FormDecisao({
  d,
  aoConcluir,
  aoRecarregar,
}: {
  d: DetalheCargaReferencia;
  aoConcluir: (r: ResultadoCargaReferencia) => void;
  aoRecarregar: () => void;
}) {
  const b = useId();
  const [remover, setRemover] = useState(false);
  const [confirmar, setConfirmar] = useState(false);
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState("");
  const [enviando, setEnviando] = useState(false);
  const decisao = useRef<"aprovada" | "recusada">("aprovada");
  const form = useRef<HTMLFormElement>(null);
  usarFocoNoErro(form, erros);
  const cmp = d.comparacao;
  const limite = pct(d.limite_queda_pct);

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito("");
    const e: Record<string, string> = {};
    const j = validarJustificativa(justificativa, 1);
    if (j) e.justificativa = j;
    // D003-15: aprovar removendo os ausentes exige a confirmação. A queda acima do limite o servidor confere
    // (o cálculo é dele) e devolve 422 em `confirmar_queda`, mostrado nesta mesma caixa.
    if (decisao.current === "aprovada" && remover && !confirmar)
      e.confirmar_queda = "Para aprovar removendo os ausentes, marque a confirmação.";
    setErros(e);
    if (Object.keys(e).length) return;
    setEnviando(true);
    try {
      aoConcluir(
        await api.decidirCarga(String(d.carga.id), {
          decisao: decisao.current,
          justificativa: justificativa.trim(),
          remover_ausentes: remover,
          confirmar_queda: confirmar,
        }),
      );
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) setConflito(x.message || "A carga mudou desde que você a abriu.");
      else if (x instanceof ErroApi && x.status === 422) setErros(x.campos);
      else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível registrar a decisão agora." });
    } finally {
      setEnviando(false);
    }
  }

  return (
    <section className="secao cartao" aria-labelledby={`${b}-titulo`}>
      <h2 id={`${b}-titulo`}>Decidir sobre a proposta</h2>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>{conflito} Recarregue antes de decidir.</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar a carga
          </button>
        </div>
      ) : null}
      <ErrosGerais erros={erros} campos={(k) => k === "justificativa" || k === "confirmar_queda"} />
      <form ref={form} className="formulario formulario-003" onSubmit={enviar} noValidate>
        <label className="opcao opcao--caixa">
          <input type="checkbox" checked={remover} onChange={(e) => setRemover(e.target.checked)} aria-describedby={`${b}-remover-dica`} />
          Remover os ausentes
        </label>
        <p className="campo__dica" id={`${b}-remover-dica`}>
          Os CNPJs que estão na tabela vigente e não estão neste arquivo saem da tabela vigente
          {cmp ? ` (${plural(cmp.ausentes, "registro", "registros")})` : ""}. Sem esta opção, eles continuam valendo.
        </p>
        {cmp?.acima_do_limite ? (
          <p className="mensagem mensagem--erro">
            <strong>Queda acima do limite:</strong> remover os ausentes reduz a tabela vigente em {pct(cmp.queda_pct)}, acima de{" "}
            {limite}. Para aprovar assim, marque a confirmação abaixo.
          </p>
        ) : null}
        <label className="opcao opcao--caixa">
          <input
            type="checkbox"
            checked={confirmar}
            onChange={(e) => setConfirmar(e.target.checked)}
            aria-invalid={erros.confirmar_queda ? true : undefined}
            aria-describedby={descritoPor(`${b}-confirmar`, erros.confirmar_queda)}
          />
          Confirmo a remoção e a queda acima de {limite}
        </label>
        <ErroCampo id={`${b}-confirmar`} erro={erros.confirmar_queda} />
        <CampoJustificativa
          id={`${b}-justificativa`}
          valor={justificativa}
          aoMudar={setJustificativa}
          erro={erros.justificativa}
          minimo={1}
          dica="Diga por que a carga foi aprovada ou recusada."
        />
        <div className="pagina__acoes">
          <button type="submit" className="botao botao--primario" disabled={enviando} onClick={() => (decisao.current = "aprovada")}>
            Aprovar carga
          </button>
          <button type="submit" className="botao botao--secundario" disabled={enviando} onClick={() => (decisao.current = "recusada")}>
            Recusar carga
          </button>
        </div>
      </form>
    </section>
  );
}
