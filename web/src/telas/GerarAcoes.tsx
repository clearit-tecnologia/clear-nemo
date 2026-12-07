import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { LinhaEnviada, LinhaProposta, PropostaAcoes, ResultadoGeracao } from "../api/modelos";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { SeloPresumido } from "../componentes/Selos";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const ROTULO_ORIGEM_LINHA: Record<string, string> = {
  ia: "Sugestão da IA",
  regra_rn16: "Regra RN16 · jurídico",
  regra_rn19: "Regra RN19 · fornecedor do sistema",
};

function paraEnvio(l: LinhaProposta): LinhaEnviada {
  return {
    origem: l.origem,
    indice: l.indice,
    incluir: true,
    descricao: l.descricao,
    executor_area: l.executor_area,
    executor_nome: l.executor_nome,
    acompanhante: l.acompanhante,
    prazo: l.prazo,
    esforco: l.esforco as LinhaEnviada["esforco"],
  };
}

function LinhaPlano({
  proposta,
  linha,
  valor,
  mudar,
}: {
  proposta: PropostaAcoes;
  linha: LinhaProposta;
  valor: LinhaEnviada;
  mudar: (v: LinhaEnviada) => void;
}) {
  const b = useId();
  const n = linha.i + 1;
  const set = (k: keyof LinhaEnviada, v: string | boolean | null) => mudar({ ...valor, [k]: v } as LinhaEnviada);
  return (
    <fieldset className="cartao cartao--compacta linha-plano">
      <legend className="linha-plano__legenda">
        Ação {n} <span className="etiqueta">{ROTULO_ORIGEM_LINHA[linha.origem] ?? linha.origem}</span>
      </legend>
      <label className="opcao opcao--caixa">
        <input
          type="checkbox"
          checked={linha.obrigatoria ? true : valor.incluir}
          disabled={linha.obrigatoria}
          aria-describedby={linha.obrigatoria ? `${b}-obrig` : undefined}
          onChange={(e) => set("incluir", e.target.checked)}
        />
        Incluir no plano
      </label>
      {linha.obrigatoria ? (
        <p className="nota" id={`${b}-obrig`}>
          Obrigatória: {linha.motivo_obrigatoria ?? "regra do painel"}.
        </p>
      ) : null}
      <div className="campo">
        <label htmlFor={`${b}-desc`}>Descrição</label>
        <textarea id={`${b}-desc`} rows={2} value={valor.descricao ?? ""} onChange={(e) => set("descricao", e.target.value)} />
      </div>
      <div className="campos-linha">
        <div className="campo">
          <label htmlFor={`${b}-area`}>Área executora</label>
          <select id={`${b}-area`} value={valor.executor_area ?? ""} onChange={(e) => set("executor_area", e.target.value || null)}>
            <option value="">Escolha</option>
            {proposta.areas.map((o) => (
              <option key={o.valor} value={o.valor}>
                {o.rotulo}
              </option>
            ))}
          </select>
        </div>
        <div className="campo">
          <label htmlFor={`${b}-nome`}>Pessoa executora (opcional)</label>
          <input id={`${b}-nome`} type="text" value={valor.executor_nome ?? ""} onChange={(e) => set("executor_nome", e.target.value || null)} />
        </div>
        <div className="campo">
          <label htmlFor={`${b}-acomp`}>Acompanhante fiscal</label>
          <select id={`${b}-acomp`} value={valor.acompanhante ?? ""} onChange={(e) => set("acompanhante", e.target.value || null)}>
            <option value="">Escolha</option>
            {proposta.acompanhantes.map((o) => (
              <option key={o.valor} value={o.valor}>
                {o.rotulo}
              </option>
            ))}
          </select>
        </div>
        <div className="campo">
          <label htmlFor={`${b}-prazo`}>Prazo</label>
          <input id={`${b}-prazo`} type="date" value={valor.prazo ?? ""} onChange={(e) => set("prazo", e.target.value || null)} />
        </div>
        <div className="campo">
          <label htmlFor={`${b}-esforco`}>Esforço</label>
          <select id={`${b}-esforco`} value={valor.esforco ?? ""} onChange={(e) => set("esforco", e.target.value || null)}>
            {proposta.esforcos.map((o) => (
              <option key={o.valor} value={o.valor}>
                {o.rotulo}
              </option>
            ))}
          </select>
        </div>
      </div>
    </fieldset>
  );
}

