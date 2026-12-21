import { CabecalhoPagina } from "../componentes/CabecalhoPagina";
import { NOMES_TELA } from "../util/rotulos";
import { api } from "../api/api";
import type { CartaoTema, Dashboard, FonteSaude, LinhaPrioridade, Relevancia, ResumoFeed } from "../api/modelos";
import { DescartadosBloco, LinhaDoTempoVigencias, PlanoAcaoBloco, ZonaFrancaBloco } from "../componentes/BlocosPainel";
import { Citacao } from "../componentes/Citacao";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { LinkPainel } from "../componentes/LinkPainel";
import { Pilula, SeloPresumido, SeloRelevancia } from "../componentes/Selos";
import { ROTULO_PAPEL, dataCurta, dataHora, plural, textoPrazo } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const RELEVANCIAS: ReadonlyArray<Relevancia> = ["alta", "media", "baixa", "nao_se_aplica"];

function comoRelevancia(v: string | null | undefined): Relevancia | null {
  return v && (RELEVANCIAS as readonly string[]).includes(v) ? (v as Relevancia) : null;
}

/* ---------- "O que precisa da sua atenção agora" ---------- */

type Atencao = { n: number; rotulo: string; zero: string; href: string; nivel: "alta" | "media" | "info" };

function contasDeAtencao(d: Dashboard): Atencao[] {
  const linhas = d.prioridades.linhas;
  const atrasados = linhas.filter((l) => l.atrasada).length;
  const vencendo = linhas.filter((l) => !l.atrasada && l.prazo).length;
  const diagnosticos = linhas.filter((l) => l.tipo === "diagnostico").length;
  const alta = d.feed.governo.contagens.alta;
  const falhas = d.saude.com_falha;
  const j = d.prioridades.janela_dias;
  return [
    { n: atrasados, rotulo: atrasados === 1 ? "atrasado" : "atrasados", zero: "nada atrasado", href: "#bloco-prioridades", nivel: "alta" },
    {
      n: vencendo,
      rotulo: `${vencendo === 1 ? "vence" : "vencem"} em até ${j} dias`,
      zero: `nada vencendo em ${j} dias`,
      href: "#bloco-prioridades",
      nivel: "media",
    },
    {
      n: diagnosticos,
      rotulo: diagnosticos === 1 ? "diagnóstico aguardando revisão" : "diagnósticos aguardando revisão",
      zero: "nenhum diagnóstico na fila",
      href: "/revisao",
      nivel: "info",
    },
    {
      n: alta,
      rotulo: alta === 1 ? "norma de alta relevância (Governo)" : "normas de alta relevância (Governo)",
      zero: "nenhuma norma de alta relevância",
      href: d.feed.governo.href,
      nivel: "alta",
    },
    {
      n: falhas,
      rotulo: falhas === 1 ? "fonte com falha na coleta" : "fontes com falha na coleta",
      zero: "fontes coletando normalmente",
      href: "#bloco-saude",
      nivel: "alta",
    },
  ];
}

function FaixaAtencao({ d }: { d: Dashboard }) {
  const contas = contasDeAtencao(d);
  const parcial = d.prioridades.total > d.prioridades.linhas.length;
  return (
    <section className="atencao" aria-labelledby="atencao-titulo">
      <h2 id="atencao-titulo">O que precisa da sua atenção agora</h2>
      <ul className="atencao__lista">
        {contas.map((c, i) => (
          <li key={i}>
            {c.href.startsWith("#") ? (
              <a href={c.href} className={`chip-grande chip-grande--${c.n ? c.nivel : "zero"}`}>
                <span className="chip-grande__numero">{c.n.toLocaleString("pt-BR")}</span>
                <span className="chip-grande__rotulo">{c.n ? c.rotulo : c.zero}</span>
              </a>
            ) : (
              <LinkPainel href={c.href} className={`chip-grande chip-grande--${c.n ? c.nivel : "zero"}`}>
                <span className="chip-grande__numero">{c.n.toLocaleString("pt-BR")}</span>
                <span className="chip-grande__rotulo">{c.n ? c.rotulo : c.zero}</span>
              </LinkPainel>
            )}
          </li>
        ))}
      </ul>
      {parcial ? (
        <p className="nota">
          Prazos contados entre as {d.prioridades.linhas.length} primeiras de {d.prioridades.total.toLocaleString("pt-BR")}{" "}
          prioridades.
        </p>
      ) : null}
    </section>
  );
}

/* ---------- Prioridades da semana ---------- */

