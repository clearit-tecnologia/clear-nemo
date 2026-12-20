import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BarraAtualizacao } from "../componentes/BarraAtualizacao";
import { api, caminhoSeguro, ENTRAR, ErroApi, navegador } from "../api/api";
import { Logo } from "../componentes/Logo";
import { usarSessao, pode } from "../util/sessao";
import { definirTema, temaEfetivo, type Tema } from "../util/tema";

const NAVEGACAO: ReadonlyArray<{ rotulo: string; para: string; permissao?: string }> = [
  { rotulo: "Início", para: "/" },
  { rotulo: "Painel", para: "/painel" },
  { rotulo: "Feed", para: "/feed" },
  { rotulo: "Descartados", para: "/descartados" },
  { rotulo: "Diagnósticos", para: "/revisao" },
  { rotulo: "Plano de ação", para: "/acoes" },
  { rotulo: "Alertas", para: "/alertas" },
  { rotulo: "Chatbot", para: "/chat", permissao: "usar_chatbot" },
  { rotulo: "Perfil Fiscal", para: "/perfil", permissao: "ver" },
  { rotulo: "Mapa de Benefícios", para: "/mapa", permissao: "ver" },
  { rotulo: "Referências", para: "/referencias", permissao: "ver" },
  { rotulo: "Auditoria", para: "/auditoria", permissao: "ver_auditoria" },
];

const ROTULO_PERFIL: Record<string, string> = { administradora: "Administradora", leitura: "Leitura" };

/** Lua (no tema claro: leva ao escuro). Herda currentColor. */
function IconeLua() {
  return (
    <svg className="cabecalho__icone" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
      <path
        d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** Sol (no tema escuro: leva ao claro). Herda currentColor. */
function IconeSol() {
  return (
    <svg className="cabecalho__icone" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
      <g fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
      </g>
    </svg>
  );
}

/**
 * Botão de alternância do tema escuro. O nome acessível é estável ("Tema escuro") e o estado vem de
 * aria-pressed (padrão WAI-ARIA para toggle: o rótulo não muda com o estado). O title descreve a ação
 * para quem usa mouse, já que o botão só mostra o ícone.
 */
function BotaoTema() {
  const [tema, setTema] = useState<Tema>(() => temaEfetivo());
  const escuro = tema === "escuro";
  const acao = escuro ? "Ativar tema claro" : "Ativar tema escuro";
  return (
    <button
      type="button"
      className="cabecalho__botao cabecalho__botao--icone"
      aria-label="Tema escuro"
      aria-pressed={escuro}
      title={acao}
      onClick={() => {
        const novo: Tema = escuro ? "claro" : "escuro";
        definirTema(novo);
        setTema(novo);
      }}
    >
      {escuro ? <IconeSol /> : <IconeLua />}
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
            <BotaoSair />
          </div>
        </div>
      </header>

      <nav className="navegacao" aria-label="Principal">
        <div className="navegacao__interno">
          <ul className="navegacao__lista">
            {NAVEGACAO.filter((n) => !n.permissao || pode(sessao, n.permissao)).map((n) => (
              <li key={n.para}>
                <NavLink to={n.para} end={n.para === "/"} className="navegacao__link">
                  {n.rotulo}
                </NavLink>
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
        <p>Nemo · ClearIT · uso interno do time fiscal</p>
      </footer>
    </div>
  );
}

/** Sai pela API (CSRF da sessão no cabeçalho) e vai para a entrada com o aviso de saída. */
function BotaoSair() {
  const [saindo, setSaindo] = useState(false);
  const [erro, setErro] = useState("");
  async function sair() {
    setSaindo(true);
    setErro("");
    try {
      const r = await api.sair();
      navegador.ir(caminhoSeguro(r.entrar) ?? `${ENTRAR}?msg=saiu`);
    } catch (x) {
      if (!(x instanceof ErroApi && x.status === 401)) {
        setErro(x instanceof ErroApi ? x.message : "Não foi possível sair agora.");
        setSaindo(false);
      }
    }
  }
  return (
    <div className="cabecalho__sair">
      <button type="button" className="cabecalho__botao" onClick={sair} disabled={saindo} aria-describedby={erro ? "erro-sair" : undefined}>
        {saindo ? "Saindo…" : "Sair"}
      </button>
      <span id="erro-sair" className="cabecalho__erro" aria-live="polite">
        {erro}
      </span>
    </div>
  );
}