function Formulario({ id, proposta }: { id: string; proposta: PropostaAcoes }) {
  const b = useId();
  const [linhas, setLinhas] = useState<LinhaEnviada[]>(() => proposta.linhas.map(paraEnvio));
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [enviando, setEnviando] = useState(false);
  const [feito, setFeito] = useState<ResultadoGeracao | null>(null);
  const refJust = useRef<HTMLTextAreaElement>(null);
  const refErros = useRef<HTMLDivElement>(null);
  const refFeito = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (feito) refFeito.current?.focus();
  }, [feito]);

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    const j = validarJustificativa(justificativa);
    if (j) {
      setErros({ justificativa: j });
      refJust.current?.focus();
      return;
    }
    setErros({});
    setEnviando(true);
    try {
      const enviadas = linhas.map((l, i) => (proposta.linhas[i]?.obrigatoria ? { ...l, incluir: true } : l));
      setFeito(await api.gerarAcoes(id, { justificativa: justificativa.trim(), linhas: enviadas }));
    } catch (x) {
      const campos = x instanceof ErroApi && x.status === 422 ? x.campos : { geral: x instanceof ErroApi ? x.message : "Não foi possível gerar o plano agora." };
      setErros(campos);
      if (campos.justificativa) refJust.current?.focus();
      else requestAnimationFrame(() => refErros.current?.focus());
    } finally {
      setEnviando(false);
    }
  }

  if (feito) {
    return (
      <div className="mensagem mensagem--sucesso" ref={refFeito} tabIndex={-1} role="status">
        <p>
          {feito.mensagem} {feito.acao_ids.length === 1 ? "1 ação criada." : `${feito.acao_ids.length} ações criadas.`}
        </p>
        <p>
          <LinkPainel href={feito.href}>Abrir o plano de ação</LinkPainel>
        </p>
      </div>
    );
  }

  const outros = Object.entries(erros).filter(([k]) => k !== "justificativa");
  return (
    <form className="formulario" onSubmit={enviar} noValidate aria-labelledby={`${b}-titulo`}>
      <h2 id={`${b}-titulo`}>Ações propostas</h2>
      {outros.length ? (
        <div className="mensagem mensagem--erro" role="alert" tabIndex={-1} ref={refErros}>
          <ul className="lista-simples">
            {outros.map(([k, v]) => (
              <li key={k}>{v}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="pilha-cartoes">
        {proposta.linhas.map((l, i) => (
          <LinhaPlano
            key={l.i}
            proposta={proposta}
            linha={l}
            valor={linhas[i]!}
            mudar={(v) => setLinhas((ls) => ls.map((x, j) => (j === i ? v : x)))}
          />
        ))}
      </div>
      <div className="secao">
        <CampoJustificativa
          id={`${b}-justificativa`}
          ref={refJust}
          valor={justificativa}
          aoMudar={setJustificativa}
          erro={erros.justificativa}
          dica="Diga por que este é o plano."
        />
        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : "Criar o plano de ação"}
        </button>
      </div>
    </form>
  );
}

export function GerarAcoes() {
  const { id = "" } = useParams();
  usarTituloDocumento("Gerar o plano de ação");
  const { recurso, recarregar } = usarRecurso((s) => api.propostaAcoes(id, s), `proposta|${id}`);
  const p = recurso.estado === "ok" ? recurso.dados : null;
  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to={`/revisao/${encodeURIComponent(id)}`}>Voltar ao diagnóstico</Link>
      </p>
      <div className="abertura">
        <h1 className="titulo-pagina abertura__titulo" tabIndex={-1}>
          Gerar o plano de ação
        </h1>
        {p ? (
          <p className="pagina__sub">
            <span className="trecho-fonte">{p.item_titulo}</span>
          </p>
        ) : null}
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando a proposta…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {p ? (
        <>
          <Formulario id={id} proposta={p} />
          {p.presumidos.length ? (
            <aside className="presumidos" aria-label="Valores presumidos">
              <ul>
                {p.presumidos.map((x) => (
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
