import { Route, Routes } from "react-router-dom";
import { api, definirCsrf } from "./api/api";
import { Carregando, EstadoErro } from "./componentes/Estados";
import { Casca } from "./telas/Casca";
import { Descartados } from "./telas/Descartados";
import { DetalheItem } from "./telas/DetalheItem";
import { Feed } from "./telas/Feed";
import { Inicio } from "./telas/Inicio";
import { NaoEncontrada } from "./telas/NaoEncontrada";
import { Painel } from "./telas/Painel";
import { ContextoSessao } from "./util/sessao";
import { usarRecurso } from "./util/usarRecurso";

/** Rotas da SPA (relativas ao basename /app). Usado com BrowserRouter no app e MemoryRouter nos testes. */
export function App() {
  const { recurso, recarregar } = usarRecurso(async (s) => {
    const sessao = await api.sessao(s);
    definirCsrf(sessao.csrf_token);
    return sessao;
  }, "sessao");

  if (recurso.estado === "carregando") {
    return (
      <main id="conteudo" className="conteudo conteudo--inicial">
        <Carregando texto="Carregando o painel…" />
      </main>
    );
  }
  if (recurso.estado === "erro") {
    return (
      <main id="conteudo" className="conteudo conteudo--inicial">
        <h1 className="titulo-pagina">Painel Tributário</h1>
        <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} />
      </main>
    );
  }

  return (
    <ContextoSessao.Provider value={recurso.dados}>
      <Routes>
        <Route element={<Casca />}>
          <Route index element={<Inicio />} />
          <Route path="painel" element={<Painel />} />
          <Route path="feed" element={<Feed />} />
          <Route path="descartados" element={<Descartados />} />
          <Route path="itens/:id" element={<DetalheItem />} />
          <Route path="*" element={<NaoEncontrada />} />
        </Route>
      </Routes>
    </ContextoSessao.Provider>
  );
}
