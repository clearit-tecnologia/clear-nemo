import { useId, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { DetalheBeneficio, ResultadoBeneficio } from "../api/modelos";
import { descritoPor, ErroCampo, ErrosGerais, usarFocoNoErro } from "../componentes/Campo";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { ListaPresumidos, SeloSePresumido } from "../componentes/Presumidos";
import { SeloTom } from "../componentes/Selos";
import { Versoes } from "../componentes/Versoes";
import { dataCurta } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { PRESUMIDO_TRECHO, regiao, SeloStatus } from "./Mapa";

const CAMPOS = ["status", "substituido_por", "evidencia_item_id", "evidencia_trecho", "base_legal", "justificativa"];

/** `/mapa/beneficios/:codigo` (spec 003 §5.2; CA003-06, CA003-17; D003-11): detalhe, histórico e mudança de status. */
export function MapaBeneficio() {
  const { codigo = "" } = useParams();
  const { recurso, recarregar, definir } = usarRecurso((s) => api.beneficio(codigo, s), `beneficio|${codigo}`);
  const [mensagem, setMensagem] = useState("");
  const d = recurso.estado === "ok" ? recurso.dados : null;
  const b = d?.beneficio;
  const nome = b ? b.nome || b.codigo : "Benefício";
  usarTituloDocumento(`${nome} · Mapa de Benefícios`);

  function concluir(r: ResultadoBeneficio) {
    setMensagem(r.mensagem);
    definir(r.beneficio);
  }

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/mapa">Voltar ao Mapa</Link>
      </p>
      <div className="pagina__cabeca">
        {d && b ? (
          <p className="selos">
            <SeloStatus status={b.status} rotulo={b.status_rotulo} opcoes={d.status_opcoes} />
            {b.sem_extracao ? <SeloTom rotulo="Evidência sem extração de texto" tom="aviso" /> : null}
          </p>
        ) : null}
        <h1 className="titulo-pagina" tabIndex={-1}>
          {nome}
        </h1>
      </div>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o benefício…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {d && b ? (
        <>
          <dl className="pares">
            <div>
              <dt>Código</dt>
              <dd>
                <code>{b.codigo}</code>
              </dd>
            </div>
            <div>
              <dt>Tributo</dt>
              <dd>{b.tributo}</dd>
            </div>
            {b.operacao ? (
              <div>
                <dt>Operação</dt>
                <dd>{b.operacao}</dd>
              </div>
            ) : null}
            <div>
              <dt>Região</dt>
              <dd>{regiao(b.regiao)}</dd>
            </div>
            <div>
              <dt>Base legal</dt>
              <dd>{b.base_legal || "—"}</dd>
            </div>
            {b.substituido_por ? (
              <div>
                <dt>Substituído por</dt>
                <dd>
                  <LinkPainel href={`/mapa/beneficios/${encodeURIComponent(b.substituido_por)}`}>{b.substituido_por}</LinkPainel>
                </dd>
              </div>
            ) : null}
          </dl>

          {d.pode_alterar ? (
            <FormStatus key={`${b.status}|${d.historico[0]?.numero ?? 0}`} d={d} aoConcluir={concluir} aoRecarregar={recarregar} />
          ) : (
            <p className="nota">Só administradoras mudam o status dos benefícios.</p>
          )}

          <div className="secao pilha-cartoes">
            <Versoes versoes={d.historico} titulo="Histórico de versões" />
          </div>
          {!d.historico.length ? <p className="nota">Nenhuma versão registrada.</p> : null}
          <ListaPresumidos presumidos={d.presumidos} />
        </>
      ) : null}
    </div>
  );
}

