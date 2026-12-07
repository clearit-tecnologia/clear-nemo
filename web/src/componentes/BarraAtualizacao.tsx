import { api } from "../api/api";
import { dataHora, plural } from "../util/formato";
import { usarRecurso } from "../util/usarRecurso";

/** "Atualizado em …" e o aviso de fonte com falha (GET /api/estado). Falha aqui não derruba a tela. */
export function BarraAtualizacao() {
  const { recurso } = usarRecurso((s) => api.estado(s), "estado");
  if (recurso.estado !== "ok") return <div className="barra-atualizacao" aria-hidden="true" />;
  const a = recurso.dados.atualizacao;
  return (
    <div className="barra-atualizacao">
      <p>
        {a.atualizado_em ? (
          <>
            Atualizado em <time dateTime={a.atualizado_em}>{dataHora(a.atualizado_em)}</time>
          </>
        ) : (
          "Ainda sem coleta concluída"
        )}
      </p>
      {a.ha_fonte_com_falha ? (
        <p className="barra-atualizacao__falha" role="status">
          <span className="selo-alerta">Atenção</span>{" "}
          {plural(a.fontes_com_falha, "fonte com falha na coleta", "fontes com falha na coleta")}; o que vem delas pode estar
          desatualizado.
        </p>
      ) : null}
    </div>
  );
}
