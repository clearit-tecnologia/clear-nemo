import { ROTULOS_AUDITORIA } from "../util/rotulos";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ErroApi } from "../api/api";
import type { DetalheAcao, ResultadoAcao } from "../api/modelos";
import { Alternador, type OpcaoAlternador } from "../componentes/Alternador";
import { Carregando, EstadoErro, EstadoVazio } from "../componentes/Estados";
import { FormJustificativa } from "../componentes/FormJustificativa";
import { LinkPainel } from "../componentes/LinkPainel";
import { Versoes } from "../componentes/Versoes";
import { ROTULO_ESFORCO, dataCurta, dataHora } from "../util/formato";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";
import { TopoAcao } from "./Acoes";
import { FormEvidencia } from "./FormEvidencia";

const CONFLITO = "A ação mudou desde que você a abriu. Recarregue antes de decidir.";

function Iniciar({ d, aoConcluir, aoRecarregar }: { d: DetalheAcao; aoConcluir: (r: ResultadoAcao) => void; aoRecarregar: () => void }) {
  const [erro, setErro] = useState<{ texto: string; conflito: boolean } | null>(null);
  const [enviando, setEnviando] = useState(false);
  async function iniciar() {
    setErro(null);
    setEnviando(true);
    try {
      aoConcluir(await api.mudarStatus(d.acao.id, { status: "em_andamento", escolha: "lista", justificativa: null, numero_base: d.acao.numero_base }));
    } catch (x) {
      setErro({
        texto: x instanceof ErroApi && x.status === 409 ? CONFLITO : x instanceof ErroApi ? x.message : "Não foi possível iniciar agora.",
        conflito: x instanceof ErroApi && x.status === 409,
      });
    } finally {
      setEnviando(false);
    }
  }
  return (
    <section className="painel-acao" aria-labelledby="iniciar-titulo">
      <h3 id="iniciar-titulo">Iniciar a ação</h3>
      <p className="nota">A ação passa para “em andamento”, com o seu nome.</p>
      {erro ? (
        <div className="mensagem mensagem--erro" role="alert">
          <p>{erro.texto}</p>
          {erro.conflito ? (
            <button type="button" className="botao botao--secundario" onClick={aoRecarregar}>
              Recarregar a ação
            </button>
          ) : null}
        </div>
      ) : null}
      <button type="button" className="botao botao--primario" onClick={iniciar} disabled={enviando}>
        {enviando ? "Enviando…" : "Iniciar agora"}
      </button>
    </section>
  );
}

