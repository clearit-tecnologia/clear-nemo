# Spec 001 — Coleta de fontes

Status: **rascunho (CHECKPOINT 1)** · Requisitos: RF01, RF02, RF03, RF04, RF05, RNF02 · Semana: 28/10 a 06/11

## 1. Objetivo

Coletar automaticamente, com frequência configurável e de forma educada (robots.txt, limite de
taxa, user-agent identificado), as publicações normativas das fontes oficiais e as manchetes das
fontes complementares, guardando o original com hash, deduplicando a mesma norma vinda de fontes
diferentes e **alertando** sempre que uma coleta falhar.

## 2. Usuários

- **Administradoras (time fiscal)**: consomem os itens coletados (via 002/004/008) e recebem os
  alertas de falha.
- **Equipe ClearAI** (desenvolvimento, segurança e infraestrutura do painel): mantém os coletores e
  a infraestrutura; recebe **só alertas operacionais** — falhas de coleta (§6.8) e eventos de
  segurança (§6.9) —, nunca alertas de conteúdo normativo. A TI interna e o SOC não têm ação no
  painel (ata de 27/10/2026).

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF01 | Coleta periódica com frequência configurável por fonte e metadados (URL, publicação, captura, hash). |
| RF03 | Verificação diária da versão da base da Calculadora de Tributos, **só como detector de mudança**. O critério oficial (alíquotas antes e depois por UF/município) fica com o time da ClearIT, fora do sistema (decisão de 29/10/2026). |
| RF04 | Arquivamento do original (PDF/XML) de cada norma com hash. |
| RF05 | Deduplicação da mesma norma capturada em fontes diferentes. |
| RNF02 | Resiliência dos coletores: novas tentativas com espera crescente e alerta à equipe ClearAI quando a fonte fica mais de 24 h sem coleta (§6.8). |
| RF02 | Detecção de nova versão da tabela de CST e cClassTrib do Portal DF-e SVRS (o diff é feito na spec 002). |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Glossário

- **Fonte**: página, feed ou serviço configurado (ex.: "CGIBS — Resoluções").
- **Papel da fonte**: `oficial` (pode fundamentar diagnóstico) ou `complementar` (só sinaliza).
- **Captura**: uma visita a uma fonte em um instante, com o conteúdo normalizado e seu hash.
- **Item normativo**: uma norma/documento (ex.: "Resolução CGIBS nº 5/2026"), que pode ter várias
  **ocorrências** (vínculos) em fontes diferentes.
- **Documento original**: arquivo PDF/XML/HTML do ato, arquivado com hash SHA-256.

## 5. Histórias de usuário

- **H1** Como fiscal, quero que as fontes oficiais sejam verificadas sozinhas, para não precisar
  visitar cada portal todo dia.
- **H2** Como fiscal, quero ver a mesma norma uma vez só, com todas as fontes que a publicaram,
  para não analisar duplicado.
- **H3** Como fiscal, quero saber imediatamente quando uma fonte parou de funcionar, para não
  achar que "não houve novidade" quando na verdade o coletor quebrou.
- **H4** Como fiscal, quero que o PDF/XML original fique guardado com hash, para comprovar o que
  foi publicado mesmo que o portal mude ou remova o arquivo.
- **H5** Como fiscal, quero saber quando a base da Calculadora de Tributos da Receita mudou de
  versão, para avaliar se há mudança de regra, sem que o sistema calcule nada.
- **H6** Como fiscal, quero ver manchetes de portais de mercado separadas, como sinal antecipado,
  sem que elas sejam tratadas como fonte oficial.

## 6. Requisitos funcionais detalhados

### 6.1 Catálogo de fontes

Cada fonte tem: nome, URL, tipo de coletor (`html`, `rss`, `inlabs`, `planalto_capitulos`,
`calculadora_versao`, `tabela`, `api_legislativo`), papel (`oficial` | `complementar`), trilha (`geral` | `zona_franca`),
frequência, seletores/regex (quando aplicável), ativa/inativa e data da última validação.

Catálogo inicial (todas as URLs e seletores precisam ser **validados antes do uso** — ver D001-02):

