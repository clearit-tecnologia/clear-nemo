import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { DocumentoPerfil as Documento, Presumido, RotulosPerfil } from "../api/modelos";
import { ListaChips, SeloSePresumido } from "./Presumidos";
import { SeloTom } from "./Selos";

export const PRESUMIDO_PERFIL = "003-d010-perfil";
export const PRESUMIDO_EXCLUSOES = "003-d004-exclusoes";

type Props = {
  documento: Documento;
  rotulos: RotulosPerfil;
  presumidos: Presumido[];
  /** Seções com link "Editar" (vazio na versão histórica ou sem permissão). */
  editaveis?: string[];
  /** Seções que mudaram em relação à versão anterior (selo "Alterada nesta versão"). */
  alteradas?: string[];
};

function Secao({
  secao,
  titulo,
  extra,
  editavel,
  alterada,
  children,
}: {
  secao: string;
  titulo: string;
  extra?: ReactNode;
  editavel: boolean;
  alterada: boolean;
  children: ReactNode;
}) {
  const id = `perfil-${secao}`;
  return (
    <section className={`secao cartao${alterada ? " secao--alterada" : ""}`} aria-labelledby={id}>
      <div className="secao__cabeca">
        <h2 id={id} tabIndex={-1}>
          {titulo}
        </h2>
        {extra}
        {alterada ? <SeloTom rotulo="Alterada nesta versão" tom="info" /> : null}
        {editavel ? (
          <Link className="botao botao--secundario" to={`/perfil/editar/${secao}`}>
            Editar{" "}<span className="sr-only">{titulo.toLowerCase()}</span>
          </Link>
        ) : null}
      </div>
      {children}
    </section>
  );
}

/** As cinco seções do Perfil Fiscal (spec 003 §5.1). Empresa e operações são só leitura. */
export function DocumentoPerfil({ documento: doc, rotulos, presumidos, editaveis = [], alteradas = [] }: Props) {
  const emp = doc.empresa;
  const props = (secao: string) => ({ secao, editavel: editaveis.includes(secao), alterada: alteradas.includes(secao) });
  const titulo = (secao: string, padrao: string) => rotulos.secoes[secao] ?? padrao;

  return (
    <>
      <Secao {...props("empresa")} titulo={titulo("empresa", "Empresa")}>
        <p className="nota">Somente leitura: texto aprovado pelo fiscal.</p>
        <dl className="pares">
          <div>
            <dt>Regime</dt>
            <dd>{rotulos.regimes[emp.regime] ?? emp.regime}</dd>
          </div>
          <div>
            <dt>Optante do Simples</dt>
            <dd>{emp.optante_simples ? "Sim" : "Não"}</dd>
          </div>
          <div>
            <dt>Regras de emissão do Simples</dt>
            <dd>{emp.simples.emissao === "interessa" ? "Interessam" : "Não interessam"}</dd>
          </div>
          <div>
            <dt>Recebimento de notas do Simples</dt>
            <dd>{emp.simples.recebimento === "interessa" ? "Interessa" : "Não interessa"}</dd>
          </div>
          <div>
            <dt>Matriz</dt>
            <dd>{emp.matriz_uf}</dd>
          </div>
        </dl>
        {emp.texto ? <p>{emp.texto}</p> : null}
      </Secao>

      <Secao {...props("operacoes")} titulo={titulo("operacoes", "Operações")}>
        <div className="tabela-rolavel" role="region" aria-label="Tabela de operações" tabIndex={0}>
          <table className="tabela">
            <caption className="sr-only">Operações da ClearIT</caption>
            <thead>
              <tr>
                <th scope="col">Operação</th>
                <th scope="col">Documento</th>
                <th scope="col">Código</th>
              </tr>
            </thead>
            <tbody>
              {doc.operacoes.map((o) => (
                <tr key={o.codigo}>
                  <td>{o.descricao}</td>
                  <td>{rotulos.documentos[o.documento] ?? o.documento}</td>
                  <td>
                    <code>{o.codigo}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Secao>

      <Secao {...props("temas")} titulo={titulo("temas", "Temas")}>
        <p className="nota">
          Palavras-chave usadas na camada 1 do filtro de relevância. Tema nunca é apagado, só desativado.{" "}
          <SeloSePresumido id={PRESUMIDO_PERFIL} presumidos={presumidos} />
        </p>
        <div className="tabela-rolavel" role="region" aria-label="Tabela de temas" tabIndex={0}>
          <table className="tabela">
            <caption className="sr-only">Temas do perfil</caption>
            <thead>
              <tr>
                <th scope="col">Tema</th>
                <th scope="col">Situação</th>
                <th scope="col">Palavras-chave</th>
              </tr>
            </thead>
            <tbody>
              {doc.temas.map((t) => (
                <tr key={t.codigo}>
                  <td>
                    {t.nome} <code>{t.codigo}</code>
                  </td>
                  <td>{t.ativo ? <SeloTom rotulo="Ativo" tom="ok" /> : <SeloTom rotulo="Desativado" tom="neutro" />}</td>
                  <td>
                    <ListaChips itens={t.palavras_chave} rotulo={`Palavras-chave de ${t.nome}`} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Secao>

      <Secao
        {...props("exclusoes")}
        titulo={titulo("exclusoes", "Lista de exclusão")}
        extra={<SeloSePresumido id={PRESUMIDO_EXCLUSOES} presumidos={presumidos} />}
      >
        <p className="nota">
          Itens só destes temas são descartados como “não se aplica”. A lista nunca vence a trilha Zona Franca.{" "}
          <SeloSePresumido id={PRESUMIDO_PERFIL} presumidos={presumidos} />
        </p>
        {doc.exclusoes.length ? (
          <div className="tabela-rolavel" role="region" aria-label="Tabela da lista de exclusão" tabIndex={0}>
            <table className="tabela">
              <caption className="sr-only">Lista de exclusão</caption>
              <thead>
                <tr>
                  <th scope="col">Exclusão</th>
                  <th scope="col">Código</th>
                  <th scope="col">Palavras-chave</th>
                </tr>
              </thead>
              <tbody>
                {doc.exclusoes.map((x) => (
                  <tr key={x.codigo}>
                    <td>{x.nome}</td>
                    <td>
                      <code>{x.codigo}</code>
                    </td>
                    <td>
                      <ListaChips itens={x.palavras_chave} rotulo={`Palavras-chave de ${x.nome}`} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="nota">Nenhuma exclusão cadastrada.</p>
        )}
      </Secao>

      <Secao {...props("trilha_zona_franca")} titulo={titulo("trilha_zona_franca", "Trilha Zona Franca")}>
        <p className="nota">
          Termos que levam o item à trilha Zona Franca (relevância alta).{" "}
          <SeloSePresumido id={PRESUMIDO_PERFIL} presumidos={presumidos} />
        </p>
        <ListaChips itens={doc.trilha_zona_franca.termos} rotulo="Termos da trilha Zona Franca" />
      </Secao>
    </>
  );
}
