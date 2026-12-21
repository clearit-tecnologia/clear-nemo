import { useId } from "react";
import { Link } from "react-router-dom";
import type { ItemFeed } from "../api/modelos";
import { dataCurta, textoPrazo } from "../util/formato";
import { ListaTrechos } from "./Citacao";
import { Fonte } from "./Fonte";
import { SeloMarca, SeloPresumido, SeloRelevancia } from "./Selos";
import { SugestaoIa } from "./SugestaoIa";

type Props = {
  item: ItemFeed;
  /**
   * "lista": cartão do feed, fonte e trechos recolhidos. "compacta": igual, menor (bloco de baixa relevância).
   * "detalhe": sem topo nem título (ficam na abertura da página, `idTitulo`); trechos abertos.
   */
  variante?: "lista" | "compacta" | "detalhe";
  nivelTitulo?: 2 | 3;
  /** Só no detalhe: id do h1 da abertura, que nomeia o cartão. */
  idTitulo?: string;
};

/** Presumido da manchete/impacto da IA (spec 004, D004-20). */
export const PRESUMIDO_MANCHETE = "fis-d004-manchete-ia";

/** Manchete e impacto escritos pela IA (D004-20), já sem espaços sobrando; `null` quando a API não trouxe. */
export function resumoIa(item: ItemFeed): { manchete: string | null; impacto: string | null } | null {
  const manchete = item.manchete?.trim() || null;
  const impacto = item.impacto?.trim() || null;
  return manchete || impacto ? { manchete, impacto } : null;
}

/**
 * Conteúdo do título do item: com manchete da IA, ela é o destaque e o título oficial vira linha secundária
 * (o nome acessível fica "manchete. Documento oficial: título"); sem manchete, só o título oficial.
 */
export function TextoTitulo({ item }: { item: ItemFeed }) {
  const manchete = resumoIa(item)?.manchete;
  if (!manchete) return <span className="trecho-fonte">{item.titulo}</span>;
  return (
    <>
      <span className="titulo-item__manchete">{manchete}</span>
      <span className="sr-only">. Documento oficial:</span>{" "}
      <span className="titulo-item__oficial trecho-fonte">{item.titulo}</span>
    </>
  );
}

/**
 * Selo "Resumo gerado pela IA" e o impacto para a ClearIT. O presumido da manchete só aparece aqui quando o
 * item ainda não mostra nenhum presumido no topo (uma referência basta).
 */
export function ResumoIa({ item, idSelo }: { item: ItemFeed; idSelo: string }) {
  const r = resumoIa(item);
  if (!r) return null;
  return (
    <div className="resumo-ia">
      <p className="resumo-ia__selos">
        <span className="etiqueta etiqueta--ia" id={idSelo}>
          <span className="ponto-ia" aria-hidden="true" />
          Resumo gerado pela IA
        </span>
        {item.presumidos.length ? null : <SeloPresumido id={PRESUMIDO_MANCHETE} />}
      </p>
      {r.impacto ? (
        <div className="resumo-ia__impacto">
          <p className="resumo-ia__rotulo">Impacto para a ClearIT</p>
          <p className="resumo-ia__texto">{r.impacto}</p>
        </div>
      ) : null}
    </div>
  );
}

/** Relevância, prazo, marcas e presumidos: topo do cartão no feed e da abertura no detalhe. */
export function TopoItem({ item }: { item: ItemFeed }) {
  const prazo = textoPrazo(item.data_referencia, item.tipo_data, item.dias_ate_data);
  return (
    <p className="cartao__topo">
      <SeloRelevancia valor={item.relevancia} />
      <span className={`prazo prazo--${prazo.tom}`}>{prazo.texto}</span>
      {item.marcas
        .filter((m) => m !== "prazo_vencido" || prazo.tom !== "vencido")
        .map((m) => (
          <SeloMarca key={m} marca={m} />
        ))}
      {item.presumidos.map((p) => (
        <SeloPresumido key={p} id={p} />
      ))}
    </p>
  );
}

function OQueFazer({ item, detalhe, idTitulo }: { item: ItemFeed; detalhe: boolean; idTitulo: string }) {
  const did = item.diagnostico_id;
  const est = item.diagnostico_estado ?? "";
  const sinal = item.marcas.includes("sinal_buscar_ato");
  const hrefDiag = did ? `/revisao/${encodeURIComponent(did)}` : "";
  return (
    <div className="bloco o-que-fazer">
      <p className="bloco__rotulo">O que fazer</p>
      <div className="o-que-fazer__acoes">
        {did && est === "aguardando_revisao" ? (
          <Link className="botao botao--primario" to={hrefDiag} aria-describedby={idTitulo}>
            Revisar diagnóstico
          </Link>
        ) : did && (est === "aprovado" || est === "ajustado") ? (
          <>
            <Link className="botao botao--primario" to="/acoes" aria-describedby={idTitulo}>
              Ver ações
            </Link>
            <Link className="botao botao--secundario" to={hrefDiag} aria-describedby={idTitulo}>
              Abrir diagnóstico
            </Link>
          </>
        ) : did ? (
          <Link className="botao botao--secundario" to={hrefDiag} aria-describedby={idTitulo}>
            Abrir diagnóstico
          </Link>
        ) : !detalhe ? (
          <Link className="botao botao--secundario" to={`/itens/${encodeURIComponent(item.item_id)}`} aria-describedby={idTitulo}>
            Abrir
          </Link>
        ) : null}
        {sinal ? (
          <span className="o-que-fazer__texto">Notícia: localize o ato oficial antes de agir.</span>
        ) : !did && detalhe ? (
          <span className="o-que-fazer__texto">Ainda sem diagnóstico para este item.</span>
        ) : null}
      </div>
    </div>
  );
}

