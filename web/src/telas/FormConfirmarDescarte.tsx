import { api } from "../api/api";
import type { ResultadoDecisao } from "../api/modelos";
import { FormJustificativa } from "../componentes/FormJustificativa";

type Props = {
  itemId: string;
  /** `avaliacao_id` exibido (controle de conflito). */
  avaliacaoId: string;
  aoConcluir: (r: ResultadoDecisao) => void;
  aoRecarregar: () => void;
};

/** Confirmar o descarte de um item sinalizado (permissão `reclassificar`). */
export function FormConfirmarDescarte({ itemId, avaliacaoId, aoConcluir, aoRecarregar }: Props) {
  return (
    <FormJustificativa
      titulo="Confirmar o descarte"
      nota="O item continua descartado e não volta a ser sinalizado, a menos que a data mude."
      rotuloBotao="Confirmar descarte"
      dica="Diga por que o descarte se mantém."
      enviar={(justificativa) => api.confirmarDescarte(itemId, { avaliacao_id: avaliacaoId, justificativa })}
      aoConcluir={aoConcluir}
      aoRecarregar={aoRecarregar}
      textoConflito="O item mudou desde que você o abriu. Recarregue a lista antes de decidir."
      rotuloRecarregar="Recarregar a lista"
    />
  );
}
