"""
Monitor da Reforma Tributária (CBS/IBS) — coletor de mudanças normativas.

O que faz, a cada execução:
  1. Visita as fontes configuradas (portais por scraper, DOU via INLABS).
  2. Detecta mudança por hash do conteúdo normalizado e lista links novos (ex.: PDFs de notas técnicas).
  3. Filtra por palavras-chave de CBS/IBS e grava tudo em SQLite (histórico auditável).
  4. Para itens relevantes, pede à IA um parecer em JSON (efeito, o que fazer, contorno).
  5. Envia alerta para o Microsoft Teams.

Uso:
  python coletor.py            # uma rodada (agende no cron/Airflow a cada 6 h)
  python coletor.py --dou      # inclui o download do DOU do dia via INLABS

Variáveis de ambiente:
  ANTHROPIC_API_KEY   chave da API (parecer de IA; opcional)
  IA_MODEL            modelo (padrão: claude-sonnet-5-5)
  TEAMS_WEBHOOK_URL   webhook do canal do Teams (opcional)
  INLABS_EMAIL / INLABS_SENHA   credenciais gratuitas do INLABS (opcional)

IMPORTANTE: as URLs e seletores das fontes devem ser validados pelo time técnico antes
da produção — portais governamentais mudam de estrutura sem aviso.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
import re
import sqlite3
import time
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

log = logging.getLogger("monitor")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

USER_AGENT = "ClearIT-MonitorReforma/1.0 (+contato: ti@clearit.com.br)"
INTERVALO_POR_DOMINIO_S = 2.0
DB_PATH = os.getenv("MONITOR_DB", "monitor_reforma.db")

PALAVRAS_CHAVE = [
    "cbs", "ibs", "imposto seletivo", "reforma tributária", "lc 214", "lei complementar 214",
    "lc 227", "cclasstrib", "cst ibs", "nota técnica 2025.002", "nt 2025.002", "split payment",
    "comitê gestor", "cgibs", "compras governamentais", "crédito presumido", "nfs-e", "nf-e",
]


@dataclass
class Fonte:
    nome: str
    url: str
    tipo: str = "html"                  # "html" (scraper) ou "rss"
    seletor_links: str = "a[href]"      # onde procurar links de documentos
    filtro_link: str = r""              # regex opcional para links de interesse (ex.: \.pdf$)
    seletor_conteudo: str = "body"      # região da página usada no hash
    tags: list[str] = field(default_factory=list)


# Validar URLs e seletores antes de produção. Revisado em 16/10/2026.
# papel: "oficial" (pode fundamentar parecer) | "complementar" (só dispara busca do ato oficial)
RF_RTC = "https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/reforma-tributaria-do-consumo"
FONTES: list[Fonte] = [
    Fonte("Portal NF-e — Notas Técnicas",
          "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
          filtro_link=r"exibirArquivo|\.pdf", seletor_conteudo="#conteudoDinamico", tags=["nfe"]),
    Fonte("NFS-e Nacional — Documentação técnica",
          "https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica",
          filtro_link=r"\.pdf|nota-tecnica", seletor_conteudo="#content", tags=["nfse"]),
    # Receita — Programa da Reforma Tributária do Consumo (substitui a página genérica de assuntos)
    Fonte("Receita RTC — Legislação", RF_RTC + "/legislacao", seletor_conteudo="#content", tags=["cbs"]),
    Fonte("Receita RTC — Últimas notícias", RF_RTC + "/ultimas-noticias/noticias", seletor_conteudo="#content", tags=["cbs"]),
    Fonte("Receita RTC — Entenda (referência)", RF_RTC + "/entenda", seletor_conteudo="#content", tags=["referencia"]),
    # CGIBS — uma fonte por subpágina normativa
    Fonte("CGIBS — Resoluções", "https://cgibs.gov.br/resolucoes", tags=["ibs"]),
    Fonte("CGIBS — Atos Conjuntos", "https://cgibs.gov.br/atos-conjuntos", tags=["ibs", "cbs"]),
    Fonte("CGIBS — Atos Técnicos Conjuntos", "https://cgibs.gov.br/atos-tecnicos-conjuntos", tags=["ibs", "cbs"]),
    Fonte("CGIBS — Comunicados Oficiais", "https://cgibs.gov.br/comunicados-oficiais", tags=["ibs"]),
    Fonte("CGIBS — Documentos Técnicos", "https://cgibs.gov.br/documentos-tecnicos", tags=["ibs"]),
    # Complementares: só manchete + link; nunca fundamentam parecer
    Fonte("Contábeis — RSS", "https://www.contabeis.com.br/rss", tipo="rss", tags=["complementar"]),
    Fonte("Portal da Reforma Tributária — RSS", "https://www.reformatributaria.com/feed/", tipo="rss", tags=["complementar"]),  # validar URL do feed
]
# Avaliados e fora do escopo (16/10/2026): fórum Contabilidade Facilitada, discursos da Câmara,
# Senado matéria 157233 (PL 2338/2023 — IA), Planalto Lei 14.597/2023 (Lei Geral do Esporte),
# in.gov.br/leis-e-normas (robots.txt bloqueia; usar INLABS), servicos.cgibs.gov.br (login),
# TOTVS TDN (bloqueia robôs; acompanhamento manual se o ERP for TOTVS RM).


# ---------------------------------------------------------------- persistência
def abrir_db(path: str = DB_PATH) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS capturas(
        id INTEGER PRIMARY KEY, fonte TEXT, url TEXT, hash TEXT, capturado_em TEXT, texto TEXT);
    CREATE TABLE IF NOT EXISTS itens(
        id INTEGER PRIMARY KEY, fonte TEXT, titulo TEXT, url TEXT UNIQUE, primeiro_visto TEXT,
        relevante INTEGER, termos TEXT, parecer_json TEXT, revisado INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS falhas(
        id INTEGER PRIMARY KEY, fonte TEXT, quando TEXT, erro TEXT);
    """)
    return con


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- HTTP educado
class Cliente:
    def __init__(self) -> None:
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "pt-BR"})
        self._ultimo: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser] = {}

    def _pode(self, url: str) -> bool:
        base = "{0.scheme}://{0.netloc}".format(urlparse(url))
        if base not in self._robots:
            rp = RobotFileParser()
            try:
                r = self.s.get(base + "/robots.txt", timeout=15)
                rp.parse(r.text.splitlines() if r.ok else [])
            except requests.RequestException:
                rp.parse([])
            self._robots[base] = rp
        return self._robots[base].can_fetch(USER_AGENT, url)

    def get(self, url: str, **kw) -> requests.Response:
        if not self._pode(url):
            raise PermissionError(f"robots.txt não permite {url}")
        dom = urlparse(url).netloc
        espera = INTERVALO_POR_DOMINIO_S - (time.time() - self._ultimo.get(dom, 0))
        if espera > 0:
            time.sleep(espera)
        for tentativa in range(3):
            try:
                r = self.s.get(url, timeout=30, **kw)
                self._ultimo[dom] = time.time()
                r.raise_for_status()
                return r
            except requests.RequestException:
                if tentativa == 2:
                    raise
                time.sleep(2 ** (tentativa + 1))
        raise RuntimeError("inalcançável")


