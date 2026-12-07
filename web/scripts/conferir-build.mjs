// Confere o index.html do build contra a CSP estrita do servidor:
// nenhum <script> sem src, nenhum <style>, nenhum atributo style="" ou on*="", nenhuma URL data: ou externa.
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const saida = join(dirname(fileURLToPath(import.meta.url)), "../../src/painel/web/estatico/app");
const html = readFileSync(join(saida, "index.html"), "utf8");
const problemas = [];

for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
  if (!/\bsrc=/.test(m[1] ?? "") || (m[2] ?? "").trim()) problemas.push("script inline: " + m[0].slice(0, 80));
}
if (/<style\b/i.test(html)) problemas.push("<style> inline");
if (/\sstyle\s*=/i.test(html)) problemas.push('atributo style=""');
if (/\son[a-z]+\s*=/i.test(html)) problemas.push("handler on*= inline");
if (/(src|href)\s*=\s*["']?(https?:)?\/\//i.test(html)) problemas.push("URL externa (CDN) no index.html");

const css = readdirSync(join(saida, "assets")).filter((f) => f.endsWith(".css"));
for (const f of css) {
  if (/url\(\s*["']?data:/i.test(readFileSync(join(saida, "assets", f), "utf8"))) problemas.push(`data: em ${f}`);
}

if (problemas.length) {
  console.error("Build fora da CSP:\n- " + problemas.join("\n- "));
  process.exit(1);
}
console.log("index.html do build sem script/style inline, sem data: nas folhas de estilo e sem CDN.");
