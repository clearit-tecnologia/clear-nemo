// Tema claro/escuro. Usa o mesmo cookie das telas Jinja (`painel_tema`), para a escolha valer nos dois lados.
export type Tema = "claro" | "escuro";

const COOKIE = "painel_tema";
const UM_ANO = 60 * 60 * 24 * 365;

export function temaGravado(): Tema | null {
  const m = /(?:^|;\s*)painel_tema=(claro|escuro)/.exec(document.cookie);
  return m ? (m[1] as Tema) : null;
}

export function temaEfetivo(): Tema {
  const t = document.documentElement.getAttribute("data-tema");
  if (t === "claro" || t === "escuro") return t;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "escuro" : "claro";
}

export function aplicarTemaInicial(): void {
  const t = temaGravado();
  if (t) document.documentElement.setAttribute("data-tema", t);
}

export function definirTema(t: Tema): void {
  document.documentElement.setAttribute("data-tema", t);
  const seguro = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${COOKIE}=${t}; Path=/; Max-Age=${UM_ANO}; SameSite=Lax${seguro}`;
}