| Fonte | Papel | Trilha | Tipo |
| --- | --- | --- | --- |
| Receita RTC — Legislação (`.../reforma-tributaria-do-consumo/legislacao`) | oficial | geral | html |
| Receita RTC — Últimas notícias (`.../ultimas-noticias/noticias`) | oficial | geral | html |
| Receita RTC — Documentos fiscais | oficial | geral | html |
| Receita RTC — Piloto da CBS | oficial | geral | html |
| Receita RTC — Entenda a Reforma (`.../entenda`): cronograma da transição, verificação mensal | oficial | geral | html |
| CGIBS — Resoluções, Atos Conjuntos, Atos Técnicos Conjuntos, Comunicados Oficiais, Documentos Técnicos | oficial | geral | html (uma fonte por subpágina) |
| Portal Nacional da NF-e — Notas Técnicas | oficial | geral | html |
| Portal NFS-e Nacional — Documentação técnica | oficial | geral | html |
| Portal DF-e SVRS — tabelas de CST e cClassTrib do IBS/CBS (arquivo para download) | oficial | geral | tabela |
| DOU via INLABS (XML, com credencial) | oficial | geral | inlabs |
| Suframa — notas técnicas e notícias | oficial | zona_franca | html |
| Sefaz-AM — legislação | oficial | zona_franca | html |
| Planalto — LC 214/2025 compilada, comparada por capítulo | oficial | zona_franca | planalto_capitulos |
| Calculadora de Tributos da Receita — versão da base | oficial | geral | calculadora_versao |
| Portal Contábeis — RSS (`https://www.contabeis.com.br/rss`) | complementar | geral | rss |
| Portal da Reforma Tributária (`https://www.reformatributaria.com/`) — feed a validar | complementar | geral | rss |
| Câmara dos Deputados — dados abertos (proposições sobre LC 214/2025, LC 227/2026, IBS, CBS ou reforma tributária) | complementar | geral | api_legislativo |
| Senado Federal — dados abertos (idem) | complementar | geral | api_legislativo |

Fontes **proibidas**: `in.gov.br` (bloqueia robôs; usar INLABS). Fontes avaliadas e fora do
escopo (herdadas do protótipo): fórum Contabilidade Facilitada, discursos da Câmara, página da
matéria 157233 do Senado (as proposições passam a vir pelas APIs de dados abertos, §6.11),
Planalto Lei 14.597/2023, `servicos.cgibs.gov.br` (login), TOTVS TDN.

### 6.2 Regras de coleta educada

- Consultar e respeitar `robots.txt` de cada domínio antes de qualquer requisição; se proibido,
  **não coletar e gerar alerta** (não é silêncio).
- User-agent fixo identificando a ClearIT e um contato.
- No máximo **1 requisição a cada 2 segundos por domínio**, inclusive entre fontes diferentes do
  mesmo domínio e entre downloads de anexos.
- Timeout e até **3 novas tentativas** (4 no total) com espera crescente em erro de rede, timeout,
  5xx ou 429 (RNF02). Erros 4xx não são repetidos.

### 6.3 Registro de captura

Para cada captura: fonte, URL, data de publicação (quando disponível na página/feed/XML), data de
captura (UTC), hash SHA-256 do conteúdo **normalizado** (espaços colapsados, minúsculas, remoção
de horários de rodapé e outros ruídos configuráveis) e resultado (`sucesso`, `sem_mudanca`, `falha`).

### 6.4 Deduplicação

- Um item normativo é identificado por uma **chave canônica** (tipo + número + ano + órgão, quando
  extraível) e, na falta dela, pelo hash do documento original.
- A mesma norma encontrada em fontes diferentes gera **um item com várias ocorrências**
  vinculadas, cada uma com sua URL e data de captura.
- Fontes complementares podem ser vinculadas a um item oficial, mas nunca criam um item oficial.

### 6.5 Arquivamento do original

- Para cada item oficial, baixar o PDF/XML (ou o HTML, se não houver anexo), calcular SHA-256 e
  arquivar de forma imutável. Se o mesmo URL passar a servir um arquivo com hash diferente, isso é
  uma **nova versão** do documento (insumo do diff da spec 002), e a versão anterior é mantida.

### 6.6 Trilha Zona Franca — LC 214/2025 por capítulo