export function AcaoDetalhe() {
  const { id = "" } = useParams();
  const { recurso, recarregar, definir } = usarRecurso((s) => api.acao(id, s), `acao|${id}`);
  const [mensagem, setMensagem] = useState("");
  const d = recurso.estado === "ok" ? recurso.dados : null;
  usarTituloDocumento(d ? d.acao.descricao : "Ação");
  const idTitulo = "acao-titulo";

  function concluir(r: ResultadoAcao) {
    setMensagem(r.mensagem);
    definir(r.acao);
  }

  const opcoes = (x: DetalheAcao): OpcaoAlternador[] => {
    const o: OpcaoAlternador[] = [];
    const nb = x.acao.numero_base;
    if (x.transicoes.includes("iniciar"))
      o.push({ chave: "iniciar", rotulo: "Iniciar", conteudo: <Iniciar d={x} aoConcluir={concluir} aoRecarregar={recarregar} /> });
    if (x.transicoes.includes("concluir"))
      o.push({
        chave: "concluir",
        rotulo: "Concluir",
        conteudo: (
          <FormJustificativa
            titulo="Concluir a ação"
            nota={x.acao.exige_anexo ? "Esta ação exige ao menos uma evidência anexada antes de concluir." : "Registre o que foi feito."}
            rotuloBotao="Concluir"
            dica="Diga o que foi feito."
            enviar={(justificativa) => api.concluir(x.acao.id, { justificativa, numero_base: nb })}
            aoConcluir={concluir}
            aoRecarregar={recarregar}
            textoConflito={CONFLITO}
            rotuloRecarregar="Recarregar a ação"
          />
        ),
      });
    if (x.transicoes.includes("cancelar"))
      o.push({
        chave: "cancelar",
        rotulo: "Cancelar",
        conteudo: (
          <FormJustificativa
            titulo="Cancelar a ação"
            nota="A ação sai das abertas; o histórico fica guardado."
            rotuloBotao="Cancelar a ação"
            dica="Diga por que a ação não será feita."
            enviar={(justificativa) => api.cancelar(x.acao.id, { justificativa, numero_base: nb })}
            aoConcluir={concluir}
            aoRecarregar={recarregar}
            textoConflito={CONFLITO}
            rotuloRecarregar="Recarregar a ação"
          />
        ),
      });
    return o;
  };

  return (
    <div className="pagina pagina--leitura">
      <p className="voltar">
        <Link to="/acoes">Voltar ao plano de ação</Link>
      </p>
      <div className="abertura">
        {d ? <TopoAcao a={d.acao} /> : null}
        <h1 className="titulo-pagina abertura__titulo" id={idTitulo} tabIndex={-1}>
          {d ? d.acao.descricao : "Ação"}
        </h1>
        {d ? (
          <dl className="pares">
            <div>
              <dt>Executa</dt>
              <dd>{d.acao.executor}</dd>
            </div>
            <div>
              <dt>Acompanha</dt>
              <dd>{d.acao.acompanhante}</dd>
            </div>
            <div>
              <dt>Prazo</dt>
              <dd>{dataCurta(d.acao.prazo)}</dd>
            </div>
            <div>
              <dt>Esforço</dt>
              <dd>{ROTULO_ESFORCO[d.acao.esforco] ?? d.acao.esforco}</dd>
            </div>
            <div>
              <dt>Origem</dt>
              <dd>{d.acao.origem_rotulo}</dd>
            </div>
          </dl>
        ) : null}
      </div>

      <div aria-live="polite">{mensagem ? <p className="mensagem mensagem--sucesso">{mensagem}</p> : null}</div>
      {recurso.estado === "carregando" ? <Carregando texto="Carregando a ação…" /> : null}
      {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

      {d ? (
        <>
          <article className="cartao cartao--detalhe" aria-labelledby={idTitulo}>
            {d.acao.motivo ? (
              <div className="bloco bloco--porque">
                <p className="bloco__rotulo">Por que nesta posição</p>
                <p className="razao-principal">{d.acao.motivo}</p>
              </div>
            ) : null}
            <p className="cartao__rodape">
              <LinkPainel href={d.acao.item_href}>Ver o item</LinkPainel>
              <LinkPainel href={d.acao.diagnostico_href}>Ver o diagnóstico</LinkPainel>
              <span>Criada em {dataHora(d.acao.criada_em)}</span>
            </p>
            {d.pode_gerir ? <Alternador opcoes={opcoes(d)} descritoPor={idTitulo} nivelRotulo={2} /> : null}
          </article>

          <section className="secao" aria-labelledby="evidencias-titulo">
            <h2 id="evidencias-titulo">Evidências ({d.evidencias.length})</h2>
            {d.evidencias.length ? (
              <ul className="lista-cartoes lista-cartoes--compacta">
                {d.evidencias.map((e) => (
                  <li key={e.id}>
                    <article className="cartao cartao--compacta" aria-label={`Evidência: ${e.descricao}`}>
                      <p className="cartao__topo">
                        <span className="etiqueta">{e.tipo === "arquivo" ? "Arquivo" : "Link"}</span>
                        {e.sem_antivirus ? <span className="etiqueta">Sem verificação de antivírus</span> : null}
                        {e.sem_copia ? <span className="etiqueta">Sem cópia guardada</span> : null}
                      </p>
                      <p className="razao-principal">{e.descricao}</p>
                      <p className="nota">
                        {e.autor} em {dataHora(e.anexada_em)}
                        {e.sha256_curto ? (
                          <>
                            {" "}
                            · <span className="nota">impressão digital</span> <code title={ROTULOS_AUDITORIA.impressao}>{e.sha256_curto}</code>
                          </>
                        ) : null}
                      </p>
                      <a href={e.href} className="link-discreto">
                        {e.tipo === "arquivo" ? `Baixar ${e.nome_original ?? "o arquivo"}` : "Abrir o link"}
                      </a>
                    </article>
                  </li>
                ))}
              </ul>
            ) : (
              <EstadoVazio>
                <p>Nenhuma evidência anexada.</p>
              </EstadoVazio>
            )}
            {d.pode_gerir && d.acao.status !== "concluida" && d.acao.status !== "cancelada" ? (
              <FormEvidencia detalhe={d} aoConcluir={concluir} aoRecarregar={recarregar} />
            ) : null}
          </section>

          <div className="secao pilha-cartoes">
            <Versoes versoes={d.versoes} titulo="Versões da ação" />
          </div>
        </>
      ) : null}
    </div>
  );
}
