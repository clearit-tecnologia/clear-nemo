import { useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { EditarSecaoPerfil, PaginaPerfil } from "../api/modelos";
import { descritoPor, ErroCampo, ErrosGerais, usarFocoNoErro } from "../componentes/Campo";
import { CampoJustificativa, validarJustificativa } from "../componentes/CampoJustificativa";
import { PRESUMIDO_EXCLUSOES, PRESUMIDO_PERFIL } from "../componentes/DocumentoPerfil";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { SeloSePresumido } from "../componentes/Presumidos";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const TITULOS: Record<string, string> = {
  temas: "Editar temas",
  exclusoes: "Editar lista de exclusão",
  trilha_zona_franca: "Editar termos da trilha Zona Franca",
};
/** Limite do textarea da tela antiga (por lista) e do código de exclusão nova (como na API). */
const LIMITE_LISTA = 10_000;
const LIMITE_CODIGO = 60;
const CODIGO_VALIDO = /^[a-z0-9_]+$/;

type Tema = { codigo: string; nome: string; ativo: boolean; texto: string };
type Exclusao = { chave: string; codigo: string; nome: string; texto: string; nova: boolean; remover: boolean };

/** Um item por linha, sem vazios (a mesma regra do servidor). */
function linhas(texto: string): string[] {
  return texto
    .split(/\r?\n/)
    .map((x) => x.trim())
    .filter(Boolean);
}

function validarLista(texto: string, obrigatoria: boolean): string | undefined {
  if (obrigatoria && !linhas(texto).length) return "Informe ao menos uma linha.";
  const total = linhas(texto).reduce((n, x) => n + x.length, 0);
  if (total > LIMITE_LISTA) return `O campo tem ${total.toLocaleString("pt-BR")} caracteres; o limite é ${LIMITE_LISTA.toLocaleString("pt-BR")}.`;
  return undefined;
}

/** `/perfil/editar/:secao` (spec 003 §5.1; CA003-03, CA003-04, CA003-16): salva a versão N+1 com a seção. */
export function PerfilEditar() {
  const { secao = "" } = useParams();
  const titulo = TITULOS[secao] ?? "Editar Perfil Fiscal";
  usarTituloDocumento(titulo);
  const { recurso, recarregar } = usarRecurso((s) => api.perfil(s), "perfil");
  const p = recurso.estado === "ok" ? recurso.dados : null;

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/perfil">Voltar ao Perfil Fiscal</Link>
      </p>
      <div className="pagina__cabeca">
        <h1 className="titulo-pagina" tabIndex={-1}>
          {titulo}
        </h1>
      </div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando o Perfil Fiscal…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}
      {p && !p.secoes_editaveis.includes(secao) ? (
        <div className="estado estado--erro" role="alert">
          <p className="estado__titulo">Seção não editável</p>
          <p>Só temas, lista de exclusão e trilha Zona Franca são editados por aqui; empresa e operações são só leitura.</p>
        </div>
      ) : null}
      {p && p.secoes_editaveis.includes(secao) && !p.pode_editar ? (
        <div className="estado estado--erro" role="alert">
          <p className="estado__titulo">Sem permissão</p>
          <p>O seu perfil pode consultar o Perfil Fiscal, mas não editá-lo.</p>
        </div>
      ) : null}
      {p && p.pode_editar && p.secoes_editaveis.includes(secao) ? (
        <Formulario key={`${secao}|${p.vigente?.numero ?? 0}`} secao={secao} pagina={p} aoRecarregar={recarregar} />
      ) : null}
    </div>
  );
}

