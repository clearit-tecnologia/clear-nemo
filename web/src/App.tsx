import { Route, Routes } from "react-router-dom";
import { api, definirCsrf } from "./api/api";
import { Carregando, EstadoErro } from "./componentes/Estados";
import { AcaoDetalhe } from "./telas/AcaoDetalhe";
import { Acoes } from "./telas/Acoes";
import { AlertaDetalhe } from "./telas/AlertaDetalhe";
import { Alertas } from "./telas/Alertas";
import { Chat } from "./telas/Chat";
import { GerarAcoes } from "./telas/GerarAcoes";
import { Revisao } from "./telas/Revisao";
import { RevisaoDetalhe } from "./telas/RevisaoDetalhe";
import { Casca } from "./telas/Casca";
import { Descartados } from "./telas/Descartados";
import { Entrar } from "./telas/Entrar";
import { DetalheItem } from "./telas/DetalheItem";
import { Feed } from "./telas/Feed";
import { Inicio } from "./telas/Inicio";
import { NaoEncontrada } from "./telas/NaoEncontrada";
import { Painel } from "./telas/Painel";
import { PrioridadesPagina } from "./telas/PrioridadesPagina";
import { Pendencia } from "./telas/Pendencia";
import { TemaNovidades } from "./telas/TemaNovidades";
import { Vigencias } from "./telas/Vigencias";
import { ZonaFrancaPagina } from "./telas/ZonaFrancaPagina";
import { ContextoSessao } from "./util/sessao";
import { usarRecurso } from "./util/usarRecurso";

/** Rotas da SPA (relativas ao basename /app). Usado com BrowserRouter no app e MemoryRouter nos testes. */
export function App() {
  return (
    <Routes>
      {/* A entrada é pública: não carrega a sessão. */}
      <Route path="entrar" element={<Entrar />} />
      <Route path="*" element={<AreaLogada />} />
    </Routes>
  );
}

/** Tudo o que exige sessão: carrega /api/sessao (401 leva para /app/entrar?destino=...). */
function AreaLogada() {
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
        <h1 className="titulo-pagina">Nemo</h1>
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
          <Route path="temas/:codigo" element={<TemaNovidades />} />
          <Route path="prioridades" element={<PrioridadesPagina />} />
          <Route path="vigencias" element={<Vigencias />} />
          <Route path="pendencias/:tipo" element={<Pendencia />} />
          <Route path="zona-franca" element={<ZonaFrancaPagina />} />
          <Route path="descartados" element={<Descartados />} />
          <Route path="itens/:id" element={<DetalheItem />} />
          <Route path="revisao" element={<Revisao />} />
          <Route path="revisao/:id" element={<RevisaoDetalhe />} />
          <Route path="revisao/:id/gerar-acoes" element={<GerarAcoes />} />
          <Route path="acoes" element={<Acoes />} />
          <Route path="acoes/:id" element={<AcaoDetalhe />} />
          <Route path="alertas" element={<Alertas />} />
          <Route path="alertas/:id" element={<AlertaDetalhe />} />
          <Route path="chat" element={<Chat />} />
          <Route path="*" element={<NaoEncontrada />} />
        </Route>
      </Routes>
    </ContextoSessao.Provider>
  );
}
