import { useId, useRef, useState, type FormEvent } from "react";
import { api, ErroApi } from "../api/api";
import type { DetalheRevisao, ResultadoRevisao } from "../api/modelos";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";

const MAX_TEXTO = 5000;

/** Ajustar = nova versão humana do diagnóstico (como afeta + contornos) e decisão `ajustado`. */
export function FormAjustarRevisao({
  revisao,
  aoConcluir,
  aoRecarregar,
}: {
  revisao: DetalheRevisao;
  aoConcluir: (r: ResultadoRevisao) => void;
  aoRecarregar: () => void;
}) {
  const base = useId();
  const [comoAfeta, setComoAfeta] = useState(revisao.diag.como_afeta);
  const [contornos, setContornos] = useState(revisao.diag.contornos.map((c) => c.alternativa).join("\n"));
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const refAfeta = useRef<HTMLTextAreaElement>(null);
  const refContornos = useRef<HTMLTextAreaElement>(null);
  const refJust = useRef<HTMLTextAreaElement>(null);

  function focar(e: Record<string, string>) {
    if (e.como_afeta) refAfeta.current?.focus();
    else if (e.como_contornar) refContornos.current?.focus();
    else if (e.justificativa) refJust.current?.focus();
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito(false);
    const e: Record<string, string> = {};
    if (!comoAfeta.trim()) e.como_afeta = "Descreva como a norma afeta a ClearIT.";
    else if (comoAfeta.length > MAX_TEXTO) e.como_afeta = "Use no máximo 5.000 caracteres.";
    if (contornos.length > MAX_TEXTO) e.como_contornar = "Use no máximo 5.000 caracteres.";
    const j = validarJustificativa(justificativa);
    if (j) e.justificativa = j;
    setErros(e);
    if (Object.keys(e).length) {
      focar(e);
      return;
    }
    setEnviando(true);
    try {
      aoConcluir(
        await api.ajustar(revisao.diag.id, {
          como_afeta: comoAfeta.trim(),
          como_contornar: contornos.trim(),
          justificativa: justificativa.trim(),
          numero_base: revisao.numero_base,
        }),
      );
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) setConflito(true);
      else if (x instanceof ErroApi && x.status === 422) {
        setErros(x.campos);
        focar(x.campos);
      } else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível ajustar agora." });
    } finally {
      setEnviando(false);
    }
  }

  const chaveGeral = Object.keys(erros).find((k) => !["como_afeta", "como_contornar", "justificativa"].includes(k));
  const campoTexto = (id: string, rotulo: string, dica: string, valor: string, mudar: (v: string) => void, erro: string | undefined, ref: React.Ref<HTMLTextAreaElement>) => (
    <div className="campo">
      <label htmlFor={id}>{rotulo}</label>
      <p className="campo__dica" id={`${id}-dica`}>
        {dica}
      </p>
      <textarea
        id={id}
        ref={ref}
        rows={5}
        maxLength={MAX_TEXTO}
        value={valor}
        onChange={(e) => mudar(e.target.value)}
        aria-invalid={erro ? true : undefined}
        aria-describedby={`${id}-dica${erro ? ` ${id}-erro` : ""}`}
      />
      {erro ? (
        <p className="campo__erro" id={`${id}-erro`}>
          {erro}
        </p>
      ) : null}
    </div>
  );

  return (
    <section className="painel-acao" aria-labelledby={`${base}-titulo`}>
      <h3 id={`${base}-titulo`}>Ajustar o diagnóstico</h3>
      <p className="nota">O ajuste cria uma nova versão, feita por você, e registra a decisão “ajustado”.</p>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>O diagnóstico mudou desde que você o abriu. Recarregue antes de ajustar.</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar o diagnóstico
          </button>
        </div>
      ) : null}
      {chaveGeral ? (
        <p className="mensagem mensagem--erro" role="alert">
          {erros[chaveGeral]}
        </p>
      ) : null}
      <form className="formulario" onSubmit={enviar} noValidate>
        {campoTexto(`${base}-afeta`, "Como afeta", "Até 5.000 caracteres, sem valores monetários.", comoAfeta, setComoAfeta, erros.como_afeta, refAfeta)}
        {campoTexto(`${base}-contornos`, "Como contornar", "Uma alternativa por linha (até 5.000 caracteres no total).", contornos, setContornos, erros.como_contornar, refContornos)}
        <CampoJustificativa
          id={`${base}-justificativa`}
          ref={refJust}
          valor={justificativa}
          aoMudar={setJustificativa}
          erro={erros.justificativa}
          dica="Diga o que mudou e por quê."
        />
        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : "Salvar ajuste"}
        </button>
      </form>
    </section>
  );
}
