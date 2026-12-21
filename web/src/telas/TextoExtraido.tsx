// Visualizador do texto extraído de um item (PRESUMIDO fis-d008-visualizador-texto, spec 008 D008-15).
// Mostra SÓ o texto puro extraído do documento arquivado, página a página: nada do HTML do portal roda no painel.
// O texto é sempre renderizado como texto (nós de texto do React), nunca como HTML.
import { useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import type { TextoItem } from "../api/modelos";
import { api } from "../api/api";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { Fonte } from "../componentes/Fonte";
import { dataHora, plural } from "../util/formato";
import { ROTULOS_AUDITORIA } from "../util/rotulos";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { NOTA_FICTICIA, caminhoInterno, urlExterna, urlFicticia } from "../util/url";

/** A partir de quantas páginas aparece o sumário. */
const MUITAS_PAGINAS = 4;
/** Busca só a partir deste tamanho (evita realçar letra solta em documento grande). */
const MINIMO_BUSCA = 2;
/** Espera após a última tecla antes de buscar (a lei inteira tem ~500 mil caracteres). */
const ESPERA_BUSCA_MS = 250;
/** Teto de realces (<mark>) no documento inteiro: a contagem é sempre completa; o realce para aqui. */
const MAXIMO_REALCES = 1000;

const ROTULO_METODO: Record<string, string> = {
  html: "texto da página HTML",
  xml_inlabs: "XML do Diário Oficial (INLABS)",
  pdf_texto: "texto do PDF",
  pdf_ocr: "reconhecimento óptico (OCR) do PDF; pode haver erros de leitura",
  texto: "texto puro",
};

function rotuloMetodo(metodo: string): string {
  if (metodo.startsWith("tabela_")) return "tabela do documento";
  return ROTULO_METODO[metodo] ?? metodo;
}

const MARCAS = /\p{M}/gu;

const CACHE_DOBRA = new Map<string, string>();
/** Só maiúsculas ASCII e caracteres não ASCII precisam de troca; o resto (a maior parte de uma lei) fica como está. */
const A_DOBRAR = /[A-Z]|[^\x00-\x7f]/gu;

function dobrarCaractere(c: string): string {
  let d = CACHE_DOBRA.get(c);
  if (d === undefined) {
    const n = c.normalize("NFD").replace(MARCAS, "").toLowerCase();
    d = n.length === c.length ? n : c;
    CACHE_DOBRA.set(c, d);
  }
  return d;
}

/** Minúsculas e sem acento, caractere a caractere, mantendo o mesmo comprimento (as posições valem no original). */
function dobrar(texto: string): string {
  return texto.replace(A_DOBRAR, dobrarCaractere);
}

/** Valor que só muda depois de `ms` sem alteração (busca com debounce). */
function usarAdiado<T>(valor: T, ms: number): T {
  const [adiado, setAdiado] = useState(valor);
  useEffect(() => {
    const id = setTimeout(() => setAdiado(valor), ms);
    return () => clearTimeout(id);
  }, [valor, ms]);
  return adiado;
}

/** "LIVRO I > TÍTULO I > CAPÍTULO I — X" → caminho ["LIVRO I", "TÍTULO I"] e nome "CAPÍTULO I — X". */
function partesRotulo(rotulo: string): { caminho: string; nome: string } {
  const partes = rotulo.split(">").map((p) => p.trim()).filter(Boolean);
  const nome = partes.pop() ?? rotulo;
  return { caminho: partes.join(" › "), nome };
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
        <strong>Texto lido do documento guardado pelo Nemo. Em caso de dúvida, vale o documento original.</strong>
      </p>
      {t.origem_texto === "metadados_item" ? (
        <p>Este item não tem documento arquivado: o texto abaixo foi montado com os dados do próprio item.</p>
      ) : null}
      {t.origem_texto === "capitulos" ? (
        <p>
          Lei montada a partir dos capítulos extraídos ({plural(t.paginas.length, "capítulo", "capítulos")}): cada seção abaixo é
          um capítulo, na ordem do texto compilado.
        </p>
      ) : null}
      {t.origem_texto === "capitulo" ? (
        <p>Este texto é um capítulo do texto compilado; o original arquivado é o documento inteiro.</p>
      ) : null}
      <p className="texto-extraido__metodo">
        Lido a partir de: {rotuloMetodo(t.metodo)} · em <time dateTime={t.extraido_em}>{dataHora(t.extraido_em)}</time>
      </p>
    </div>
  );
}

/** Capítulo (quando o texto é um capítulo) e, recolhidos em "Dados para auditoria", versão, captura, programa
 *  de leitura e impressão digital do arquivo: detalhes técnicos só para conferência. */
