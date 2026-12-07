import { useId, useRef, useState, type FormEvent } from "react";
import { api, ErroApi } from "../api/api";
import type { ResultadoDecisao } from "../api/modelos";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";

type Props = {
  itemId: string;
  /** `avaliacao_id` exibido (controle de conflito). */
  avaliacaoId: string;
  aoConcluir: (r: ResultadoDecisao) => void;
  aoRecarregar: () => void;
};

/** Confirmar o descarte de um item sinalizado (permissão `reclassificar`). */
export function FormConfirmarDescarte({ itemId, avaliacaoId, aoConcluir, aoRecarregar }: Props) {
  const base = useId();
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const refJust = useRef<HTMLTextAreaElement>(null);

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito(false);
    const j = validarJustificativa(justificativa);
    if (j) {
      setErros({ justificativa: j });
      refJust.current?.focus();
      return;
    }
    setErros({});
    setEnviando(true);
    try {
      aoConcluir(await api.confirmarDescarte(itemId, { avaliacao_id: avaliacaoId, justificativa: justificativa.trim() }));
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) setConflito(true);
      else if (x instanceof ErroApi && x.status === 422) {
        setErros(x.campos);
        if (x.campos.justificativa) refJust.current?.focus();
      } else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível confirmar agora." });
    } finally {
      setEnviando(false);
    }
  }

  const chaveGeral = Object.keys(erros).find((k) => k !== "justificativa");

  return (
    <section className="painel-acao" aria-labelledby={`${base}-titulo`}>
      <h3 id={`${base}-titulo`}>Confirmar o descarte</h3>
      <p className="nota">O item continua descartado e não volta a ser sinalizado, a menos que a data mude.</p>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>O item mudou desde que você o abriu. Recarregue a lista antes de decidir.</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar a lista
          </button>
        </div>
      ) : null}
      {chaveGeral ? (
        <p className="mensagem mensagem--erro" role="alert">
          {erros[chaveGeral]}
        </p>
      ) : null}
      <form className="formulario" onSubmit={enviar} noValidate>
        <CampoJustificativa
          id={`${base}-justificativa`}
          ref={refJust}
          valor={justificativa}
          aoMudar={setJustificativa}
          erro={erros.justificativa}
          dica="Diga por que o descarte se mantém."
        />
        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : "Confirmar descarte"}
        </button>
      </form>
    </section>
  );
}
