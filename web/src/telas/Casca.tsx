import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BarraAtualizacao } from "../componentes/BarraAtualizacao";
import { api, caminhoSeguro, ENTRAR, ErroApi, navegador } from "../api/api";
import { Logo } from "../componentes/Logo";
import { NOMES_TELA } from "../util/rotulos";
import { usarSessao, pode } from "../util/sessao";
import { definirTema, temaEfetivo, type Tema } from "../util/tema";

type ItemNavegacao = { rotulo: string; para: string; permissao?: string };
type GrupoNavegacao = { grupo: string; id: string; itens: ReadonlyArray<ItemNavegacao> };
type EntradaNavegacao = ItemNavegacao | GrupoNavegacao;

/**
 * Menu com nomes de negócio do time fiscal (decisão de 21/12/2026); as rotas não mudam. Os rótulos vêm de
 * NOMES_TELA, os mesmos dos títulos das páginas. A Auditoria saiu do menu (a rota /auditoria continua existindo).
 */
const NAVEGACAO: ReadonlyArray<EntradaNavegacao> = [
  { rotulo: NOMES_TELA.inicio, para: "/" },
  { rotulo: NOMES_TELA.painel, para: "/painel" },
  { rotulo: NOMES_TELA.novidades, para: "/feed" },
  { rotulo: NOMES_TELA.descartados, para: "/descartados" },
  { rotulo: NOMES_TELA.revisao, para: "/revisao" },
  { rotulo: NOMES_TELA.acoes, para: "/acoes" },
  { rotulo: NOMES_TELA.alertas, para: "/alertas" },
  { rotulo: NOMES_TELA.chat, para: "/chat", permissao: "usar_chatbot" },
  {
    grupo: NOMES_TELA.configuracao,
    id: "nav-configuracao-fiscal",
    itens: [
      { rotulo: NOMES_TELA.perfil, para: "/perfil", permissao: "ver" },
      { rotulo: NOMES_TELA.mapa, para: "/mapa", permissao: "ver" },
      { rotulo: NOMES_TELA.referencias, para: "/referencias", permissao: "ver" },
    ],
  },
];

function ehGrupo(e: EntradaNavegacao): e is GrupoNavegacao {
  return "grupo" in e;
}

/** Mesma regra de ativo do NavLink (sem `end`): a rota ou qualquer sub-rota. */
function rotaDentro(pathname: string, para: string): boolean {
  return pathname === para || pathname.startsWith(`${para}/`);
}

/** Seta do botão do grupo; gira quando aberto. Herda currentColor. */
function IconeSeta() {
  return (
    <svg className="navegacao__seta" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
      <path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/**
 * Grupo da navegação no padrão disclosure (WAI-ARIA APG "Disclosure Navigation"): botão com aria-expanded e
 * aria-controls que mostra/esconde uma lista comum de links (sem role=menu, Tab percorre os links). Esc fecha e
 * devolve o foco ao botão; fecha ao clicar fora, quando o foco sai do grupo e ao trocar de rota. O botão fica
 * destacado quando a rota atual é de um dos itens.
 */
function GrupoNav({ grupo, itens }: { grupo: GrupoNavegacao; itens: ReadonlyArray<ItemNavegacao> }) {
  const local = useLocation();
  const [aberto, setAberto] = useState(false);
  const raiz = useRef<HTMLLIElement>(null);
  const botao = useRef<HTMLButtonElement>(null);
  const ativo = itens.some((i) => rotaDentro(local.pathname, i.para));

  useEffect(() => {
    setAberto(false);
  }, [local.pathname, local.search]);

  useEffect(() => {
    if (!aberto) return;
    function fora(ev: MouseEvent) {
      if (raiz.current && !raiz.current.contains(ev.target as Node)) setAberto(false);
    }
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);

  return (
    <li
      ref={raiz}
      className={`navegacao__grupo${aberto ? " navegacao__grupo--aberto" : ""}`}
      onKeyDown={(ev) => {
        if (ev.key === "Escape" && aberto) {
          ev.preventDefault();
          setAberto(false);
          botao.current?.focus();
        }
      }}
      onBlur={(ev) => {
        if (aberto && ev.relatedTarget && !ev.currentTarget.contains(ev.relatedTarget as Node)) setAberto(false);
      }}
    >
      <button
        ref={botao}
        type="button"
        className={`navegacao__link navegacao__botao${ativo ? " navegacao__botao--ativo" : ""}`}
        aria-expanded={aberto}
        aria-controls={grupo.id}
        onClick={() => setAberto((a) => !a)}
      >
        {grupo.grupo}
        <IconeSeta />
      </button>
      <ul id={grupo.id} className="navegacao__sublista" hidden={!aberto}>
        {itens.map((n) => (
          <li key={n.para}>
            <NavLink to={n.para} className="navegacao__sublink" onClick={() => setAberto(false)}>
              {n.rotulo}
            </NavLink>
          </li>
        ))}
      </ul>
    </li>
  );
}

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
            {NAVEGACAO.map((n) => {
              const visivel = (i: ItemNavegacao) => !i.permissao || pode(sessao, i.permissao);
              if (ehGrupo(n)) {
                const itens = n.itens.filter(visivel);
                return itens.length ? <GrupoNav key={n.id} grupo={n} itens={itens} /> : null;
              }
              return visivel(n) ? (
                <li key={n.para}>
                  <NavLink to={n.para} end={n.para === "/"} className="navegacao__link">
                    {n.rotulo}
                  </NavLink>
                </li>
              ) : null;
            })}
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