- Capturar o texto compilado da LC 214/2025 no Planalto, segmentar por capítulo e calcular hash
  por capítulo.
- Mudança em qualquer capítulo gera item "alteração no texto compilado — capítulo X" com o trecho
  anterior e o novo.
- O capítulo da **Zona Franca de Manaus e Áreas de Livre Comércio** é marcado como trilha
  `zona_franca` (relevância alta pela regra da spec 004).

### 6.7 Calculadora de Tributos — detector de versão (RF03)

- Uma vez por dia, ler a versão publicada da base da Calculadora de Tributos da Receita.
- Se a versão mudou, criar item "Nova versão da base da Calculadora: X → Y".
- **Nenhum cálculo** é feito; nenhum valor é importado. A comparação de alíquotas antes e depois
  fica com o time da ClearIT, fora do sistema (decisão de 29/10/2026).

### 6.8 Falhar alto

São **falhas** (geram alerta à administradora **e à equipe ClearAI**, e métrica de falha; ver spec 009):
- erro HTTP, timeout após as tentativas, bloqueio por robots.txt;
- parser não encontrou o seletor/estrutura esperada;
- conteúdo vazio ou abaixo do mínimo configurado por fonte;
- feed sem itens quando historicamente tinha;
- login INLABS sem sucesso ou ZIP inválido/ausente em dia de publicação;
- credencial ausente para fonte ativa;
- **fonte ativa sem coleta bem-sucedida há mais de 24 h** (RNF02), qualquer que seja o motivo; para
  fontes com frequência diária ou maior, o limite segue a D001-16.

A regra das 24 h é verificada por uma **rotina de vigilância independente dos coletores**, para
detectar também o agendador parado ou o processo de coleta fora do ar.

Uma fonte com falha mostra estado `com_falha` no painel até a próxima coleta bem-sucedida.

### 6.9 Observabilidade

- Logs JSON estruturados com fonte, URL, duração, resultado, contagem de itens.
- Métricas por coletor: sucessos, falhas, duração, itens novos.
- Falhas de credencial e bloqueios também geram evento de segurança, alertado à equipe ClearAI (spec 009).

### 6.10 Tabelas de CST e cClassTrib — Portal DF-e SVRS (RF02)

- Uma vez por dia, baixar o arquivo publicado das tabelas de CST e cClassTrib do IBS/CBS e
  arquivá-lo com hash (RF04).
- Hash diferente do último arquivo arquivado = **nova versão da tabela**, entregue à spec 002
  para o diff (RF02). A versão anterior é mantida.
- Arquivo que não abre, sem as colunas esperadas ou com menos linhas que o mínimo configurado é
  **falha** (Princípio 5), nunca "sem mudança".
- URL e formato do arquivo: ver D001-12.

### 6.11 Câmara e Senado — dados abertos (RF01, RF05)

- Uma vez por dia, consultar a API de dados abertos de cada casa em busca de proposições que
  **citem a LC 214/2025 ou a LC 227/2026, ou contenham os termos "IBS", "CBS" ou "reforma
  tributária"** na ementa ou na indexação (lista de termos editável), e acompanhar a tramitação
  das proposições já encontradas.
- A busca por termos traz também proposições fora do escopo (ex.: reforma do imposto de renda);
  elas passam pelo filtro de relevância (spec 004) como qualquer item complementar.
- Papel **complementar** (Princípio 1): guarda só tipo, número e ano, ementa (equivale à
  manchete), situação atual, data do último andamento e link. Nunca fundamenta diagnóstico.
- Cada proposição é **um item**. Mudança de situação gera um **evento de tramitação** vinculado ao
  item, sem criar item novo. Eventos de uma lista configurável são **relevantes** e aparecem no
  feed (sugestão: aprovação em plenário, envio à sanção, sanção, veto, arquivamento); os demais
  só atualizam a situação.
- **Sanção**: o item recebe a marca "buscar ato oficial", como as demais fontes complementares;
  quando a lei complementar publicada for coletada no DOU ou no Planalto, os dois são vinculados.
- **Mesma proposição nas duas casas** (casa de origem e casa revisora): um item com duas
  ocorrências (RF05), quando a API informar a correspondência; sem ela, ficam itens separados.