export function Prioridade({ l, i }: { l: LinhaPrioridade; i: number }) {
  const rel = comoRelevancia(l.relevancia);
  const prazo = l.prazo ? textoPrazo(l.prazo, l.tipo_prazo ?? "prazo_acao", l.dias_ate_prazo) : null;
  const [principal, ...outras] = l.razoes.length ? l.razoes : [l.motivo];
  const idTitulo = `prioridade-${i}`;
  return (
    <article className="cartao cartao--compacta" aria-labelledby={idTitulo}>
      <p className="cartao__topo">
        {rel ? <SeloRelevancia valor={rel} /> : null}
        <span className="etiqueta">{l.tipo_rotulo}</span>
        {prazo ? <span className={`etiqueta etiqueta--prazo prazo prazo--${prazo.tom}`}>{prazo.texto}</span> : null}
        {l.atrasada && prazo?.tom !== "vencido" ? <span className="etiqueta etiqueta--alerta">Atrasada</span> : null}
        {l.substitui_anterior ? <span className="etiqueta etiqueta--destaque">substitui diagnóstico anterior</span> : null}
        {l.em_avaliacao ? <span className="etiqueta">Em avaliação</span> : null}
        {l.demo ? <span className="etiqueta">Demonstração</span> : null}
      </p>
      <h3 className="cartao__titulo" id={idTitulo}>
        <LinkPainel href={l.href}>
          <span className="trecho-fonte">{l.titulo}</span>
        </LinkPainel>
      </h3>
      <p className="razao-principal">{principal}</p>
      {outras.length ? <p className="nota">{outras.join(" · ")}</p> : null}
      {l.trecho ? <Citacao texto={l.trecho} /> : null}
      {l.acompanhante || l.item_href ? (
        <p className="cartao__rodape">
          {l.acompanhante ? <span>Acompanha: {l.acompanhante}</span> : null}
          {l.item_href ? (
            <LinkPainel href={l.item_href} className="link-discreto" aria-describedby={idTitulo}>
              Ver o item
            </LinkPainel>
          ) : null}
        </p>
      ) : null}
    </article>
  );
}

function Prioridades({ d }: { d: Dashboard }) {
  const p = d.prioridades;
  return (
    <section className="secao" id="bloco-prioridades" aria-labelledby="prioridades-titulo" tabIndex={-1}>
      <h2 id="prioridades-titulo">Prioridades da semana</h2>
      <p className="nota">
        Próximos {p.janela_dias} dias, prazos vencidos primeiro.
        {p.total > p.linhas.length ? ` Mostrando ${p.linhas.length} de ${p.total.toLocaleString("pt-BR")}.` : ""}
      </p>
      {p.aviso_acoes ? <p className="mensagem mensagem--aviso">{p.aviso_acoes}</p> : null}
      {p.linhas.length ? (
        <ol className="lista-cartoes lista-cartoes--compacta">
          {p.linhas.map((l, i) => (
            <li key={`${l.tipo}-${l.ref_id}`}>
              <Prioridade l={l} i={i} />
            </li>
          ))}
        </ol>
      ) : (
        <EstadoVazio>
          <p>Nada com prazo nos próximos {p.janela_dias} dias.</p>
        </EstadoVazio>
      )}
      {p.total > p.linhas.length ? (
        <p>
          <LinkPainel href="/prioridades">Ver todas as {p.total.toLocaleString("pt-BR")} prioridades</LinkPainel>
        </p>
      ) : null}
    </section>
  );
}

/* ---------- Temas ---------- */

function Tema({ t }: { t: CartaoTema }) {
  const id = `tema-${t.codigo}`;
  return (
    <article className="cartao cartao--compacta cartao-tema" aria-labelledby={id}>
      <h3 className="cartao__titulo" id={id}>
        {t.nome}
      </h3>
      <ul className="contagens" aria-label={`Números de ${t.nome}`}>
        <li className="chip">
          <LinkPainel href={t.href_novidades} aria-label={`${t.novidades} ${t.novidades === 1 ? "novidade" : "novidades"} em ${t.nome}: ver a lista`}>
            <strong>{t.novidades.toLocaleString("pt-BR")}</strong> {t.novidades === 1 ? "novidade" : "novidades"}
          </LinkPainel>
        </li>
        {t.diag_pendentes ? (
          <li className="chip">
            <strong>{t.diag_pendentes.toLocaleString("pt-BR")}</strong> {t.diag_pendentes === 1 ? "diagnóstico pendente" : "diagnósticos pendentes"}
          </li>
        ) : null}
        {t.em_avaliacao ? (
          <li className="chip">
            <strong>{t.em_avaliacao.toLocaleString("pt-BR")}</strong> em avaliação
          </li>
        ) : null}
      </ul>
      {t.ultimo ? (
        <p className="cartao-tema__ultimo">
          <span className="nota">Último: </span>
          <LinkPainel href={t.ultimo.href}>
            <span className="trecho-fonte">{t.ultimo.titulo}</span>
          </LinkPainel>
          {t.ultimo.publicado_em ? <span className="nota"> · {dataCurta(t.ultimo.publicado_em)}</span> : null}
        </p>
      ) : null}
      <LinkPainel href={t.href_lista} className="link-discreto" aria-describedby={id}>
        Ver nas novidades
      </LinkPainel>
    </article>
  );
}

