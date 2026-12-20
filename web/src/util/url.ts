// Regra única de URL segura do front (espelha `destino_seguro` em src/painel/web/rotas/acesso.py).
// O navegador remove tab e quebra de linha da URL ("/\t/evil" vira "//evil") e trata "\" como "/",
// por isso qualquer caractere de controle ou barra invertida recusa a URL inteira.

const PROIBIDOS = /[\x00-\x1f\x7f\\]/;

/** Caminho interno do painel: começa com uma `/`, sem `//`, sem `\` e sem caractere de controle. */
export function caminhoInterno(url: string | null | undefined): string | null {
  if (!url || PROIBIDOS.test(url) || !url.startsWith("/") || url.startsWith("//")) return null;
  return url;
}

/** URL externa absoluta: só `https://` (ou `http://` quando `aceitaHttp`), com host e sem controle/`\`. */
export function urlExterna(url: string | null | undefined, aceitaHttp = false): string | null {
  if (!url || PROIBIDOS.test(url)) return null;
  const re = aceitaHttp ? /^https?:\/\/[^\s/?#]/i : /^https:\/\/[^\s/?#]/i;
  return re.test(url) ? url : null;
}

/**
 * Endereço fictício (TLD reservado `.invalid`, RFC 2606): usado pelos dados da demonstração e nunca resolve.
 * Quem mostra a fonte não deve virar link externo para ele; o documento fica no próprio painel.
 */
export function urlFicticia(url: string | null | undefined): boolean {
  if (!url) return false;
  let host: string;
  try {
    host = new URL(url).hostname.toLowerCase();
  } catch {
    return false;
  }
  host = host.replace(/\.$/, "");
  return host === "invalid" || host.endsWith(".invalid");
}

/** Nota exibida no lugar do link quando o endereço da fonte é fictício. */
export const NOTA_FICTICIA = "Documento fictício da demonstração: não existe no site oficial.";
