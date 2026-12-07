import { useRef, useState, type FormEvent } from "react";
import { api, ErroApi } from "../api/api";
import type { DetalheItem, Relevancia } from "../api/modelos";
import { ROTULO_RELEVANCIA } from "../util/formato";

const OPCOES: Relevancia[] = ["alta", "media", "baixa", "nao_se_aplica"];
const MIN = 10;
const MAX = 1000;

type Props = {
  detalhe: DetalheItem;
  aoAtualizar: (novo: DetalheItem) => void;
  aoRecarregar: () => void;
};

/** Reclassificação manual (permissão `reclassificar`): justificativa obrigatória; 409 pede para recarregar. */
export function FormReclassificar({ detalhe, aoAtualizar, aoRecarregar }: Props) {
  const [relevancia, setRelevancia] = useState<Relevancia | "">("");
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState(false);
  const [mensagem, setMensagem] = useState("");
  const [enviando, setEnviando] = useState(false);
  const refJust = useRef<HTMLTextAreaElement>(null);
  const refRel = useRef<HTMLInputElement>(null);
  const atual = detalhe.avaliacao.relevancia_final;

  function validar(): Record<string, string> {
    const e: Record<string, string> = {};
    if (!relevancia) e.relevancia = "Escolha a nova relevância.";
    const t = justificativa.trim();
    if (!t) e.justificativa = "A justificativa é obrigatória.";
    else if (t.length < MIN) e.justificativa = `A justificativa precisa de pelo menos ${MIN} caracteres.`;
    else if (t.length > MAX) e.justificativa = `A justificativa pode ter no máximo ${MAX.toLocaleString("pt-BR")} caracteres.`;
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
      const r = await api.reclassificar(detalhe.item.item_id, {
        relevancia: relevancia as Relevancia,
        justificativa: justificativa.trim(),
        numero_base: detalhe.avaliacao.numero,
      });
      setMensagem(r.mensagem);
      setJustificativa("");
      setRelevancia("");
      if (r.item) aoAtualizar(r.item);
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
    <section className="secao secao--cartao" aria-labelledby="reclassificar-titulo">
      <h2 id="reclassificar-titulo">Reclassificar</h2>
      <p className="nota">
        Relevância atual: <strong>{ROTULO_RELEVANCIA[atual]}</strong> (avaliação nº {detalhe.avaliacao.numero}). A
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
          aria-describedby={erros.relevancia ? "erro-relevancia" : undefined}
          aria-invalid={erros.relevancia ? true : undefined}
        >
          <legend>Nova relevância</legend>
          <div className="opcoes">
            {OPCOES.map((o, i) => (
              <label key={o} className="opcao">
                <input
                  ref={i === 0 ? refRel : undefined}
                  type="radio"
                  name="relevancia"
                  value={o}
                  checked={relevancia === o}
                  onChange={() => setRelevancia(o)}
                />
                {ROTULO_RELEVANCIA[o]}
                {o === atual ? <span className="opcao__atual"> (atual)</span> : null}
              </label>
            ))}
          </div>
          {erros.relevancia ? (
            <p className="campo__erro" id="erro-relevancia">
              {erros.relevancia}
            </p>
          ) : null}
        </fieldset>

        <div className="campo">
          <label htmlFor="justificativa">Justificativa</label>
          <p className="campo__dica" id="dica-justificativa">
            Obrigatória, de {MIN} a {MAX.toLocaleString("pt-BR")} caracteres. Diga por que a relevância muda.
          </p>
          <textarea
            id="justificativa"
            ref={refJust}
            name="justificativa"
            rows={4}
            maxLength={MAX}
            required
            aria-required="true"
            value={justificativa}
            onChange={(e) => setJustificativa(e.target.value)}
            aria-invalid={erros.justificativa ? true : undefined}
            aria-describedby={`dica-justificativa${erros.justificativa ? " erro-justificativa" : ""}`}
          />
          {erros.justificativa ? (
            <p className="campo__erro" id="erro-justificativa">
              {erros.justificativa}
            </p>
          ) : null}
        </div>

        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : "Reclassificar"}
        </button>
      </form>
    </section>
  );
}
