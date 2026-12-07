import { useId, useRef, useState, type FormEvent } from "react";
import { api, ErroApi } from "../api/api";
import type { Relevancia, ResultadoDecisao } from "../api/modelos";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";
import { ROTULO_RELEVANCIA } from "../util/formato";

const OPCOES: Relevancia[] = ["alta", "media", "baixa", "nao_se_aplica"];

type Props = {
  itemId: string;
  /** `avaliacao.numero` exibido (controle de conflito). */
  numeroBase: number;
  relevanciaAtual: Relevancia;
  aoConcluir: (r: ResultadoDecisao) => void;
  aoRecarregar: () => void;
  /** No Detalhe é uma seção (h2); no Descartados vem dentro do cartão (h3). */
  nivelTitulo?: 2 | 3;
};

/** Reclassificação manual (permissão `reclassificar`): justificativa obrigatória; 409 pede para recarregar. */
export function FormReclassificar({ itemId, numeroBase, relevanciaAtual, aoConcluir, aoRecarregar, nivelTitulo = 2 }: Props) {
  const base = useId();
  const [relevancia, setRelevancia] = useState<Relevancia | "">("");
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState(false);
  const [mensagem, setMensagem] = useState("");
  const [enviando, setEnviando] = useState(false);
  const refJust = useRef<HTMLTextAreaElement>(null);
  const refRel = useRef<HTMLInputElement>(null);
  const Titulo = nivelTitulo === 3 ? "h3" : "h2";

  function validar(): Record<string, string> {
    const e: Record<string, string> = {};
    if (!relevancia) e.relevancia = "Escolha a nova relevância.";
    const j = validarJustificativa(justificativa);
    if (j) e.justificativa = j;
    return e;
  }

  function focarPrimeiroErro(e: Record<string, string>) {
    if (e.relevancia) refRel.current?.focus();
    else if (e.justificativa) refJust.current?.focus();
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setMensagem("");
    setConflito(false);
    const e = validar();
    setErros(e);
    if (Object.keys(e).length) {
      focarPrimeiroErro(e);
      return;
    }
    setEnviando(true);
    try {
      const r = await api.reclassificar(itemId, {
        relevancia: relevancia as Relevancia,
        justificativa: justificativa.trim(),
        numero_base: numeroBase,
      });
      setMensagem(r.mensagem);
      setJustificativa("");
      setRelevancia("");
      aoConcluir(r);
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) setConflito(true);
      else if (x instanceof ErroApi && x.status === 422) {
        setErros(x.campos);
        focarPrimeiroErro(x.campos);
      } else if (x instanceof ErroApi) setErros({ geral: x.message });
      else setErros({ geral: "Não foi possível reclassificar agora." });
    } finally {
      setEnviando(false);
    }
  }

  // `geral` (ou um campo sem controle na tela, como `numero_base`) aparece no topo do formulário.
  const chaveGeral = Object.keys(erros).find((k) => k !== "relevancia" && k !== "justificativa");
  const erroGeral = chaveGeral ? erros[chaveGeral] : "";

  return (
    <section className={nivelTitulo === 2 ? "secao secao--cartao" : "painel-acao"} aria-labelledby={`${base}-titulo`}>
      <Titulo id={`${base}-titulo`}>Reclassificar</Titulo>
      <p className="nota">
        Relevância atual: <strong>{ROTULO_RELEVANCIA[relevanciaAtual]}</strong> (avaliação nº {numeroBase}). A
        reclassificação fica registrada com o seu nome e a justificativa.
      </p>

      <div aria-live="polite" className="formulario__retorno">
        {mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}
      </div>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>O item mudou desde que você o abriu. Recarregue para ver a versão atual antes de reclassificar.</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar o item
          </button>
        </div>
      ) : null}
      {erroGeral ? (
        <p className="mensagem mensagem--erro" role="alert">
          {erroGeral}
        </p>
      ) : null}

      <form className="formulario" onSubmit={enviar} noValidate>
        <fieldset
          className="campo"
          aria-describedby={erros.relevancia ? `${base}-erro-relevancia` : undefined}
          aria-invalid={erros.relevancia ? true : undefined}
        >
          <legend>Nova relevância</legend>
          <div className="opcoes">
            {OPCOES.map((o, i) => (
              <label key={o} className="opcao">
                <input
                  ref={i === 0 ? refRel : undefined}
                  type="radio"
                  name={`${base}-relevancia`}
                  value={o}
                  checked={relevancia === o}
                  onChange={() => setRelevancia(o)}
                />
                {ROTULO_RELEVANCIA[o]}
                {o === relevanciaAtual ? <span className="opcao__atual"> (atual)</span> : null}
              </label>
            ))}
          </div>
          {erros.relevancia ? (
            <p className="campo__erro" id={`${base}-erro-relevancia`}>
              {erros.relevancia}
            </p>
          ) : null}
        </fieldset>

        <CampoJustificativa
          id={`${base}-justificativa`}
          ref={refJust}
          valor={justificativa}
          aoMudar={setJustificativa}
          erro={erros.justificativa}
          dica="Diga por que a relevância muda."
        />

        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : "Reclassificar"}
        </button>
      </form>
    </section>
  );
}