# ---------------------------------------------------------------- análise
def normalizar(texto: str) -> str:
    texto = re.sub(r"\s+", " ", texto).strip().lower()
    # remove datas/horas "de rodapé" que mudam a cada acesso e geram falso positivo
    return re.sub(r"\b\d{2}:\d{2}(:\d{2})?\b", "", texto)


def termos_encontrados(texto: str) -> list[str]:
    t = texto.lower()
    return sorted({p for p in PALAVRAS_CHAVE if p in t})


def coletar_rss(cli: Cliente, con: sqlite3.Connection, f: Fonte) -> list[dict]:
    """Lê um feed RSS/Atom e guarda só manchete + link (fontes complementares)."""
    soup = BeautifulSoup(cli.get(f.url).content, "xml")
    novos = []
    for it in soup.find_all(["item", "entry"]):
        titulo = (it.title.get_text(strip=True) if it.title else "")[:300]
        link_tag = it.find("link")
        href = (link_tag.get("href") or link_tag.get_text(strip=True)) if link_tag else ""
        if not titulo or not href or con.execute("SELECT 1 FROM itens WHERE url=?", (href,)).fetchone():
            continue
        termos = termos_encontrados(titulo)
        con.execute("INSERT INTO itens(fonte,titulo,url,primeiro_visto,relevante,termos) VALUES(?,?,?,?,?,?)",
                    (f.nome, titulo, href, agora(), int(bool(termos)), ",".join(termos)))
        novos.append({"fonte": f.nome, "titulo": titulo, "url": href, "termos": termos, "complementar": True})
    con.commit()
    log.info("%s: %d item(ns) novo(s) no feed", f.nome, len(novos))
    return novos