- Resposta da API com erro, fora do formato esperado ou sem os campos obrigatórios é **falha**
  (§6.8), com alerta ao fiscal e à equipe ClearAI. A regra de 1 requisição a cada 2 s por domínio vale também
  para as APIs.

## 7. Critérios de aceite

**CA001-01 — Coleta agendada** (RF01)
Dado uma fonte ativa com frequência de 6 horas,
Quando passarem 6 horas desde a última coleta,
Então o sistema coleta a fonte e registra URL, data de publicação (se houver), data de captura e hash.

**CA001-02 — Sem mudança** (RF01)
Dado uma fonte cujo conteúdo normalizado não mudou desde a última captura,
Quando ela for coletada,
Então a captura é registrada como `sem_mudanca` e nenhum item novo é criado.

**CA001-03 — Ruído de rodapé** (RF01)
Dado uma página que só difere da captura anterior pelo horário de acesso no rodapé,
Quando for coletada,
Então o hash normalizado é igual e não há falso positivo.

**CA001-04 — Deduplicação entre fontes** (RF05)
Dado que a "Resolução CGIBS nº N/2026" já existe como item vindo do CGIBS,
Quando a mesma resolução aparecer no DOU via INLABS,
Então nenhum item novo é criado e o DOU é vinculado como nova ocorrência do item existente.

**CA001-05 — Complementar não vira oficial** (RF05, Princípio 1)
Dado uma manchete do Portal Contábeis sobre uma resolução ainda não coletada de fonte oficial,
Quando ela for coletada,
Então é registrada com papel `complementar`, guarda só manchete e link, e é marcada "buscar ato oficial".

**CA001-06 — Arquivamento com hash** (RF04)
Dado um item oficial com anexo PDF,
Quando ele for coletado,
Então o PDF é arquivado, seu SHA-256 é registrado e o item aponta para o arquivo arquivado.

**CA001-07 — Nova versão de documento** (RF04)
Dado um PDF já arquivado em uma URL,
Quando a mesma URL passar a servir um arquivo com hash diferente,
Então uma nova versão é arquivada, a anterior é preservada e o evento "nova versão" fica disponível para a spec 002.

**CA001-08 — robots.txt** (RF01)
Dado um domínio cujo robots.txt proíbe o caminho da fonte,
Quando a coleta for executada,
Então nenhuma requisição é feita ao caminho e um alerta "bloqueado por robots.txt" é gerado.

**CA001-09 — Limite de taxa** (RF01)
Dado cinco fontes no mesmo domínio,
Quando forem coletadas na mesma rodada,
Então o intervalo entre quaisquer duas requisições a esse domínio é de no mínimo 2 segundos.

**CA001-10 — User-agent**
Dado qualquer requisição feita pelo coletor,
Quando ela for enviada,
Então o cabeçalho User-Agent identifica a ClearIT e um contato.

**CA001-11 — Falha de parser** (Princípio 5)
Dado uma página cujo seletor configurado não existe mais,
Quando for coletada,
Então a captura é registrada como `falha`, a administradora e a equipe ClearAI recebem alerta e a fonte aparece como `com_falha` no painel.

**CA001-12 — Conteúdo vazio** (Princípio 5)
Dado uma página que retorna 200 com conteúdo abaixo do mínimo configurado,
Quando for coletada,
Então é tratada como falha e alertada, não como "sem mudança".

**CA001-13 — INLABS** (RF01)
Dado credenciais INLABS válidas em variável de ambiente e um dia útil com DOU publicado,
Quando a coleta do DOU rodar,
Então o ZIP de XML é baixado, cada matéria vira candidato a item com o XML arquivado e com hash.

**CA001-14 — INLABS sem credencial ou login inválido** (Princípio 5)
Dado a fonte DOU ativa e credencial ausente ou recusada,
Quando a coleta rodar,
Então é gerada falha com alerta e evento de segurança, e nenhum segredo aparece no log.

**CA001-15 — LC 214 por capítulo**
Dado o texto compilado da LC 214/2025 já capturado,
Quando um capítulo mudar,
Então é criado um item indicando o capítulo alterado com o texto anterior e o novo; se for o capítulo da ZFM/ALC, o item recebe trilha `zona_franca`.

