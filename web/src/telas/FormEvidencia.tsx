import { useId, useRef, useState, type FormEvent } from "react";
import { api, ErroApi } from "../api/api";
import type { DetalheAcao, ResultadoAcao } from "../api/modelos";

const MAX_DESCRICAO = 1000;

/**
 * Anexar evidência (arquivo ou link) em multipart/form-data. O CSRF vai no cabeçalho X-CSRF-Token
 * (o cliente da API cuida disso); o corpo leva só tipo, descrição e o arquivo ou a URL.
 */
export function FormEvidencia({
  detalhe,
  aoConcluir,
  aoRecarregar,
}: {
  detalhe: DetalheAcao;
  aoConcluir: (r: ResultadoAcao) => void;
  aoRecarregar: () => void;
}) {
  const b = useId();
  const { max_mb, aceita } = detalhe.limites;
  const [tipo, setTipo] = useState<"arquivo" | "link">("arquivo");
  const [descricao, setDescricao] = useState("");
  const [url, setUrl] = useState("");
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [versaoArquivo, setVersaoArquivo] = useState(0);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const refs = {
    arquivo: useRef<HTMLInputElement>(null),
    url: useRef<HTMLInputElement>(null),
    descricao: useRef<HTMLTextAreaElement>(null),
  };
  const mensagemLimite = `O arquivo passa do limite de ${max_mb} MB. Escolha um arquivo menor ou envie um link.`;

  function focar(e: Record<string, string>) {
    for (const k of ["arquivo", "url", "descricao"] as const) {
      if (e[k]) {
        refs[k].current?.focus();
        return;
      }
    }
  }

  function validar(): Record<string, string> {
    const e: Record<string, string> = {};
    if (tipo === "arquivo") {
      if (!arquivo) e.arquivo = "Escolha o arquivo da evidência.";
      else if (arquivo.size > max_mb * 1024 * 1024) e.arquivo = mensagemLimite;
      else {
        const ext = arquivo.name.split(".").pop()?.toLowerCase() ?? "";
        if (aceita.length && !aceita.includes(ext)) e.arquivo = `Tipo de arquivo não aceito. Use: ${aceita.join(", ")}.`;
      }
    } else if (!/^https:\/\/\S+$/i.test(url.trim())) e.url = "Informe um link que comece com https://.";
    if (!descricao.trim()) e.descricao = "Diga o que a evidência comprova.";
    else if (descricao.length > MAX_DESCRICAO) e.descricao = "Use no máximo 1.000 caracteres.";
    return e;
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito(false);
    const e = validar();
    setErros(e);
    if (Object.keys(e).length) {
      focar(e);
      return;
    }
    const corpo = new FormData();
    corpo.append("tipo", tipo);
    corpo.append("descricao", descricao.trim());
    if (tipo === "arquivo" && arquivo) corpo.append("arquivo", arquivo, arquivo.name);
    else corpo.append("url", url.trim());
    setEnviando(true);
    try {
      const r = await api.anexarEvidencia(detalhe.acao.id, corpo);
      setDescricao("");
      setUrl("");
      setArquivo(null);
      setVersaoArquivo((v) => v + 1);
      aoConcluir(r);
    } catch (x) {
      if (x instanceof ErroApi && x.status === 413) {
        const m = { arquivo: mensagemLimite };
        setErros(m);
        focar(m);
      } else if (x instanceof ErroApi && x.status === 409) setConflito(true);
      else if (x instanceof ErroApi && x.status === 422) {
        setErros(x.campos);
        focar(x.campos);
      } else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível anexar agora." });
    } finally {
      setEnviando(false);
    }
  }

  const chaveGeral = Object.keys(erros).find((k) => !["arquivo", "url", "descricao"].includes(k));
  const descr = (id: string, erro?: string, comDica = false) =>
    [comDica ? `${id}-dica` : null, erro ? `${id}-erro` : null].filter(Boolean).join(" ") || undefined;

  return (
    <section className="painel-acao" aria-labelledby={`${b}-titulo`}>
      <h3 id={`${b}-titulo`}>Anexar evidência</h3>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>A ação mudou desde que você a abriu. Recarregue antes de anexar.</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar a ação
          </button>
        </div>
      ) : null}
      {chaveGeral ? (
        <p className="mensagem mensagem--erro" role="alert">
          {erros[chaveGeral]}
        </p>
      ) : null}
      <form className="formulario" onSubmit={enviar} noValidate>
        <fieldset className="campo">
          <legend>Tipo</legend>
          <div className="opcoes">
            {(
              [
                ["arquivo", "Arquivo"],
                ["link", "Link"],
              ] as const
            ).map(([v, r]) => (
              <label key={v} className="opcao">
                <input type="radio" name={`${b}-tipo`} value={v} checked={tipo === v} onChange={() => setTipo(v)} />
                {r}
              </label>
            ))}
          </div>
        </fieldset>

        {tipo === "arquivo" ? (
          <div className="campo">
            <label htmlFor={`${b}-arquivo`}>Arquivo</label>
            <p className="campo__dica" id={`${b}-arquivo-dica`}>
              Até {max_mb} MB. Tipos aceitos: {aceita.join(", ")}.
            </p>
            <input
              key={versaoArquivo}
              id={`${b}-arquivo`}
              ref={refs.arquivo}
              type="file"
              accept={aceita.map((x) => `.${x}`).join(",")}
              onChange={(e) => setArquivo(e.target.files?.[0] ?? null)}
              aria-invalid={erros.arquivo ? true : undefined}
              aria-describedby={descr(`${b}-arquivo`, erros.arquivo, true)}
            />
            {erros.arquivo ? (
              <p className="campo__erro" id={`${b}-arquivo-erro`}>
                {erros.arquivo}
              </p>
            ) : null}
          </div>
        ) : (
          <div className="campo">
            <label htmlFor={`${b}-url`}>Link</label>
            <p className="campo__dica" id={`${b}-url-dica`}>
              Endereço completo, começando com https://.
            </p>
            <input
              id={`${b}-url`}
              ref={refs.url}
              type="url"
              inputMode="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              aria-invalid={erros.url ? true : undefined}
              aria-describedby={descr(`${b}-url`, erros.url, true)}
            />
            {erros.url ? (
              <p className="campo__erro" id={`${b}-url-erro`}>
                {erros.url}
              </p>
            ) : null}
          </div>
        )}

        <div className="campo">
          <label htmlFor={`${b}-descricao`}>O que a evidência comprova</label>
          <textarea
            id={`${b}-descricao`}
            ref={refs.descricao}
            rows={3}
            maxLength={MAX_DESCRICAO}
            value={descricao}
            onChange={(e) => setDescricao(e.target.value)}
            aria-invalid={erros.descricao ? true : undefined}
            aria-describedby={descr(`${b}-descricao`, erros.descricao)}
          />
          {erros.descricao ? (
            <p className="campo__erro" id={`${b}-descricao-erro`}>
              {erros.descricao}
            </p>
          ) : null}
        </div>
        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : "Anexar"}
        </button>
      </form>
    </section>
  );
}