def coletar_fonte(cli: Cliente, con: sqlite3.Connection, f: Fonte) -> list[dict]:
    if f.tipo == "rss":
        return coletar_rss(cli, con, f)
    r = cli.get(f.url)
    soup = BeautifulSoup(r.text, "html.parser")
    regiao = soup.select_one(f.seletor_conteudo) or soup.body or soup
    texto = regiao.get_text(" ", strip=True)
    if len(texto) < 200:
        # página vazia ou layout mudou: falhar alto em vez de silenciar
        raise ValueError(f"conteúdo muito curto ({len(texto)} caracteres); seletor '{f.seletor_conteudo}' pode ter mudado")

    h = hashlib.sha256(normalizar(texto).encode()).hexdigest()
    ultimo = con.execute("SELECT hash FROM capturas WHERE url=? ORDER BY id DESC LIMIT 1", (f.url,)).fetchone()
    if ultimo and ultimo[0] == h:
        log.info("sem mudança: %s", f.nome)
        return []
    con.execute("INSERT INTO capturas(fonte,url,hash,capturado_em,texto) VALUES(?,?,?,?,?)",
                (f.nome, f.url, h, agora(), texto[:200_000]))

    novos = []
    for a in regiao.select(f.seletor_links):
        href = urljoin(f.url, a.get("href", ""))
        titulo = a.get_text(" ", strip=True)[:300]
        if not titulo or (f.filtro_link and not re.search(f.filtro_link, href, re.I)):
            continue
        if con.execute("SELECT 1 FROM itens WHERE url=?", (href,)).fetchone():
            continue
        termos = termos_encontrados(titulo + " " + href)
        con.execute("INSERT INTO itens(fonte,titulo,url,primeiro_visto,relevante,termos) VALUES(?,?,?,?,?,?)",
                    (f.nome, titulo, href, agora(), int(bool(termos)), ",".join(termos)))
        novos.append({"fonte": f.nome, "titulo": titulo, "url": href, "termos": termos})
    con.commit()
    log.info("%s: página mudou, %d link(s) novo(s)", f.nome, len(novos))
    return novos


# ---------------------------------------------------------------- DOU via INLABS
def coletar_dou(con: sqlite3.Connection, dia: date | None = None, secao: str = "DO1") -> list[dict]:
    """Baixa o ZIP de XML do DOU do dia e filtra matérias sobre CBS/IBS.
    Fluxo baseado no exemplo do repositório oficial github.com/Imprensa-Nacional/inlabs (validar)."""
    email, senha = os.getenv("INLABS_EMAIL"), os.getenv("INLABS_SENHA")
    if not (email and senha):
        log.warning("INLABS_EMAIL/INLABS_SENHA ausentes; DOU ignorado")
        return []
    dia = dia or date.today()
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    s.post("https://inlabs.in.gov.br/logar.php", data={"email": email, "password": senha}, timeout=30)
    nome = f"{dia:%Y-%m-%d}-{secao}.zip"
    r = s.get(f"https://inlabs.in.gov.br/index.php?p={dia:%Y-%m-%d}&dl={nome}", timeout=120)
    if r.status_code != 200 or not r.content.startswith(b"PK"):
        log.warning("DOU %s indisponível (status %s)", nome, r.status_code)
        return []
    novos = []
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        for arq in z.namelist():
            if not arq.endswith(".xml"):
                continue
            xml = z.read(arq).decode("utf-8", errors="ignore")
            soup = BeautifulSoup(xml, "xml")
            corpo = soup.get_text(" ", strip=True)
            termos = termos_encontrados(corpo)
            if not termos:
                continue
            art = soup.find("article")
            titulo = (soup.find("Identifica").get_text(strip=True) if soup.find("Identifica") else arq)[:300]
            url = art.get("pdfPage", "") if art else ""
            chave = url or f"inlabs://{nome}/{arq}"
            if con.execute("SELECT 1 FROM itens WHERE url=?", (chave,)).fetchone():
                continue
            con.execute("INSERT INTO itens(fonte,titulo,url,primeiro_visto,relevante,termos) VALUES(?,?,?,?,?,?)",
                        ("Diário Oficial da União", titulo, chave, agora(), 1, ",".join(termos)))
            novos.append({"fonte": "DOU", "titulo": titulo, "url": chave, "termos": termos, "texto": corpo[:20_000]})
    con.commit()
    log.info("DOU %s: %d matéria(s) relevante(s)", nome, len(novos))
    return novos


# ---------------------------------------------------------------- parecer de IA
PERFIL_CLEARIT = """Integradora de tecnologia, regime normal de apuração (confirmar).
Linhas: revenda de hardware e software (NF-e); serviços gerenciados SOC, COPS, Infra Moderna (NFS-e).
Parcela relevante de clientes do setor público (União, estados, municípios)."""