**CA001-16 — Calculadora: versão mudou** (RF03)
Dado a versão X da base da Calculadora registrada,
Quando a verificação diária encontrar a versão Y,
Então é criado o item "Nova versão da base da Calculadora: X → Y" e nenhum cálculo é executado.

**CA001-17 — Calculadora: versão igual** (RF03)
Dado a versão X registrada,
Quando a verificação diária encontrar X,
Então nada é criado e a verificação é registrada como `sem_mudanca`, que conta como coleta bem-sucedida.

**CA001-18 — Métricas e logs**
Dado qualquer execução de coletor,
Quando terminar,
Então há log JSON com fonte, duração e resultado, e as métricas de sucesso/falha/duração daquele coletor são atualizadas.

**CA001-19 — Frequência configurável** (RF01)
Dado uma administradora (ou a equipe ClearAI, ver D001-05) que altera a frequência de uma fonte,
Quando a alteração for salva,
Então a próxima coleta respeita a nova frequência e a alteração fica na auditoria.

**CA001-20 — Nova versão da tabela SVRS** (RF02, RF04)
Dado o arquivo de cClassTrib arquivado com hash H1,
Quando a coleta diária baixar um arquivo com hash H2,
Então a nova versão é arquivada, a anterior é preservada e o evento "nova versão de tabela" fica disponível para a spec 002.

**CA001-21 — Tabela inválida** (Princípio 5)
Dado um download que retorna arquivo sem as colunas esperadas,
Quando for processado,
Então a captura é registrada como `falha`, a administradora e a equipe ClearAI recebem alerta e a fonte aparece como `com_falha`.

**CA001-22 — Fonte parada há mais de 24 h** (RNF02)
Dado uma fonte ativa cujo último sucesso foi há 25 horas porque o agendador parou,
Quando a rotina de vigilância rodar,
Então a equipe ClearAI e a administradora recebem o alerta "sem coleta há mais de 24 h", com a fonte e a data do último sucesso.

**CA001-23 — Nova proposição** (RF01, Princípio 1)
Dado um projeto de lei complementar que altera a LC 214/2025, apresentado na Câmara,
Quando a consulta diária rodar,
Então é criado um item complementar com tipo, número, ano, ementa, situação e link, sem texto integral, marcado "não fundamenta diagnóstico".

**CA001-24 — Tramitação relevante e irrelevante** (RF01)
Dado uma proposição já coletada,
Quando ela for aprovada em plenário e, depois, tiver apenas designação de relator,
Então a aprovação gera um evento relevante vinculado ao item, a designação só atualiza a situação, e nenhum item novo é criado.

**CA001-25 — Sanção e ato oficial** (RF01, RF05)
Dado uma proposição sancionada,
Quando a lei complementar correspondente for coletada no DOU,
Então a proposição e a lei ficam vinculadas, e a marca "buscar ato oficial" é resolvida.

**CA001-26 — Proposição nas duas casas** (RF05)
Dado uma proposição da Câmara já coletada e a API do Senado informando que a matéria corresponde a ela,
Quando o Senado for consultado,
Então a matéria do Senado vira uma nova ocorrência do mesmo item.

**CA001-27 — API legislativa com erro** (Princípio 5, RNF02)
Dado a API de dados abertos do Senado respondendo sem os campos obrigatórios,
Quando a consulta rodar,
Então a captura é `falha`, o fiscal e a equipe ClearAI recebem alerta e a fonte aparece como `com_falha`.

**CA001-28 — Busca por termos** (RF01)
Dado uma proposição que não cita a LC 214/2025 nem a LC 227/2026, mas tem "CBS" na ementa,
Quando a consulta diária rodar,
Então ela é coletada como item complementar e segue para o filtro de relevância.

## 8. Fora do escopo

- Raspagem de `in.gov.br` (usar INLABS).
- Cálculo de tributo ou importação de valores da Calculadora (fica com o time da ClearIT, fora do sistema).
- Cadastro manual de norma (RF08, fase 2).
- Coleta de fontes que exigem login além do INLABS (ex.: `servicos.cgibs.gov.br`).
- Integração com ERP ou emissor.
- Classificação, filtro e diagnóstico (specs 002, 004 e 005).

## 9. Dúvidas em aberto