const ROTULO_EFEITO: Record<string, string> = {
  positivo: "Positivo",
  negativo: "Negativo",
  misto: "Misto",
  neutro: "Neutro",
  a_avaliar: "A avaliar",
};

/** Spec 008 (T03): Congresso (CA008-15), efeito do aprovado (CA008-14) e ato oficial do complementar (CA008-02). */
function Contexto008({ item }: { item: ItemFeed }) {
  const c = item.congresso;
  return (
    <>
      {c ? (
        <p className="cartao__congresso">
          <span className="etiqueta etiqueta--alerta">Congresso — ainda não é norma</span>
          {c.situacao ? (
            <span>
              {" "}Situação: <span className="trecho-fonte">{c.situacao}</span>
            </span>
          ) : null}
          {c.evento ? (
            <span>
              {" "}Último evento{c.evento_em ? ` (${dataCurta(c.evento_em)})` : ""}:{" "}
              <span className="trecho-fonte">{c.evento}</span>
            </span>
          ) : null}
        </p>
      ) : null}
      {item.efeito ? (
        <div className="bloco bloco--efeito">
          <p>
            <strong>Efeito (diagnóstico aprovado):</strong> {ROTULO_EFEITO[item.efeito] ?? item.efeito}
          </p>
          {item.pendencias_efeito.length ? (
            <ul className="razoes" aria-label="Pendências da avaliação do efeito">
              {item.pendencias_efeito.map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      {item.papel === "complementar" ? (
        <p className="nota cartao__complementar">
          Fonte complementar — não fundamenta diagnóstico ·{" "}
          {item.ato_oficial === "encontrado" && item.ato_oficial_item_id ? (
            <Link to={`/itens/${encodeURIComponent(item.ato_oficial_item_id)}`}>Ato oficial encontrado</Link>
          ) : (
            "Buscando o ato oficial"
          )}
        </p>
      ) : null}
    </>
  );
}

/** "Você precisa ver isso por causa disso" + "aqui está a fonte e os trechos". */
export function CartaoDecisao({ item, variante = "lista", nivelTitulo = 2, idTitulo: idExterno }: Props) {
  const detalhe = variante === "detalhe";
  const idProprio = useId();
  const idSelo = useId();
  const idTitulo = idExterno ?? idProprio;
  const comResumo = resumoIa(item) !== null;
  const razoes = item.razoes.length ? item.razoes : [item.motivo_texto];
  const [principal, ...outras] = razoes;

  const Titulo = nivelTitulo === 3 ? "h3" : "h2";
  const titulo = (
    <Titulo className={`cartao__titulo${item.manchete?.trim() ? " titulo-item titulo-item--manchete" : ""}`} id={idTitulo}>
      <Link to={`/itens/${encodeURIComponent(item.item_id)}`} aria-describedby={comResumo ? idSelo : undefined}>
        <TextoTitulo item={item} />
      </Link>
    </Titulo>
  );

  return (
    <article className={`cartao cartao--${variante}`} aria-labelledby={idTitulo}>
      {detalhe ? null : (
        <>
          <TopoItem item={item} />
          {titulo}
          <ResumoIa item={item} idSelo={idSelo} />
        </>
      )}

      <div className="bloco bloco--porque">
        <p className="bloco__rotulo">Por que você precisa ver</p>
        <p className="razao-principal">{principal}</p>
        {outras.length ? (
          <ul className="razoes">
            {outras.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        ) : null}
      </div>

      <Contexto008 item={item} />

      <OQueFazer item={item} detalhe={detalhe} idTitulo={idTitulo} />

      {detalhe ? (
        <div className="cartao__fonte">
          <ListaTrechos trechos={item.trechos} />
        </div>
      ) : (
        <details className="divulgacao">
          <summary>
            Fonte e trechos
            {item.trechos.length ? <span className="divulgacao__conta"> ({item.trechos.length})</span> : null}
          </summary>
          <div className="divulgacao__corpo">
            <Fonte
              nome={item.fonte_nome}
              orgao={item.fonte_orgao}
              papel={item.papel}
              publicadoEm={item.publicado_em}
              capturadoEm={item.capturado_em}
              url={item.url_fonte}
            />
            <ListaTrechos trechos={item.trechos} />
          </div>
        </details>
      )}

      {item.sugestao_ia ? <SugestaoIa sugestao={item.sugestao_ia} /> : null}
    </article>
  );
}