INSTRUCAO_IA = """Você é analista tributário da ClearIT. Avalie a mudança normativa abaixo para a empresa.
Regras: cite fonte e trecho em 'fundamento'; NÃO invente alíquotas ou valores (use null se faltar dado);
contornos apenas lícitos; marque requer_revisao_juridica=true em caso de dúvida.
Responda SOMENTE com JSON válido, sem texto fora dele, neste formato:
{"relevancia":"alta|media|baixa","efeito":"positivo|negativo|neutro|misto","impacto_12m_brl":null,
 "confianca":0.0,"areas":[],"como_afeta":"","o_que_fazer":[{"acao":"","responsavel":"","prazo":""}],
 "contorno":[{"alternativa":"","riscos":""}],"fundamento":[{"fonte":"","trecho":""}],
 "requer_revisao_juridica":true}"""


def gerar_parecer(item: dict, impacto_calculado: dict | None = None) -> dict | None:
    """impacto_calculado: saída do motor de impacto (Calculadora de Tributos), quando houver."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return None
    import anthropic  # importado só quando usado

    cli = anthropic.Anthropic()
    conteudo = (f"PERFIL:\n{PERFIL_CLEARIT}\n\nMUDANÇA:\nFonte: {item['fonte']}\nTítulo: {item['titulo']}\n"
                f"URL: {item['url']}\nTexto: {item.get('texto', '(baixar documento para análise completa)')}\n\n"
                f"IMPACTO CALCULADO PELA CALCULADORA OFICIAL:\n{json.dumps(impacto_calculado or {}, ensure_ascii=False)}")
    resp = cli.messages.create(
        model=os.getenv("IA_MODEL", "claude-sonnet-5-5"),
        max_tokens=2000,
        system=INSTRUCAO_IA,
        messages=[{"role": "user", "content": conteudo}],
    )
    bruto = "".join(b.text for b in resp.content if b.type == "text")
    bruto = re.sub(r"^```(json)?|```$", "", bruto.strip(), flags=re.M).strip()
    try:
        parecer = json.loads(bruto)
    except json.JSONDecodeError:
        log.error("parecer não é JSON válido; descartado")
        return None
    if not parecer.get("fundamento"):
        log.warning("parecer sem fundamento; descartado")
        return None
    return parecer


# ---------------------------------------------------------------- alerta
def alertar_teams(itens: list[dict]) -> None:
    url = os.getenv("TEAMS_WEBHOOK_URL")
    if not url or not itens:
        return
    linhas = []
    for i in itens[:15]:
        p = i.get("parecer") or {}
        efeito = p.get("efeito", "a avaliar")
        linhas.append(f"- **{i['titulo']}** ({i['fonte']}) — efeito: {efeito} — {i['url']}")
    texto = "Monitor CBS/IBS: novas mudanças detectadas\n\n" + "\n".join(linhas)
    try:
        requests.post(url, json={"text": texto}, timeout=15).raise_for_status()
    except requests.RequestException as e:
        log.error("falha ao enviar alerta: %s", e)


# ---------------------------------------------------------------- orquestração
def rodar(incluir_dou: bool = False) -> None:
    con, cli = abrir_db(), Cliente()
    novos: list[dict] = []
    for f in FONTES:
        try:
            novos += coletar_fonte(cli, con, f)
        except Exception as e:  # noqa: BLE001 — registrar e seguir para as demais fontes
            log.error("falha em %s: %s", f.nome, e)
            con.execute("INSERT INTO falhas(fonte,quando,erro) VALUES(?,?,?)", (f.nome, agora(), str(e)))
            con.commit()
    if incluir_dou:
        novos += coletar_dou(con)

    relevantes = [n for n in novos if n["termos"]]
    for item in relevantes:
        if item.get("complementar"):
            continue  # sinal antecipado: alerta para buscar o ato oficial, sem parecer (RN13)
        item["parecer"] = gerar_parecer(item)
        if item["parecer"]:
            con.execute("UPDATE itens SET parecer_json=? WHERE url=?",
                        (json.dumps(item["parecer"], ensure_ascii=False), item["url"]))
    con.commit()
    alertar_teams(relevantes)
    log.info("rodada concluída: %d novo(s), %d relevante(s)", len(novos), len(relevantes))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Monitor CBS/IBS — coletor")
    ap.add_argument("--dou", action="store_true", help="inclui o DOU do dia via INLABS")
    rodar(ap.parse_args().dou)