- **D001-01** ✅ **Resolvida** (documento v1.0): RF01 = coleta com frequência configurável; RF04 = arquivamento do original; RF05 = deduplicação. Rastreabilidade corrigida na seção 3.
- **D001-02** `[PRECISA ESCLARECER]` Validação das URLs/seletores: posso acessar os portais agora (a partir desta VM) para validar, ou a validação será feita pelo time técnico? O protótipo indica revisão em 16/10/2026.
- **D001-03** `[PRECISA ESCLARECER]` Quais são as URLs exatas da Suframa (notas técnicas e notícias) e da legislação da Sefaz-AM a monitorar?
- **D001-04** `[PRECISA ESCLARECER]` Como a versão da base da Calculadora de Tributos é exposta (página, endpoint, arquivo para download)? Qual URL? — *Documento v1.0: API REST pública, também instalável localmente; a URL não é informada.*
- **D001-05** `[PRECISA ESCLARECER]` Quem pode alterar a frequência e o catálogo de fontes: administradoras pela interface, ou a equipe ClearAI por configuração versionada?
- **D001-06** ✅ **Resolvida** (documento v1.0): portais a cada 6 h; DOU via INLABS diária, após 6h; Calculadora diária (seção 4 do documento).
- **D001-07** `[PRECISA ESCLARECER]` Quais seções do DOU coletar (só DO1, ou também DO2/DO3/extras)?
- **D001-08** ✅ **Resolvida** (documento v1.0): as páginas Legislação, Últimas notícias, Documentos fiscais e Piloto da CBS da Receita são **oficiais**; "Entenda a Reforma" é usada como **referência do cronograma** e verificada mensalmente; como é conteúdo da Receita, mantém o papel `oficial` (Princípio 1), já que a constituição só tem `oficial` e `complementar`. As quatro páginas estão no catálogo da §6.1.
- **D001-09** `[PRECISA ESCLARECER]` Prazo de retenção dos originais arquivados e das capturas (há exigência de guarda por N anos?). — *Documento v1.0 (RNF14): mínimo de 5 anos, "confirmar prazo com o fiscal".*
- **D001-10** `[PRECISA ESCLARECER]` Qual endereço de contato vai no user-agent (o protótipo usa `ti@clearit.com.br`)?
- **D001-11** `[PRECISA ESCLARECER]` A VM on-premises tem saída para a internet para esses domínios, ou há proxy corporativo a configurar?
- **D001-12** `[PRECISA ESCLARECER]` Qual a URL exata e o formato (XLSX, CSV ou PDF) das tabelas de CST e cClassTrib no Portal DF-e SVRS? Se for só PDF, o diff estruturado depende de extrair a tabela do PDF.
- **D001-13** `[PRECISA ESCLARECER]` Câmara e Senado: quais andamentos da tramitação contam como relevantes? Até a resposta, vale a sugestão do §6.11. — *Critério de busca resolvido em 29/10/2026: LC 214/2025, LC 227/2026 e os termos "IBS", "CBS" e "reforma tributária".*
- **D001-14** `[PRECISA ESCLARECER]` Na primeira coleta de cada fonte, os itens já publicados (às vezes centenas) entram como **linha de base**: são registrados e classificados, mas não disparam alerta imediato. Confirma? Proposta do plano 001.
- **D001-15** `[PRECISA ESCLARECER]` DOU via INLABS: só viram item as matérias que casam com uma lista editável de termos (os do §6.11 mais "cClassTrib" e "Comitê Gestor")? Sem esse pré-filtro, a classificação por IA em CPU pode não dar conta do volume. Proposta do plano 001.
- **D001-16** `[PRECISA ESCLARECER]` Regra das 24 h (RNF02): aplicada ao pé da letra, gera alarme falso todo dia nas fontes diárias (DOU, SVRS, Calculadora, Câmara, Senado) e alarme permanente na fonte mensal. Proposta do plano 001: limite por fonte = o maior entre 24 h e a frequência da fonte, mais 1 h de tolerância.
- **D001-17** `[PRECISA ESCLARECER]` O que conta como "bloqueio" para gerar evento de segurança (§6.9)? Proposta do plano 001: robots.txt que proíbe ou está inacessível, e respostas HTTP 401, 403 ou 429.
