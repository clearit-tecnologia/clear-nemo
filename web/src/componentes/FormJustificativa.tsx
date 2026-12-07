import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ErroApi } from "../api/api";
import { CampoJustificativa, validarJustificativa } from "./CampoJustificativa";

type Props<T> = {
  titulo: string;
  nota?: ReactNode;
  rotuloBotao: string;
  dica?: string;
  /** Envia a justificativa (já validada e sem espaços nas pontas). */
  enviar: (justificativa: string) => Promise<T>;
  aoConcluir: (r: T) => void;
  aoRecarregar: () => void;
  textoConflito?: string;
  rotuloRecarregar?: string;
};

/** Decisão com justificativa obrigatória (10–1.000): erros por campo, 409 com "recarregar", foco no erro. */
export function FormJustificativa<T>({
  titulo,
  nota,
  rotuloBotao,
  dica,
  enviar,
  aoConcluir,
  aoRecarregar,
  textoConflito = "O registro mudou desde que você o abriu. Recarregue antes de decidir.",
  rotuloRecarregar = "Recarregar",
}: Props<T>) {
  const base = useId();
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);

  async function aoEnviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito(false);
    const j = validarJustificativa(justificativa);
    if (j) {
      setErros({ justificativa: j });
      ref.current?.focus();
      return;
    }
    setErros({});
    setEnviando(true);
    try {
      aoConcluir(await enviar(justificativa.trim()));
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) setConflito(true);
      else if (x instanceof ErroApi && x.status === 422) {
        setErros(x.campos);
        if (x.campos.justificativa) ref.current?.focus();
      } else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível concluir agora." });
    } finally {
      setEnviando(false);
    }
  }

  const chaveGeral = Object.keys(erros).find((k) => k !== "justificativa");

  return (
    <section className="painel-acao" aria-labelledby={`${base}-titulo`}>
      <h3 id={`${base}-titulo`}>{titulo}</h3>
      {nota ? <p className="nota">{nota}</p> : null}
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>{textoConflito}</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            {rotuloRecarregar}
          </button>
        </div>
      ) : null}
      {chaveGeral ? (
        <p className="mensagem mensagem--erro" role="alert">
          {erros[chaveGeral]}
        </p>
      ) : null}
      <form className="formulario" onSubmit={aoEnviar} noValidate>
        <CampoJustificativa
          id={`${base}-justificativa`}
          ref={ref}
          valor={justificativa}
          aoMudar={setJustificativa}
          erro={erros.justificativa}
          dica={dica}
        />
        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : rotuloBotao}
        </button>
      </form>
    </section>
  );
}