function Temas({ d }: { d: Dashboard }) {
  const t = d.temas;
  return (
    <section className="secao" aria-labelledby="temas-titulo">
      <h2 id="temas-titulo">Por tema</h2>
      <p className="nota">Novidades dos últimos {t.janela_dias} dias, por tema do Perfil Fiscal.</p>
      {t.cartoes.length ? (
        <ul className="grade-cartoes">
          {t.cartoes.map((c) => (
            <li key={c.codigo}>
              <Tema t={c} />
            </li>
          ))}
        </ul>
      ) : null}
      {t.recolhidos.length ? (
        <details className="divulgacao divulgacao--cartao divulgacao--leve">
          <summary>
            Temas sem novidades <span className="divulgacao__conta">({t.recolhidos.length})</span>
          </summary>
          <ul className="lista-simples lista-temas-recolhidos">
            {t.recolhidos.map((c) => (
              <li key={c.codigo}>
                <LinkPainel href={c.href_lista}>{c.nome}</LinkPainel>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

/* ---------- Feeds ---------- */

function ResumoDeFeed({ f }: { f: ResumoFeed }) {
  const id = `feed-${f.papel}`;
  const c = f.contagens;
  return (
    <article className="cartao cartao--compacta" aria-labelledby={id}>
      <h3 className="cartao__titulo" id={id}>
        {f.rotulo}
      </h3>
      <ul className="contagens" aria-label={`Itens por relevância em ${f.rotulo}`}>
        {(
          [
            ["alta", c.alta, "alta"],
            ["media", c.media, "média"],
            ["baixa", c.baixa, "baixa"],
          ] as const
        ).map(([n, q, r]) => (
          <li key={n} className={`chip chip--${n}`}>
            <span className="chip__ponto" aria-hidden="true" />
            <strong>{q.toLocaleString("pt-BR")}</strong> {r}
          </li>
        ))}
        {c.em_avaliacao ? <li className="chip">{plural(c.em_avaliacao, "em avaliação", "em avaliação")}</li> : null}
      </ul>
      {f.itens.length ? (
        <ul className="lista-resumo">
          {f.itens.map((i) => {
            const rel = comoRelevancia(i.relevancia);
            return (
              <li key={i.item_id}>
                {rel ? <SeloRelevancia valor={rel} /> : null}
                <LinkPainel href={i.href}>
                  <span className="trecho-fonte">{i.titulo}</span>
                </LinkPainel>
                <span className="nota">
                  {[i.fonte_nome, i.publicado_em ? dataCurta(i.publicado_em) : null].filter(Boolean).join(" · ")}
                </span>
                {i.sinal_buscar_ato ? <span className="etiqueta">Notícia: buscar o ato oficial</span> : null}
                {i.em_avaliacao ? <span className="etiqueta">Em avaliação</span> : null}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="nota">Nada novo nesta aba.</p>
      )}
      <LinkPainel href={f.href} className="botao botao--secundario" aria-describedby={id}>
        Abrir as novidades
      </LinkPainel>
    </article>
  );
}

/* ---------- Pendências (só administradoras) ---------- */

function PendenciasProcessamento({ d }: { d: Dashboard }) {
  const p = d.pendencias;
  if (!p) return null;
  const linhas: Array<[string, string, number]> = [
    ["vigencia_nao_identificada", "Vigência não identificada", p.fila.vigencia_nao_identificada],
    ["classificacao_pendente", "Classificação pendente", p.fila.classificacao_pendente],
    ["tipo_outro", "Tipo de documento “outro”", p.fila.tipo_outro],
    ["linha_de_base_agrupada", "Linha de base agrupada", p.linha_de_base_agrupada],
    ["extracao_falhou", "Falha na extração de texto", p.extracao_falhou],
    ["diagnostico_falhou", "Falha na geração do diagnóstico", p.diagnostico_falhou],
    ["fontes_silenciosas", "Fontes silenciosas", p.fontes_silenciosas],
    ["fontes_suspensas", "Fontes suspensas por bloqueio", p.fontes_suspensas],
  ];
  return (
    <section className="secao secao--cartao" id="bloco-pendencias" aria-labelledby="pendencias-titulo">
      <h2 id="pendencias-titulo">Pendências de processamento</h2>
      <p className="nota">Visível só para administradoras.</p>
      <dl className="lista-contagens">
        {linhas.map(([chave, rotulo, n]) => {
          const href = p.links[chave];
          return (
            <div key={chave} className={n ? "" : "lista-contagens__zero"}>
              <dt>{href && n ? <LinkPainel href={href}>{rotulo}</LinkPainel> : rotulo}</dt>
              <dd>{n.toLocaleString("pt-BR")}</dd>
            </div>
          );
        })}
      </dl>
    </section>
  );
}

/* ---------- Saúde da coleta ---------- */

const ORDEM_ESTADO: Record<string, number> = { com_falha: 0, falha: 0, suspensa: 1, silenciosa: 2, nunca_coletada: 3, ok: 4, saudavel: 4 };
const NIVEL_ESTADO: Record<string, Relevancia> = {
  com_falha: "alta",
  falha: "alta",
  suspensa: "alta",
  silenciosa: "media",
  ok: "baixa",
  saudavel: "baixa",
};

export function ordenarFontes(fontes: FonteSaude[]): FonteSaude[] {
  return [...fontes].sort((a, b) => (ORDEM_ESTADO[a.estado] ?? 3) - (ORDEM_ESTADO[b.estado] ?? 3) || a.nome.localeCompare(b.nome, "pt-BR"));
}

function Saude({ d }: { d: Dashboard }) {
  const s = d.saude;
  return (
    <section className="secao secao--cartao" id="bloco-saude" aria-labelledby="saude-titulo" tabIndex={-1}>
      <h2 id="saude-titulo">Saúde da coleta</h2>
      <p>
        {s.com_falha ? (
          <>
            <strong>
              {s.com_falha.toLocaleString("pt-BR")} de {s.total.toLocaleString("pt-BR")}
            </strong>{" "}
            {s.com_falha === 1 ? "fonte está" : "fontes estão"} com falha.
          </>
        ) : (
          `Nenhuma das ${s.total.toLocaleString("pt-BR")} fontes está com falha.`
        )}
      </p>
      <ul className="lista-fontes">
        {ordenarFontes(s.fontes).map((f) => (
          <li key={f.codigo} className="lista-fontes__item">
            <div className="lista-fontes__nome">
              <span>{f.nome}</span>
              <span className="nota">{ROTULO_PAPEL[f.papel] ?? f.papel}</span>
            </div>
            <div className="lista-fontes__estado">
              <Pilula nivel={NIVEL_ESTADO[f.estado] ?? "nao_se_aplica"} prefixo="Estado" rotulo={f.estado_rotulo || f.estado} />
              <span className="nota">
                {f.ultimo_sucesso_em ? `Último sucesso em ${dataHora(f.ultimo_sucesso_em)}` : "Sem coleta com sucesso"}
                {f.tipo_falha_atual
                  ? ` · ${f.tipo_falha_atual}${f.falhas_consecutivas ? ` (${plural(f.falhas_consecutivas, "falha seguida", "falhas seguidas")})` : ""}`
                  : ""}
              </span>
              {f.limiar_estourado ? <span className="etiqueta etiqueta--alerta">Limiar estourado</span> : null}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

/* ---------- Tela ---------- */

export function Painel() {
  usarTituloDocumento("Painel");
  const { recurso, recarregar } = usarRecurso((s) => api.dashboard(s), "dashboard");
  const d = recurso.estado === "ok" ? recurso.dados : null;

  return (
    <div className="pagina pagina--larga">
      <CabecalhoPagina
        titulo={NOMES_TELA.painel}
        sub={d ? `Situação de ${dataCurta(d.hoje)}: prazos, temas, novidades e coleta.` : "Prazos, temas, novidades e coleta."}
      />

      {recurso.estado === "carregando" ? <Carregando texto="Carregando o painel…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {d ? (
        <>
          <FaixaAtencao d={d} />
          <div className="painel-colunas">
            <div className="painel-colunas__principal">
              <Prioridades d={d} />
              <ZonaFrancaBloco zf={d.zona_franca} />
              <Temas d={d} />
              <LinhaDoTempoVigencias linha={d.linha_do_tempo} />
              <PlanoAcaoBloco plano={d.plano_acao} />
            </div>
            <div className="painel-colunas__lateral">
              <section className="secao" aria-labelledby="feeds-titulo">
                <h2 id="feeds-titulo">Novidades por origem</h2>
                <div className="pilha-cartoes">
                  <ResumoDeFeed f={d.feed.governo} />
                  <ResumoDeFeed f={d.feed.mercado} />
                </div>
              </section>
              <DescartadosBloco ds={d.descartados} />
              <PendenciasProcessamento d={d} />
              <Saude d={d} />
            </div>
          </div>
          {d.presumidos.length ? (
            <aside className="presumidos" aria-label="Valores presumidos">
              <ul>
                {d.presumidos.map((p) => (
                  <li key={p}>
                    <SeloPresumido id={p} /> <code>{p}</code>
                  </li>
                ))}
              </ul>
            </aside>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
