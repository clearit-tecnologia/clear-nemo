import { useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { PainelReferencias } from "../api/modelos";
import { descritoPor, ErroCampo, ErrosGerais, usarFocoNoErro } from "../componentes/Campo";
import { JUSTIFICATIVA_MAX, JUSTIFICATIVA_MIN } from "../componentes/CampoJustificativa";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { destino } from "../util/rotas";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const CAMPOS = ["tabela", "arquivo", "justificativa"];

/** `/referencias/enviar` (spec 003 §5.3; CA003-08 a 11): envia o CSV como proposta de carga (multipart). */
export function ReferenciaEnviar() {
  usarTituloDocumento("Enviar carga de tabela de referência");
  const { recurso, recarregar } = usarRecurso((s) => api.referencias(s), "referencias");
  const r = recurso.estado === "ok" ? recurso.dados : null;

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/referencias">Voltar às referências</Link>
      </p>
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          Enviar carga de tabela de referência
        </h1>
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {r && !r.pode_upload ? (
        <div className="estado estado--erro" role="alert">
          <p className="estado__titulo">Sem permissão</p>
          <p>O envio de cargas é restrito às administradoras.</p>
        </div>
      ) : null}
      {r && r.pode_upload ? <Formulario r={r} /> : null}
    </div>
  );
}

function Formulario({ r }: { r: PainelReferencias }) {
  const b = useId();
  const navegar = useNavigate();
  const [tabela, setTabela] = useState("");
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [observacao, setObservacao] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [enviando, setEnviando] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  usarFocoNoErro(form, erros);
  const limite = `O arquivo passa do limite de ${r.max_mb} MB. Divida a carga ou reduza o arquivo.`;

  function validar(): Record<string, string> {
    const e: Record<string, string> = {};
    if (!tabela) e.tabela = "Escolha a tabela da carga.";
    if (!arquivo) e.arquivo = "Escolha o arquivo CSV.";
    else if (!arquivo.name.toLowerCase().endsWith(".csv")) e.arquivo = "Envie um arquivo .csv.";
    else if (arquivo.size === 0) e.arquivo = "O arquivo está vazio.";
    else if (arquivo.size > r.max_mb * 1024 * 1024) e.arquivo = limite;
    const obs = observacao.trim();
    // Opcional; se preenchida, segue a mesma regra das justificativas (10 a 1.000 caracteres).
    if (obs && obs.length < JUSTIFICATIVA_MIN)
      e.justificativa = `A observação precisa de pelo menos ${JUSTIFICATIVA_MIN} caracteres, ou deixe em branco.`;
    else if (obs.length > JUSTIFICATIVA_MAX)
      e.justificativa = `A observação pode ter no máximo ${JUSTIFICATIVA_MAX.toLocaleString("pt-BR")} caracteres.`;
    return e;
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    const e = validar();
    setErros(e);
    if (Object.keys(e).length || !arquivo) return;
    const corpo = new FormData();
    corpo.append("tabela", tabela);
    corpo.append("arquivo", arquivo, arquivo.name);
    if (observacao.trim()) corpo.append("justificativa", observacao.trim());
    setEnviando(true);
    try {
      const res = await api.enviarCarga(corpo);
      const d = destino(res.carga.carga.href);
      navegar(d.tipo === "spa" ? d.para : `/referencias/cargas/${res.carga.carga.id}`, { state: { mensagem: res.mensagem } });
    } catch (x) {
      if (x instanceof ErroApi && x.status === 413) setErros({ arquivo: limite });
      else if (x instanceof ErroApi && x.status === 422) setErros(x.campos);
      else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível enviar a carga agora." });
      setEnviando(false);
    }
  }

  return (
    <>
      <div className="mensagem mensagem--aviso">
        <p>
          <strong>Como funciona:</strong> o arquivo vira uma <strong>proposta de carga</strong>. Ele é validado linha a linha
          (cabeçalho, CNPJ, valores permitidos) e só passa a valer depois de aprovado por uma administradora.
        </p>
        <p>Cabeçalhos esperados:</p>
        <ul>
          {r.tabelas.map((t) => (
            <li key={t.codigo}>
              {t.rotulo}: <code>{t.cabecalhos}</code>
            </li>
          ))}
        </ul>
      </div>
      <ErrosGerais erros={erros} campos={(k) => CAMPOS.includes(k)} />
      <form ref={form} className="formulario formulario-003 cartao" onSubmit={enviar} noValidate>
        <div className="campo">
          <label htmlFor={`${b}-tabela`}>Tabela</label>
          <select
            id={`${b}-tabela`}
            value={tabela}
            required
            onChange={(e) => setTabela(e.target.value)}
            aria-invalid={erros.tabela ? true : undefined}
            aria-describedby={descritoPor(`${b}-tabela`, erros.tabela)}
          >
            <option value="">Selecione</option>
            {r.tabelas.map((t) => (
              <option key={t.codigo} value={t.codigo}>
                {t.rotulo}
              </option>
            ))}
          </select>
          <ErroCampo id={`${b}-tabela`} erro={erros.tabela} />
        </div>
        <div className="campo">
          <label htmlFor={`${b}-arquivo`}>Arquivo CSV</label>
          <p className="campo__dica" id={`${b}-arquivo-dica`}>
            Somente .csv, até {r.max_mb} MB. Use dados fictícios na demonstração.
          </p>
          <input
            id={`${b}-arquivo`}
            type="file"
            accept=".csv,text/csv"
            required
            onChange={(e) => setArquivo(e.target.files?.[0] ?? null)}
            aria-invalid={erros.arquivo ? true : undefined}
            aria-describedby={descritoPor(`${b}-arquivo`, erros.arquivo, true)}
          />
          <ErroCampo id={`${b}-arquivo`} erro={erros.arquivo} />
        </div>
        <div className="campo">
          <label htmlFor={`${b}-observacao`}>Observação (opcional)</label>
          <p className="campo__dica" id={`${b}-observacao-dica`}>
            Se preencher, use de {JUSTIFICATIVA_MIN} a {JUSTIFICATIVA_MAX.toLocaleString("pt-BR")} caracteres.
          </p>
          <textarea
            id={`${b}-observacao`}
            rows={3}
            maxLength={JUSTIFICATIVA_MAX}
            value={observacao}
            onChange={(e) => setObservacao(e.target.value)}
            aria-invalid={erros.justificativa ? true : undefined}
            aria-describedby={descritoPor(`${b}-observacao`, erros.justificativa, true)}
          />
          <ErroCampo id={`${b}-observacao`} erro={erros.justificativa} />
        </div>
        <button type="submit" className="botao botao--primario" disabled={enviando}>
          {enviando ? "Enviando…" : "Enviar para validação"}
        </button>
      </form>
    </>
  );
}
