import type { Frase } from "../api/modelos";
import { ROTULO_TIPO_FRASE } from "../util/formato";
import { destino } from "../util/rotas";
import { ListaTrechos } from "./Citacao";
import { Fonte } from "./Fonte";
import { LinkPainel } from "./LinkPainel";
import { PilulaUrgencia } from "./Selos";

/** Uma frase do resumo como cartão de decisão compacto: o que aconteceu, por que importa, o que fazer, fonte e trechos. */
type Props = { frase: Frase; indice: number; /** Cartão menor, para o grupo "Também importante hoje". */ compacta?: boolean };

export function FraseResumo({ frase, indice, compacta = false }: Props) {
  const idTexto = `frase-${indice}-texto`;
  const tipos = frase.tipos.length ? frase.tipos : [frase.tipo];
  const temDetalhes = Boolean(frase.fonte) || frase.trechos.length > 0;
  const linkItem = frase.link && frase.link !== frase.acao.href && destino(frase.link).tipo === "spa" ? frase.link : null;

  return (
    <article className={`frase frase--${frase.urgencia}${compacta ? " frase--compacta" : ""}`} aria-labelledby={idTexto}>
      <p className="frase__meta">
        <PilulaUrgencia valor={frase.urgencia} />
        <span className="frase__tipos">{tipos.map((t) => ROTULO_TIPO_FRASE[t] ?? t).join(" · ")}</span>
      </p>
      <p className="frase__texto" id={idTexto}>
        {frase.texto}
      </p>
      {frase.por_que ? (
        <p className="frase__porque">
          <span className="rotulo-inline">Por que importa:</span> {frase.por_que}
        </p>
      ) : null}
      <div className="frase__acoes">
        <LinkPainel href={frase.acao.href} className={`botao ${compacta ? "botao--secundario" : "botao--primario"}`} aria-describedby={idTexto}>
          {frase.acao.rotulo}
        </LinkPainel>
        {linkItem ? (
          <LinkPainel href={linkItem} className="link-discreto" aria-describedby={idTexto}>
            Ver o item
          </LinkPainel>
        ) : null}
      </div>
      {temDetalhes ? (
        <details className="divulgacao">
          <summary>
            Fonte e trechos
            {frase.trechos.length ? <span className="divulgacao__conta"> ({frase.trechos.length})</span> : null}
          </summary>
          <div className="divulgacao__corpo">
            {frase.fonte ? (
              <Fonte
                nome={frase.fonte.nome}
                papel={frase.fonte.papel}
                capturadoEm={frase.fonte.capturado_em}
                url={frase.fonte.url}
              />
            ) : null}
            <ListaTrechos trechos={frase.trechos} />
          </div>
        </details>
      ) : null}
    </article>
  );
}