function Formulario({ secao, pagina, aoRecarregar }: { secao: string; pagina: PaginaPerfil; aoRecarregar: () => void }) {
  const b = useId();
  const navegar = useNavigate();
  const doc = pagina.documento;
  const numeroBase = pagina.vigente?.numero ?? 0;
  const [temas, setTemas] = useState<Tema[]>(() =>
    doc.temas.map((t) => ({ codigo: t.codigo, nome: t.nome, ativo: t.ativo, texto: t.palavras_chave.join("\n") })),
  );
  const [exclusoes, setExclusoes] = useState<Exclusao[]>(() =>
    doc.exclusoes.map((x) => ({ chave: x.codigo, codigo: x.codigo, nome: x.nome, texto: x.palavras_chave.join("\n"), nova: false, remover: false })),
  );
  const [termos, setTermos] = useState(() => doc.trilha_zona_franca.termos.join("\n"));
  const [justificativa, setJustificativa] = useState("");
  const [erros, setErros] = useState<Record<string, string>>({});
  const [conflito, setConflito] = useState("");
  const [enviando, setEnviando] = useState(false);
  const novas = useRef(0);
  const form = useRef<HTMLFormElement>(null);
  usarFocoNoErro(form, erros);

  const mudarTema = (i: number, t: Partial<Tema>) => setTemas((l) => l.map((x, j) => (j === i ? { ...x, ...t } : x)));
  const mudarExclusao = (chave: string, x: Partial<Exclusao>) =>
    setExclusoes((l) => l.map((e) => (e.chave === chave ? { ...e, ...x } : e)));
  function adicionarExclusao() {
    novas.current += 1;
    const chave = `nova-${novas.current}`;
    setExclusoes((l) => [...l, { chave, codigo: "", nome: "", texto: "", nova: true, remover: false }]);
    // Foco no código da exclusão nova, depois de renderizada.
    setTimeout(() => document.getElementById(`${b}-${chave}-codigo`)?.focus(), 0);
  }

  /** Validação local (as mesmas regras do servidor) e as chaves de campo da tela. */
  function validar(): Record<string, string> {
    const e: Record<string, string> = {};
    if (secao === "temas") {
      temas.forEach((t) => {
        const m = validarLista(t.texto, true);
        if (m) e[`temas.${t.codigo}.palavras_chave`] = m;
      });
    } else if (secao === "exclusoes") {
      const usados = new Set<string>();
      for (const x of exclusoes) {
        if (x.remover) continue;
        const codigo = x.codigo.trim();
        if (x.nova) {
          if (!codigo) e[`exclusoes.${x.chave}.codigo`] = "Informe o código.";
          else if (codigo.length > LIMITE_CODIGO) e[`exclusoes.${x.chave}.codigo`] = `Use no máximo ${LIMITE_CODIGO} caracteres.`;
          else if (!CODIGO_VALIDO.test(codigo)) e[`exclusoes.${x.chave}.codigo`] = "Use só letras minúsculas, dígitos e _.";
          else if (usados.has(codigo)) e[`exclusoes.${x.chave}.codigo`] = "Código repetido.";
        }
        usados.add(codigo);
        if (!x.nome.trim()) e[`exclusoes.${x.chave}.nome`] = "Informe o nome.";
        const m = validarLista(x.texto, true);
        if (m) e[`exclusoes.${x.chave}.palavras_chave`] = m;
      }
    } else {
      const m = validarLista(termos, true);
      if (m) e.termos = m;
    }
    const j = validarJustificativa(justificativa, 1);
    if (j) e.justificativa = j;
    return e;
  }

  /** Corpo da API e, para as exclusões, a chave da linha da tela de cada índice enviado. */
  function montar(): { corpo: EditarSecaoPerfil; chavesExclusao: string[] } {
    const corpo: EditarSecaoPerfil = { numero_base: numeroBase, justificativa: justificativa.trim() };
    const chavesExclusao: string[] = [];
    if (secao === "temas") corpo.temas = temas.map((t) => ({ codigo: t.codigo, ativo: t.ativo, palavras_chave: linhas(t.texto) }));
    else if (secao === "exclusoes") {
      corpo.exclusoes = exclusoes
        .filter((x) => !x.remover)
        .map((x) => {
          chavesExclusao.push(x.chave);
          return { codigo: x.codigo.trim(), nome: x.nome.trim(), palavras_chave: linhas(x.texto) };
        });
    } else corpo.termos = linhas(termos);
    return { corpo, chavesExclusao };
  }

  /** `temas.<i>.campo` e `exclusoes.<i>.campo` (índices do corpo) → chaves da tela; o que não tem campo vira erro geral. */
  function traduzir(campos: Record<string, string>, chavesExclusao: string[]): Record<string, string> {
    const r: Record<string, string> = {};
    for (const [k, v] of Object.entries(campos)) {
      const m = /^(temas|exclusoes)\.(\d+)\.([a-z_]+)$/.exec(k);
      const i = m ? Number(m[2]) : -1;
      const tema = m && m[1] === "temas" ? temas[i] : undefined;
      const chave = m && m[1] === "exclusoes" ? chavesExclusao[i] : undefined;
      if (tema && (m![3] === "ativo" || m![3] === "palavras_chave")) r[`temas.${tema.codigo}.${m![3]}`] = v;
      else if (chave && ["codigo", "nome", "palavras_chave"].includes(m![3]!)) r[`exclusoes.${chave}.${m![3]}`] = v;
      else if (m) r[`geral:${k}`] = v;
      else r[k] = v;
    }
    return r;
  }

  async function enviar(ev: FormEvent) {
    ev.preventDefault();
    setConflito("");
    const e = validar();
    setErros(e);
    if (Object.keys(e).length) return;
    const { corpo, chavesExclusao } = montar();
    setEnviando(true);
    try {
      const r = await api.editarPerfil(secao, corpo);
      navegar("/perfil", { state: { mensagem: r.mensagem } });
    } catch (x) {
      if (x instanceof ErroApi && x.status === 409) {
        setConflito(x.message || "Outra versão do Perfil Fiscal foi salva depois que você abriu esta tela.");
      } else if (x instanceof ErroApi && x.status === 422) setErros(traduzir(x.campos, chavesExclusao));
      else setErros({ geral: x instanceof ErroApi ? x.message : "Não foi possível salvar agora." });
    } finally {
      setEnviando(false);
    }
  }

  const ehCampo = (k: string) =>
    k === "justificativa" ||
    (secao === "trilha_zona_franca" && k === "termos") ||
    (secao === "temas" && temas.some((t) => k === `temas.${t.codigo}.ativo` || k === `temas.${t.codigo}.palavras_chave`)) ||
    (secao === "exclusoes" && exclusoes.some((x) => ["codigo", "nome", "palavras_chave"].some((c) => k === `exclusoes.${x.chave}.${c}`)));

  return (
    <>
      <div className="mensagem mensagem--aviso">
        <p>
          <strong>Como funciona:</strong> salvar cria a versão {numeroBase + 1} do Perfil Fiscal, auditada com o antes, o depois e a
          justificativa. O filtro passa a usar a nova versão. <SeloSePresumido id={PRESUMIDO_PERFIL} presumidos={pagina.presumidos} />
        </p>
      </div>
      {conflito ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>{conflito}</p>
          <p>Recarregue para editar a partir da versão atual (o que você digitou aqui será descartado).</p>
          <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
            Recarregar a versão atual
          </button>
        </div>
      ) : null}
      <ErrosGerais erros={erros} campos={ehCampo} />

      <form ref={form} className="formulario formulario-003" onSubmit={enviar} noValidate>
        {secao === "temas" ? (
          <>
            <p className="nota">Uma palavra-chave por linha. Tema não é apagado: desmarque “Ativo” para desativar.</p>
            <ol className="lista-edicao">
              {temas.map((t, i) => {
                const id = `${b}-tema-${i}`;
                const erro = erros[`temas.${t.codigo}.palavras_chave`];
                const erroAtivo = erros[`temas.${t.codigo}.ativo`];
                return (
                  <li key={t.codigo}>
                    <fieldset className="cartao cartao--compacta linha-plano">
                      <legend className="linha-plano__legenda">
                        {t.nome} <code>{t.codigo}</code>
                      </legend>
                      <label className="opcao opcao--caixa">
                        <input
                          type="checkbox"
                          checked={t.ativo}
                          onChange={(e) => mudarTema(i, { ativo: e.target.checked })}
                          aria-invalid={erroAtivo ? true : undefined}
                          aria-describedby={descritoPor(`${id}-ativo`, erroAtivo)}
                        />
                        Ativo
                      </label>
                      <ErroCampo id={`${id}-ativo`} erro={erroAtivo} />
                      <div className="campo">
                        <label htmlFor={`${id}-palavras`}>Palavras-chave</label>
                        <textarea
                          id={`${id}-palavras`}
                          rows={4}
                          required
                          value={t.texto}
                          onChange={(e) => mudarTema(i, { texto: e.target.value })}
                          aria-invalid={erro ? true : undefined}
                          aria-describedby={descritoPor(`${id}-palavras`, erro)}
                        />
                        <ErroCampo id={`${id}-palavras`} erro={erro} />
                      </div>
                    </fieldset>
                  </li>
                );
              })}
            </ol>
          </>
        ) : null}

        {secao === "exclusoes" ? (
          <>
            <p className="nota">
              Uma palavra-chave por linha. O código de uma exclusão existente não muda: ele aparece no motivo{" "}
              <code>exclusao:&lt;código&gt;</code> dos itens descartados.{" "}
              <SeloSePresumido id={PRESUMIDO_EXCLUSOES} presumidos={pagina.presumidos} />
            </p>
            {exclusoes.length ? null : <p className="nota">Nenhuma exclusão cadastrada.</p>}
            <ol className="lista-edicao">
              {exclusoes.map((x) => {
                const id = `${b}-${x.chave}`;
                const err = (c: string) => erros[`exclusoes.${x.chave}.${c}`];
                const nome = x.nova ? `Nova exclusão${x.nome.trim() ? `: ${x.nome.trim()}` : ""}` : x.nome || x.codigo;
                return (
                  <li key={x.chave}>
                    <fieldset className={`cartao cartao--compacta linha-plano${x.remover ? " edicao--removida" : ""}`}>
                      <legend className="linha-plano__legenda">
                        {nome}
                        {x.remover ? <span className="etiqueta">Será removida</span> : null}
                      </legend>
                      <div className="campos-linha">
                        <div className="campo">
                          <label htmlFor={`${id}-codigo`}>Código</label>
                          {x.nova ? (
                            <p className="campo__dica" id={`${id}-codigo-dica`}>
                              Minúsculas, dígitos e _ (ex.: seguros), até {LIMITE_CODIGO} caracteres.
                            </p>
                          ) : null}
                          <input
                            id={`${id}-codigo`}
                            type="text"
                            value={x.codigo}
                            readOnly={!x.nova}
                            maxLength={x.nova ? LIMITE_CODIGO : undefined}
                            autoComplete="off"
                            spellCheck={false}
                            onChange={(e) => mudarExclusao(x.chave, { codigo: e.target.value })}
                            aria-invalid={err("codigo") ? true : undefined}
                            aria-describedby={descritoPor(`${id}-codigo`, err("codigo"), x.nova)}
                          />
                          <ErroCampo id={`${id}-codigo`} erro={err("codigo")} />
                        </div>
                        <div className="campo">
                          <label htmlFor={`${id}-nome`}>Nome</label>
                          <input
                            id={`${id}-nome`}
                            type="text"
                            maxLength={200}
                            required
                            disabled={x.remover}
                            value={x.nome}
                            onChange={(e) => mudarExclusao(x.chave, { nome: e.target.value })}
                            aria-invalid={err("nome") ? true : undefined}
                            aria-describedby={descritoPor(`${id}-nome`, err("nome"))}
                          />
                          <ErroCampo id={`${id}-nome`} erro={err("nome")} />
                        </div>
                      </div>
                      <div className="campo">
                        <label htmlFor={`${id}-palavras`}>Palavras-chave</label>
                        <textarea
                          id={`${id}-palavras`}
                          rows={3}
                          required
                          disabled={x.remover}
                          value={x.texto}
                          onChange={(e) => mudarExclusao(x.chave, { texto: e.target.value })}
                          aria-invalid={err("palavras_chave") ? true : undefined}
                          aria-describedby={descritoPor(`${id}-palavras`, err("palavras_chave"))}
                        />
                        <ErroCampo id={`${id}-palavras`} erro={err("palavras_chave")} />
                      </div>
                      {x.nova ? (
                        <button
                          type="button"
                          className="botao botao--secundario"
                          onClick={() => setExclusoes((l) => l.filter((e) => e.chave !== x.chave))}
                        >
                          Descartar esta exclusão nova
                        </button>
                      ) : (
                        <label className="opcao opcao--caixa">
                          <input type="checkbox" checked={x.remover} onChange={(e) => mudarExclusao(x.chave, { remover: e.target.checked })} />
                          Remover esta exclusão
                        </label>
                      )}
                    </fieldset>
                  </li>
                );
              })}
            </ol>
            <p className="pagina__acoes">
              <button type="button" className="botao botao--secundario" onClick={adicionarExclusao}>
                Adicionar exclusão
              </button>
            </p>
          </>
        ) : null}

        {secao === "trilha_zona_franca" ? (
          <div className="campo">
            <label htmlFor={`${b}-termos`}>Termos da trilha Zona Franca</label>
            <p className="campo__dica" id={`${b}-termos-dica`}>
              Um termo por linha. “Crédito presumido” e “revenda presencial” sozinhos não disparam a trilha (D004-03).
            </p>
            <textarea
              id={`${b}-termos`}
              rows={10}
              required
              value={termos}
              onChange={(e) => setTermos(e.target.value)}
              aria-invalid={erros.termos ? true : undefined}
              aria-describedby={descritoPor(`${b}-termos`, erros.termos, true)}
            />
            <ErroCampo id={`${b}-termos`} erro={erros.termos} />
          </div>
        ) : null}

        <div className="painel-acao">
          <CampoJustificativa
            id={`${b}-justificativa`}
            valor={justificativa}
            aoMudar={setJustificativa}
            erro={erros.justificativa}
            minimo={1}
            dica="Diga por que a seção mudou; fica no histórico de versões."
          />
          <div className="pagina__acoes">
            <button type="submit" className="botao botao--primario" disabled={enviando}>
              {enviando ? "Salvando…" : "Salvar nova versão"}
            </button>
            <Link className="botao botao--secundario" to="/perfil">
              Cancelar
            </Link>
          </div>
        </div>
      </form>
    </>
  );
}