function Versao({ t }: { t: TextoItem }) {
  const v = t.versao;
  return (
    <>
      {t.capitulo ? (
        <dl className="pares texto-extraido__versao">
          <div>
            <dt>Capítulo</dt>
            <dd>
              <span className="trecho-fonte">{[t.capitulo.rotulo, t.capitulo.titulo].filter(Boolean).join(" — ")}</span>
            </dd>
          </div>
        </dl>
      ) : null}
      <details className="divulgacao auditoria">
        <summary>{ROTULOS_AUDITORIA.titulo}</summary>
        <dl className="pares divulgacao__corpo">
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
                <dt>{ROTULOS_AUDITORIA.impressao}</dt>
                <dd>
                  <code className="hash">{v.sha256_curto}</code>
                </dd>
              </div>
            </>
          ) : null}
          <div>
            <dt>{ROTULOS_AUDITORIA.extrator}</dt>
            <dd>
              <code>{t.extrator_versao}</code>
            </dd>
          </div>
        </dl>
      </details>
    </>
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

type Capitulo = { n: number; caminho: string; nome: string };

/** Sumário dos capítulos (lei montada): agrupado pelo caminho LIVRO › TÍTULO, nome do capítulo em destaque. */
function SumarioCapitulos({ capitulos, idSumario }: { capitulos: Capitulo[]; idSumario: string }) {
  const grupos: { caminho: string; itens: Capitulo[] }[] = [];
  for (const c of capitulos) {
    const ultimo = grupos[grupos.length - 1];
    if (ultimo && ultimo.caminho === c.caminho) ultimo.itens.push(c);
    else grupos.push({ caminho: c.caminho, itens: [c] });
  }
  return (
    <nav
      className="texto-extraido__sumario texto-extraido__sumario--capitulos"
      aria-labelledby={`${idSumario}-t`}
      id={idSumario}
      tabIndex={-1}
    >
      <h2 id={`${idSumario}-t`} className="bloco__rotulo">
        Sumário ({plural(capitulos.length, "capítulo", "capítulos")})
      </h2>
      <ol className="texto-extraido__grupos">
        {grupos.map((g, i) => (
          <li key={`${i}-${g.caminho}`} className="texto-extraido__grupo">
            {g.caminho ? <p className="texto-extraido__caminho trecho-fonte">{g.caminho}</p> : null}
            <ol>
              {g.itens.map((c) => (
                <li key={c.n}>
                  <a href={`#p${c.n}`} className="trecho-fonte">
                    {c.nome}
                  </a>
                </li>
              ))}
            </ol>
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** Título da seção de um capítulo: caminho menor + nome em destaque, visualmente distinto do texto da fonte. */
function TituloCapitulo({ c }: { c: Capitulo }) {
  return (
    <>
      {c.caminho ? (
        <span className="texto-extraido__titulo-caminho trecho-fonte">
          {c.caminho}
          <span className="sr-only">:</span>
        </span>
      ) : null}{" "}
      <span className="texto-extraido__titulo-nome trecho-fonte">{c.nome}</span>
    </>
  );
}

function Conteudo({ t }: { t: TextoItem }) {
  const idBusca = useId();
  const idSumario = `${idBusca}-sumario`.replace(/:/g, "");
  const [termo, setTermo] = useState("");
  const adiado = usarAdiado(termo, ESPERA_BUSCA_MS);
  const agulha = adiado.trim().length >= MINIMO_BUSCA ? dobrar(adiado.trim()) : "";
  const buscando = agulha !== "";
  // Lei montada (origem "capitulos"): cada página é um capítulo com rótulo.
  const capitulos = useMemo<Capitulo[] | null>(() => {
    if (!t.paginas.some((p) => p.rotulo)) return null;
    return t.paginas.map((p) =>
      p.rotulo ? { n: p.n, ...partesRotulo(p.rotulo) } : { n: p.n, caminho: "", nome: `Parte ${p.n}` },
    );
  }, [t.paginas]);
  // A versão dobrada é calculada uma vez (na primeira busca) e reaproveitada nas seguintes.
  const [dobradas, setDobradas] = useState<{ de: TextoItem["paginas"]; textos: string[] } | null>(null);
  const prontas = dobradas && dobradas.de === t.paginas ? dobradas.textos : null;
  const textosDobrados = buscando ? prontas : null;
  useEffect(() => {
    if (buscando && !prontas) setDobradas({ de: t.paginas, textos: t.paginas.map((p) => dobrar(p.texto)) });
  }, [buscando, prontas, t.paginas]);
  const achados = useMemo(
    () => t.paginas.map((_, i) => (textosDobrados && agulha ? ocorrencias(textosDobrados[i]!, agulha) : [])),
    [t.paginas, textosDobrados, agulha],
  );
  // Teto de realces: as primeiras MAXIMO_REALCES ocorrências, na ordem do texto; a contagem segue completa.
  const realces = useMemo(() => {
    let resta = MAXIMO_REALCES;
    return achados.map((a) => {
      const r = a.length <= resta ? a : a.slice(0, resta);
      resta -= r.length;
      return r;
    });
  }, [achados]);
  const total = achados.reduce((s, a) => s + a.length, 0);
  const limitado = total > MAXIMO_REALCES;
  const paginasComAchado = t.paginas.filter((_, i) => achados[i]!.length > 0);
  const varias = t.paginas.length > 1;
  const unidade = capitulos ? (["capítulo", "capítulos"] as const) : (["página", "páginas"] as const);
  const comSumario = capitulos !== null || t.paginas.length >= MUITAS_PAGINAS;

  return (
    <>
      <Aviso t={t} />
      <Versao t={t} />
      <Acoes t={t} />

      {t.paginas.length ? (
        <div className={`texto-leitor${comSumario ? " texto-leitor--com-lateral" : ""}`}>
          <aside className="texto-leitor__lateral" aria-label="Buscar e navegar no texto">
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
                ? !textosDobrados
                  ? "Buscando…"
                  : total
                    ? `${plural(total, "ocorrência", "ocorrências")}${varias ? ` em ${plural(paginasComAchado.length, unidade[0], unidade[1])}` : ""}.${
                        limitado ? ` Realçadas só as primeiras ${MAXIMO_REALCES.toLocaleString("pt-BR")}; refine a busca para realçar as demais.` : ""
                      }`
                    : "Nenhuma ocorrência."
                : `Digite ao menos ${MINIMO_BUSCA} letras; maiúsculas e acentos não importam.`}
            </p>
            {buscando && varias && paginasComAchado.length && !capitulos ? (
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
            {buscando && capitulos && paginasComAchado.length ? (
              <div className="texto-extraido__achados">
                <p className="nota" id={`${idSumario}-achados`}>
                  Capítulos com resultado:
                </p>
                <ul aria-labelledby={`${idSumario}-achados`}>
                  {paginasComAchado.map((p) => {
                    const c = capitulos[t.paginas.indexOf(p)]!;
                    const n = achados[t.paginas.indexOf(p)]!.length;
                    return (
                      <li key={p.n}>
                        <a href={`#p${p.n}`} className="trecho-fonte">
                          {c.nome}
                        </a>{" "}
                        <span className="nota">
                          {c.caminho ? <span className="trecho-fonte">({c.caminho}) </span> : null}— {plural(n, "ocorrência", "ocorrências")}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}
          </div>

          {capitulos ? (
            <SumarioCapitulos capitulos={capitulos} idSumario={idSumario} />
          ) : t.paginas.length >= MUITAS_PAGINAS ? (
            <Sumario paginas={t.paginas} idSumario={idSumario} />
          ) : null}
          </aside>

          <div className={`texto-extraido${capitulos ? " texto-extraido--capitulos" : ""}`}>
            {t.paginas.map((p, i) => (
              <section key={p.n} id={`p${p.n}`} className="texto-extraido__pagina" aria-labelledby={`p${p.n}-titulo`}>
                <h2
                  id={`p${p.n}-titulo`}
                  className={`texto-extraido__titulo-pagina${capitulos ? " texto-extraido__titulo-pagina--capitulo" : ""}`}
                >
                  {capitulos ? (
                    <TituloCapitulo c={capitulos[i]!} />
                  ) : varias ? (
                    `Página ${p.n} de ${t.paginas.length}`
                  ) : (
                    "Texto do documento"
                  )}
                </h2>
                {/* Texto puro com quebras preservadas (pre-wrap); `trecho-fonte`: é texto da fonte, não do sistema. */}
                <div className="texto-extraido__corpo trecho-fonte" lang="pt-BR">
                  <TextoRealcado texto={p.texto} posicoes={realces[i]!} tamanho={agulha.length} />
                </div>
                {comSumario ? (
                  <p className="texto-extraido__topo">
                    <a href={`#${idSumario}`}>{capitulos ? "Voltar ao sumário" : "Voltar à lista de páginas"}</a>
                  </p>
                ) : null}
              </section>
            ))}
          </div>
        </div>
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

  // Com sumário (lei por capítulos ou muitas páginas), a página fica larga: busca e sumário numa coluna lateral fixa.
  const larga = t ? t.paginas.some((p) => p.rotulo) || t.paginas.length >= MUITAS_PAGINAS : false;

  return (
    <div className={`pagina ${larga ? "pagina--texto" : "pagina--leitura"}`}>
      <p className="voltar">
        <Link to={item}>Voltar ao item</Link>
      </p>

      <div className="abertura abertura--item">
        <p className="bloco__rotulo">Texto do documento</p>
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
