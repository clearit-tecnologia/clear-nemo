// Visualizador do texto extraído de um item (PRESUMIDO fis-d008-visualizador-texto, spec 008 D008-15).
// Mostra SÓ o texto puro extraído do documento arquivado, página a página: nada do HTML do portal roda no painel.
// O texto é sempre renderizado como texto (nós de texto do React), nunca como HTML.
import { useDeferredValue, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import type { TextoItem } from "../api/modelos";
import { api } from "../api/api";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { Fonte } from "../componentes/Fonte";
import { dataHora, plural } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { NOTA_FICTICIA, caminhoInterno, urlExterna, urlFicticia } from "../util/url";

/** A partir de quantas páginas aparece o sumário. */
const MUITAS_PAGINAS = 4;
/** Busca só a partir deste tamanho (evita realçar letra solta em documento grande). */
const MINIMO_BUSCA = 2;

const ROTULO_METODO: Record<string, string> = {
  html: "texto da página HTML",
  xml_inlabs: "XML do Diário Oficial (INLABS)",
  pdf_texto: "camada de texto do PDF",
  pdf_ocr: "reconhecimento óptico (OCR) do PDF; pode haver erros de leitura",
  texto: "texto puro",
};

function rotuloMetodo(metodo: string): string {
  if (metodo.startsWith("tabela_")) return "tabela do documento";
  return ROTULO_METODO[metodo] ?? metodo;
}

const MARCAS = /\p{M}/gu;

/** Minúsculas e sem acento, caractere a caractere, mantendo o mesmo comprimento (as posições valem no original). */
function dobrar(texto: string): string {
  let r = "";
  for (const c of texto) {
    const d = c.normalize("NFD").replace(MARCAS, "").toLowerCase();
    r += d.length === c.length ? d : c;
  }
  return r;
}

/** Posições de início das ocorrências de `agulha` (já dobrada) em `dobrado`. */
function ocorrencias(dobrado: string, agulha: string): number[] {
  const r: number[] = [];
  if (!agulha) return r;
  let i = dobrado.indexOf(agulha);
  while (i !== -1) {
    r.push(i);
    i = dobrado.indexOf(agulha, i + agulha.length);
  }
  return r;
}

/** Texto com as ocorrências em <mark>: só nós de texto, sem HTML cru. */
function TextoRealcado({ texto, posicoes, tamanho }: { texto: string; posicoes: number[]; tamanho: number }) {
  if (!posicoes.length) return <>{texto}</>;
  const partes: ReactNode[] = [];
  let ultimo = 0;
  posicoes.forEach((p, i) => {
    if (p > ultimo) partes.push(texto.slice(ultimo, p));
    partes.push(<mark key={i}>{texto.slice(p, p + tamanho)}</mark>);
    ultimo = p + tamanho;
  });
  if (ultimo < texto.length) partes.push(texto.slice(ultimo));
  return <>{partes}</>;
}

function Aviso({ t }: { t: TextoItem }) {
  return (
    <div className="aviso texto-extraido__aviso" role="note" aria-label="Sobre este texto">
      <p>
        <strong>Texto extraído automaticamente do documento arquivado; o documento oficial é o original.</strong>
      </p>
      {t.origem_texto === "metadados_item" ? (
        <p>Este item não tem documento arquivado: o texto abaixo foi montado com os dados do próprio item.</p>
      ) : null}
      {t.origem_texto === "capitulo" ? (
        <p>Este texto é um capítulo do texto compilado; o original arquivado é o documento inteiro.</p>
      ) : null}
      <p className="texto-extraido__metodo">
        Método: {rotuloMetodo(t.metodo)} · extrator <code>{t.extrator_versao}</code> · extraído em{" "}
        <time dateTime={t.extraido_em}>{dataHora(t.extraido_em)}</time>
      </p>
    </div>
  );
}

function Versao({ t }: { t: TextoItem }) {
  const v = t.versao;
  if (!v && !t.capitulo) return null;
  return (
    <dl className="pares texto-extraido__versao">
      {t.capitulo ? (
        <div>
          <dt>Capítulo</dt>
          <dd>
            <span className="trecho-fonte">{[t.capitulo.rotulo, t.capitulo.titulo].filter(Boolean).join(" — ")}</span>
          </dd>
        </div>
      ) : null}
      {v ? (
        <>
          <div>
            <dt>Versão do documento</dt>
            <dd>{v.numero}</dd>
          </div>
          <div>
            <dt>Capturada em</dt>
            <dd>
              <time dateTime={v.capturado_em}>{dataHora(v.capturado_em)}</time>
            </dd>
          </div>
          <div>
            <dt>Hash (SHA-256)</dt>
            <dd>
              <code className="hash">{v.sha256_curto}</code>
            </dd>
          </div>
        </>
      ) : null}
    </dl>
  );
}

function Acoes({ t }: { t: TextoItem }) {
  const externo = urlExterna(t.documento_url, true);
  // Endereço fictício (.invalid, demonstração): sem link externo; o documento é o que está nesta tela.
  const ficticio = urlFicticia(externo);
  const documento = ficticio ? null : externo;
  const original = caminhoInterno(t.versao?.href_original);
  if (!documento && !original && !ficticio) return null;
  return (
    <p className="barra-acoes">
      {ficticio ? <span className="nota">{NOTA_FICTICIA}</span> : null}
      {documento ? (
        <a href={documento} rel="noopener noreferrer" className="botao botao--primario link-externo">
          Abrir o documento na fonte<span className="sr-only"> (site da fonte)</span>
        </a>
      ) : null}
      {original ? (
        // Rota do servidor (download): HTML baixa como anexo com sandbox; PDF e texto abrem na aba.
        <a href={original} className="botao botao--secundario">
          Abrir ou baixar o original arquivado
        </a>
      ) : null}
    </p>
  );
}

function Sumario({ paginas, idSumario }: { paginas: TextoItem["paginas"]; idSumario: string }) {
  return (
    <nav className="texto-extraido__sumario" aria-labelledby={`${idSumario}-t`} id={idSumario}>
      <h2 id={`${idSumario}-t`} className="bloco__rotulo">
        Ir para a página ({paginas.length})
      </h2>
      <ol>
        {paginas.map((p) => (
          <li key={p.n}>
            <a href={`#p${p.n}`} aria-label={`Página ${p.n}`}>
              {p.n}
            </a>
          </li>
        ))}
      </ol>
    </nav>
  );
}

function Conteudo({ t }: { t: TextoItem }) {
  const idBusca = useId();
  const idSumario = `${idBusca}-sumario`.replace(/:/g, "");
  const [termo, setTermo] = useState("");
  const adiado = useDeferredValue(termo);
  const agulha = adiado.trim().length >= MINIMO_BUSCA ? dobrar(adiado.trim()) : "";
  const buscando = agulha !== "";
  const dobradas = useMemo(() => (buscando ? t.paginas.map((p) => dobrar(p.texto)) : null), [t.paginas, buscando]);
  const achados = useMemo(
    () => t.paginas.map((_, i) => (dobradas && agulha ? ocorrencias(dobradas[i]!, agulha) : [])),
    [t.paginas, dobradas, agulha],
  );
  const total = achados.reduce((s, a) => s + a.length, 0);
  const paginasComAchado = t.paginas.filter((_, i) => achados[i]!.length > 0);
  const varias = t.paginas.length > 1;

  return (
    <>
      <Aviso t={t} />
      <Versao t={t} />
      <Acoes t={t} />

      {t.paginas.length ? (
        <>
          <div className="texto-extraido__busca" role="search">
            <label htmlFor={idBusca}>Buscar no texto</label>
            <input
              id={idBusca}
              type="search"
              value={termo}
              onChange={(e) => setTermo(e.target.value)}
              autoComplete="off"
              aria-describedby={`${idBusca}-resultado`}
            />
            <p id={`${idBusca}-resultado`} className="nota" role="status">
              {buscando
                ? total
                  ? `${plural(total, "ocorrência", "ocorrências")}${varias ? ` em ${plural(paginasComAchado.length, "página", "páginas")}` : ""}.`
                  : "Nenhuma ocorrência."
                : `Digite ao menos ${MINIMO_BUSCA} letras; maiúsculas e acentos não importam.`}
            </p>
            {buscando && varias && paginasComAchado.length ? (
              <p className="nota">
                Páginas com resultado:{" "}
                {paginasComAchado.map((p, i) => (
                  <span key={p.n}>
                    {i ? ", " : ""}
                    <a href={`#p${p.n}`}>{p.n}</a>
                  </span>
                ))}
              </p>
            ) : null}
          </div>

          {t.paginas.length >= MUITAS_PAGINAS ? <Sumario paginas={t.paginas} idSumario={idSumario} /> : null}

          <div className="texto-extraido">
            {t.paginas.map((p, i) => (
              <section key={p.n} id={`p${p.n}`} className="texto-extraido__pagina" aria-labelledby={`p${p.n}-titulo`}>
                <h2 id={`p${p.n}-titulo`} className="texto-extraido__titulo-pagina">
                  {varias ? `Página ${p.n} de ${t.paginas.length}` : "Texto extraído"}
                </h2>
                {/* Texto puro com quebras preservadas (pre-wrap); `trecho-fonte`: é texto da fonte, não do sistema. */}
                <div className="texto-extraido__corpo trecho-fonte" lang="pt-BR">
                  <TextoRealcado texto={p.texto} posicoes={achados[i]!} tamanho={agulha.length} />
                </div>
                {t.paginas.length >= MUITAS_PAGINAS ? (
                  <p className="texto-extraido__topo">
                    <a href={`#${idSumario}`}>Voltar à lista de páginas</a>
                  </p>
                ) : null}
              </section>
            ))}
          </div>
        </>
      ) : (
        <EstadoVazio>
          <p>O texto extraído deste documento está vazio. Abra o original para ler o documento.</p>
        </EstadoVazio>
      )}
    </>
  );
}

export function TextoExtraido() {
  const { id = "" } = useParams();
  const [busca] = useSearchParams();
  const { hash } = useLocation();
  const extracao = busca.get("extracao");
  const versao = busca.get("versao");
  const { recurso, recarregar } = usarRecurso(
    (s) => api.textoItem(id, { extracao, versao }, s),
    `texto|${id}|${extracao ?? ""}|${versao ?? ""}`,
  );
  const t = recurso.estado === "ok" ? recurso.dados : null;
  usarTituloDocumento(t ? `Texto: ${t.titulo}` : "Texto do item");

  // Âncora de página (#p3) vinda do link: rola até ela quando o texto chega.
  useEffect(() => {
    if (!t || !hash) return;
    const alvo = document.getElementById(decodeURIComponent(hash.slice(1)));
    alvo?.scrollIntoView?.();
  }, [t, hash]);

  const item = `/itens/${encodeURIComponent(id)}`;
  const pagina = t ? urlExterna(t.url_fonte, true) : null;
  // A página vai ao bloco da fonte quando difere do documento; se ambos são fictícios, a nota das ações basta.
  const paginaFonte =
    t && pagina && pagina !== urlExterna(t.documento_url, true) && !(urlFicticia(pagina) && urlFicticia(t.documento_url))
      ? pagina
      : null;

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to={item}>Voltar ao item</Link>
      </p>

      <div className="abertura abertura--item">
        <p className="bloco__rotulo">Texto extraído</p>
        <h1 className="titulo-pagina abertura__titulo" tabIndex={-1}>
          {t ? <span className="trecho-fonte">{t.titulo}</span> : "Texto do item"}
        </h1>
        {t ? (
          <Fonte nome={t.fonte_nome} url={paginaFonte} />
        ) : null}
      </div>

      {recurso.estado === "carregando" ? <Carregando texto="Carregando o texto…" /> : null}
      {recurso.estado === "erro" && recurso.erro.status === 404 ? (
        <EstadoVazio>
          <p className="estado__titulo">Este item não tem texto extraído</p>
          <p>
            {extracao || versao
              ? "A versão pedida não tem texto extraído (ou não existe)."
              : "A coleta ainda não extraiu o texto do documento, ou o item não tem documento arquivado."}{" "}
            Na página do item ficam o documento na fonte e o original arquivado.
          </p>
          <p>
            <Link to={item}>Voltar ao item</Link>
          </p>
        </EstadoVazio>
      ) : null}
      {recurso.estado === "erro" && recurso.erro.status === 503 ? (
        <div className="estado estado--erro" role="alert">
          <p className="estado__titulo">Texto indisponível agora</p>
          <p>O armazenamento dos documentos não respondeu. Tente de novo em alguns minutos.</p>
          <button type="button" className="botao botao--secundario" onClick={recarregar}>
            Tentar de novo
          </button>
        </div>
      ) : null}
      {recurso.estado === "erro" && recurso.erro.status !== 404 && recurso.erro.status !== 503 ? (
        <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} />
      ) : null}

      {t ? <Conteudo t={t} /> : null}
    </div>
  );
}