function FormStatus({
  d,
  aoConcluir,
  aoRecarregar,
}: {
  d: DetalheBeneficio;
  aoConcluir: (r: ResultadoBeneficio) => void;
  aoRecarregar: () => void;
}) {
  const id = useId();
  const b = d.beneficio;
  const [status, setStatus] = useState(b.status);
  const [substituto, setSubstituto] = useState(b.substituido_por ?? "");
  const [item, setItem] = useState("");
  const [trecho, setTrecho] = useState("");
  const [baseLegal, setBaseLegal] = useState(b.base_legal ?? "");
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState("");
  const [enviando, setEnviando] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  usarFocoNoErro(form, erros);
  const L = d.limites;

  function validar(): Record<string, string> {
    const e: Record<string, string> = {};
    if (status === "substituido" && !substituto) e.substituido_por = "Escolha o benefício substituto.";
    if (status !== "em_duvida") {
      if (!item) e.evidencia_item_id = "Escolha o item oficial da evidência.";
      if (!trecho.trim()) e.evidencia_trecho = "Copie o trecho literal do item.";
    }
    if (trecho.length > L.evidencia_trecho) e.evidencia_trecho = `Use no máximo ${L.evidencia_trecho.toLocaleString("pt-BR")} caracteres.`;
    if (baseLegal.length > L.base_legal) e.base_legal = `Use no máximo ${L.base_legal.toLocaleString("pt-BR")} caracteres.`;
    const j = validarJustificativa(justificativa, 1);
    if (j) e.justificativa = j;
    return e;
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito("");
    const e = validar();
    setErros(e);
    if (Object.keys(e).length) return;
    setEnviando(true);
    try {
      aoConcluir(
        await api.mudarStatusBeneficio(b.codigo, {
          status,
          justificativa: justificativa.trim(),
          evidencia_item_id: item || null,
          evidencia_trecho: trecho.trim() || null,
          base_legal: baseLegal.trim() || null,
          substituido_por: substituto || null,
        }),
      );
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) setConflito(x.message || "O benefício mudou desde que você o abriu.");
      else if (x instanceof ErroApi && x.status === 422) setErros(x.campos);
      else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível salvar o status agora." });
    } finally {
      setEnviando(false);
    }
  }

  const attrs = (campo: string, dica = false) => ({
    "aria-invalid": erros[campo] ? true : undefined,
    "aria-describedby": descritoPor(`${id}-${campo}`, erros[campo], dica),
  });

  return (
    <section className="secao cartao" aria-labelledby={`${id}-titulo`}>
      <h2 id={`${id}-titulo`}>Mudar status</h2>
      <p className="nota">
        Exige justificativa e evidência de fonte oficial, exceto para voltar a “Em dúvida”. A mudança é auditada e aumenta a
        revisão do Mapa.
      </p>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>{conflito} Recarregue antes de salvar.</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar o benefício
          </button>
        </div>
      ) : null}
      <ErrosGerais erros={erros} campos={(k) => CAMPOS.includes(k)} />
      <form ref={form} className="formulario formulario-003" onSubmit={enviar} noValidate>
        <div className="campos-linha">
          <div className="campo">
            <label htmlFor={`${id}-status`}>Novo status</label>
            <select id={`${id}-status`} value={status} onChange={(e) => setStatus(e.target.value)} {...attrs("status")}>
              {d.status_opcoes.map((o) => (
                <option key={o.valor} value={o.valor}>
                  {o.rotulo}
                </option>
              ))}
            </select>
            <ErroCampo id={`${id}-status`} erro={erros.status} />
          </div>
          <div className="campo">
            <label htmlFor={`${id}-substituido_por`}>Substituído por</label>
            <p className="campo__dica" id={`${id}-substituido_por-dica`}>
              Obrigatório quando o status for “Substituído”.
            </p>
            <select
              id={`${id}-substituido_por`}
              value={substituto}
              onChange={(e) => setSubstituto(e.target.value)}
              {...attrs("substituido_por", true)}
            >
              <option value="">Nenhum</option>
              {d.substitutos.map((o) => (
                <option key={o.codigo} value={o.codigo}>
                  {o.nome || o.codigo}
                </option>
              ))}
            </select>
            <ErroCampo id={`${id}-substituido_por`} erro={erros.substituido_por} />
          </div>
        </div>
        <div className="campo">
          <label htmlFor={`${id}-evidencia_item_id`}>Evidência: item oficial</label>
          <select id={`${id}-evidencia_item_id`} value={item} onChange={(e) => setItem(e.target.value)} {...attrs("evidencia_item_id")}>
            <option value="">Sem evidência (só para voltar a “Em dúvida”)</option>
            {d.itens_oficiais.map((i) => (
              <option key={i.id} value={i.id}>
                {i.titulo ?? "Item sem título"}
                {i.publicado_em ? ` · ${dataCurta(i.publicado_em)}` : ""}
              </option>
            ))}
          </select>
          <ErroCampo id={`${id}-evidencia_item_id`} erro={erros.evidencia_item_id} />
        </div>
        <div className="campo">
          <label htmlFor={`${id}-evidencia_trecho`}>Trecho literal do item</label>
          <p className="campo__dica" id={`${id}-evidencia_trecho-dica`}>
            Copie o trecho exatamente como está no item; ele é conferido no texto extraído. Item sem extração de texto é aceito com a
            marca “sem extração”. <SeloSePresumido id={PRESUMIDO_TRECHO} presumidos={d.presumidos} />
          </p>
          <textarea
            id={`${id}-evidencia_trecho`}
            rows={4}
            maxLength={L.evidencia_trecho}
            value={trecho}
            onChange={(e) => setTrecho(e.target.value)}
            {...attrs("evidencia_trecho", true)}
          />
          <ErroCampo id={`${id}-evidencia_trecho`} erro={erros.evidencia_trecho} />
        </div>
        <div className="campo">
          <label htmlFor={`${id}-base_legal`}>Base legal</label>
          <input
            id={`${id}-base_legal`}
            type="text"
            maxLength={L.base_legal}
            value={baseLegal}
            onChange={(e) => setBaseLegal(e.target.value)}
            {...attrs("base_legal")}
          />
          <ErroCampo id={`${id}-base_legal`} erro={erros.base_legal} />
        </div>
        <CampoJustificativa
          id={`${id}-justificativa`}
          valor={justificativa}
          aoMudar={setJustificativa}
          erro={erros.justificativa}
          minimo={1}
          dica="Diga por que o status mudou; fica no histórico do benefício."
        />
        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Salvando…" : "Salvar status"}
        </button>
      </form>
    </section>
  );
}
