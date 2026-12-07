import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BarraAtualizacao } from "../componentes/BarraAtualizacao";
import { Logo } from "../componentes/Logo";
import { usarSessao, pode } from "../util/sessao";
import { TELAS_ANTIGAS } from "../util/rotas";
import { definirTema, temaEfetivo, type Tema } from "../util/tema";

const ROTULO_PERFIL: Record<string, string> = { administradora: "Administradora", leitura: "Leitura" };

function BotaoTema() {
  const [tema, setTema] = useState<Tema>(() => temaEfetivo());
  const escuro = tema === "escuro";
  return (
    <button
      type="button"
      className="cabecalho__botao"
      aria-pressed={escuro}
      onClick={() => {
        const novo: Tema = escuro ? "claro" : "escuro";
        definirTema(novo);
        setTema(novo);
      }}
    >
      Tema escuro
    </button>
  );
}

/** Move o foco para o h1 a cada troca de rota (não na primeira carga, para não roubar o foco). */
function usarFocoNoTitulo() {
  const local = useLocation();
  const primeira = useRef(true);
  useEffect(() => {
    if (primeira.current) {
      primeira.current = false;
      return;
    }
    const h1 = document.querySelector<HTMLElement>("main h1");
    h1?.focus();
  }, [local.pathname, local.search]);
}

export function Casca() {
  const sessao = usarSessao();
  usarFocoNoTitulo();

  return (
    <div className="app">
      <a className="pular-conteudo" href="#conteudo">
        Pular para o conteúdo
      </a>
      {sessao.demo ? (
        <div className="faixa-demo" role="note">
          Ambiente de demonstração · dados fictícios
        </div>
      ) : null}

      <header className="cabecalho">
        <div className="cabecalho__interno">
          <Logo fundo="navy" />
          <div className="cabecalho__acoes">
            <p className="cabecalho__usuario">
              <span>{sessao.nome}</span>
              <span className="cabecalho__perfil">{ROTULO_PERFIL[sessao.perfil] ?? sessao.perfil}</span>
            </p>
            <BotaoTema />
            <form method="post" action="/sair" className="cabecalho__sair">
              <input type="hidden" name="csrf_token" value={sessao.csrf_token} />
              <button type="submit" className="cabecalho__botao">
                Sair
              </button>
            </form>
          </div>
        </div>
      </header>

      <nav className="navegacao" aria-label="Principal">
        <div className="navegacao__interno">
          <ul className="navegacao__lista">
            <li>
              <NavLink to="/" end className="navegacao__link">
                Início
              </NavLink>
            </li>
            <li>
              <NavLink to="/painel" className="navegacao__link">
                Painel
              </NavLink>
            </li>
            <li>
              <NavLink to="/feed" className="navegacao__link">
                Feed
              </NavLink>
            </li>
            <li>
              <NavLink to="/descartados" className="navegacao__link">
                Descartados
              </NavLink>
            </li>
          </ul>
          <ul className="navegacao__lista navegacao__lista--antigas" aria-label="Telas atuais">
            {TELAS_ANTIGAS.filter((t) => !t.permissao || pode(sessao, t.permissao)).map((t) => (
              <li key={t.href}>
                <a href={t.href} className="navegacao__link navegacao__link--antiga">
                  {t.rotulo}
                </a>
              </li>
            ))}
          </ul>
        </div>
      </nav>

      <div className="faixa-estado">
        <BarraAtualizacao />
      </div>

      <main id="conteudo" className="conteudo" tabIndex={-1}>
        <Outlet />
      </main>

      <footer className="rodape">
        <p>ClearIT · Painel Tributário · uso interno do time fiscal</p>
      </footer>
    </div>
  );
}
