import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api, caminhoSeguro, ErroApi, navegador } from "../api/api";
import type { Entrada } from "../api/modelos";
import { Carregando, EstadoErro } from "../componentes/Estados";
import { Logo } from "../componentes/Logo";
import { DecoracaoMar } from "../componentes/Mar";
import { usarTituloDocumento } from "../util/titulo";
import { usarRecurso } from "../util/usarRecurso";

const INICIO = "/app";

/** Destino depois de entrar: só caminho interno ("/..." e nunca "//" ou "/\\"); senão, o início. */
export function destinoSeguro(d: string | null | undefined): string {
  return caminhoSeguro(d) ?? INICIO;
}

type Campo = "usuario" | "senha";
type Erros = Partial<Record<Campo | "geral", string>>;

/**
 * Tela de entrada (/app/entrar), pública. A senha não vai para o estado do React: o campo é não controlado,
 * o valor é lido só no envio e o campo é limpo depois de qualquer erro.
 */
export function Entrar() {
  usarTituloDocumento("Entrar");
  const [params] = useSearchParams();
  const destinoPedido = params.get("destino");
  const saiu = params.get("msg") === "saiu";
  const { recurso, recarregar } = usarRecurso((s) => api.entrada(destinoPedido, s), `entrada|${destinoPedido ?? ""}`);
  const [erros, setErros] = useState<Erros>({});
  const [enviando, setEnviando] = useState(false);
  const b = useId();
  const refUsuario = useRef<HTMLInputElement>(null);
  const refSenha = useRef<HTMLInputElement>(null);
  const e: Entrada | null = recurso.estado === "ok" ? recurso.dados : null;

  useEffect(() => {
    if (e?.ja_autenticado) navegador.ir(destinoSeguro(e.destino));
  }, [e]);

  function focarPrimeiro(x: Erros) {
    if (x.usuario) refUsuario.current?.focus();
    else if (x.senha) refSenha.current?.focus();
  }

  async function enviar(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    if (!e || enviando) return;
    const usuario = refUsuario.current?.value.trim() ?? "";
    const local: Erros = {};
    if (!usuario) local.usuario = "Informe o usuário.";
    if (!refSenha.current?.value) local.senha = "Informe a senha.";
    if (local.usuario || local.senha) {
      setErros(local);
      focarPrimeiro(local);
      return;
    }
    setErros({});
    setEnviando(true);
    try {
      const r = await api.entrar({ usuario, senha: refSenha.current?.value ?? "", destino: e.destino }, e.csrf ?? "");
      if (refSenha.current) refSenha.current.value = "";
      navegador.ir(destinoSeguro(r.destino));
    } catch (x) {
      if (refSenha.current) refSenha.current.value = "";
      let novo: Erros;
      if (x instanceof ErroApi && x.status === 401) {
        novo = { geral: "Usuário ou senha inválidos. Confira e tente de novo.", usuario: "Confira o usuário.", senha: "Digite a senha de novo." };
      } else if (x instanceof ErroApi && x.status === 429) {
        novo = { geral: x.message || "Muitas tentativas sem sucesso. Aguarde alguns minutos e tente de novo." };
      } else if (x instanceof ErroApi && x.status === 403) {
        novo = { geral: "A página de entrada expirou. Carregamos uma nova; tente de novo." };
        recarregar();
      } else if (x instanceof ErroApi && x.status === 422) {
        novo = { geral: "Confira os campos destacados.", usuario: x.campos.usuario, senha: x.campos.senha };
      } else {
        novo = { geral: x instanceof ErroApi ? x.message : "Não foi possível entrar agora. Tente de novo." };
      }
      setErros(novo);
      if (novo.usuario || novo.senha) focarPrimeiro(novo);
    } finally {
      setEnviando(false);
    }
  }

  const descr = (c: Campo) => (erros[c] ? `${b}-${c}-erro` : undefined);
  const demo = e?.provedor === "teste";

  return (
    <main id="conteudo" className="entrada">
      <div className="entrada__cartao">
        <div className="entrada__topo">
          <DecoracaoMar variante="entrada" />
          <Logo fundo="claro" link={false} grande />
          <h1 className="entrada__titulo" tabIndex={-1}>
            Entrar
          </h1>
          <p className="entrada__sub">Acompanhe as normas da reforma tributária com o time fiscal.</p>
        </div>

        <div className="entrada__corpo">
          {saiu ? (
            <p className="mensagem mensagem--sucesso" role="status">
              Você saiu do painel. Até a próxima!
            </p>
          ) : null}
          {demo ? (
            <p className="entrada__demo" role="note">
              Ambiente de demonstração: use só as credenciais de teste combinadas com o time.
            </p>
          ) : null}

          <div aria-live="assertive" aria-atomic="true" className="entrada__erros">
            {erros.geral ? <p className="mensagem mensagem--erro">{erros.geral}</p> : null}
          </div>

          {recurso.estado === "carregando" || e?.ja_autenticado ? <Carregando texto="Preparando a entrada…" esqueleto={false} /> : null}
          {recurso.estado === "erro" ? <EstadoErro erro={recurso.erro} aoTentarDeNovo={recarregar} /> : null}

          {e && !e.ja_autenticado ? (
            <form className="formulario" onSubmit={enviar} noValidate>
              <div className="campo">
                <label htmlFor={`${b}-usuario`}>Usuário</label>
                <input
                  id={`${b}-usuario`}
                  ref={refUsuario}
                  name="username"
                  type="text"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  maxLength={200}
                  required
                  aria-invalid={erros.usuario ? true : undefined}
                  aria-describedby={descr("usuario")}
                />
                {erros.usuario ? (
                  <p className="campo__erro" id={`${b}-usuario-erro`}>
                    {erros.usuario}
                  </p>
                ) : null}
              </div>
              <div className="campo">
                <label htmlFor={`${b}-senha`}>Senha</label>
                <input
                  id={`${b}-senha`}
                  ref={refSenha}
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  maxLength={1024}
                  required
                  aria-invalid={erros.senha ? true : undefined}
                  aria-describedby={descr("senha")}
                />
                {erros.senha ? (
                  <p className="campo__erro" id={`${b}-senha-erro`}>
                    {erros.senha}
                  </p>
                ) : null}
              </div>
              <button type="submit" className="botao botao--primario entrada__botao" disabled={enviando}>
                {enviando ? "Entrando…" : "Entrar"}
              </button>
            </form>
          ) : null}
        </div>
      </div>
      <p className="entrada__rodape">Nemo · ClearIT · uso interno do time fiscal</p>
    </main>
  );
}
