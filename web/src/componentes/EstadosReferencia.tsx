import type { ErroApi } from "../api/api";
import { EstadoErro } from "./Estados";

/** Erro de carga das telas de referência: o 503 é a fonte das tabelas fora do ar (com "Tentar de novo"). */
export function ErroReferencia({ erro, aoTentarDeNovo }: { erro: ErroApi; aoTentarDeNovo: () => void }) {
  if (erro.status !== 503) return <EstadoErro erro={erro} aoTentarDeNovo={aoTentarDeNovo} />;
  return (
    <div className="estado estado--erro" role="alert">
      <p className="estado__titulo">Fonte indisponível</p>
      <p>A fonte das tabelas de referência não respondeu agora. Os dados continuam guardados; tente de novo em instantes.</p>
      <button type="button" className="botao botao--secundario" onClick={aoTentarDeNovo}>
        Tentar de novo
      </button>
    </div>
  );
}

/** Sem a permissão do dado individualizado: a tela nem consulta a API. */
export function SemAcessoIndividual() {
  return (
    <div className="estado estado--erro" role="alert">
      <p className="estado__titulo">Sem permissão</p>
      <p>Os dados individualizados das tabelas de referência (CNPJ e razão social) são restritos às administradoras.</p>
    </div>
  );
}
