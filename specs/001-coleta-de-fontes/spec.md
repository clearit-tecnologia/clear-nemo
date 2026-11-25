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
- **D001-02** `[RESPONDIDO — AUTORIZADO]` Validação das URLs/seletores: **está autorizado acessar os portais a partir desta VM** para validar URLs e seletores e ativar as fontes, respeitando o robots.txt, o user-agent definido no D001-10 e as regras de bloqueio do D001-17. Prioridade: fontes do D001-03 e do D001-12. Registrar o resultado de cada URL (abre / lista itens datados / exige JS / bloqueada).


- **D001-03** `[RESPONDIDO]` Quais são as URLs exatas da Suframa (notas técnicas e notícias) e da legislação da Sefaz-AM a monitorar?

  **Resposta (levantamento de 25/11/2026):**

  **Suframa: notícias e notas técnicas**
  | Página | URL | Observação |
  |---|---|---|
  | Notícias | https://www.gov.br/suframa/pt-br/assuntos/noticias | HTML estático; paginação `?b_start:int=30`; 3–5 publicações/semana |
  | Estudos Socioeconômicos (notas técnicas) | https://www.gov.br/suframa/pt-br/centrais-de-conteudo/estudos | Notas técnicas da COGEA sobre a reforma (ex.: NT 06/2025, NT 13/2025); listagem sem datas |
  | Resoluções do CAS | https://www.gov.br/suframa/pt-br/composicao/cas/resolucoes-do-cas | Lista carregada via JavaScript; monitorar o carimbo "Atualizado em" ou usar navegador headless |
  | Decretos | https://www.gov.br/suframa/pt-br/acesso-a-informacao/legislacao/decretos | Tabela estática (ex.: Decreto 12.955/2026, que regulamenta a CBS) |
  | Leis | https://www.gov.br/suframa/pt-br/acesso-a-informacao/legislacao/leis | Tabela estática (LC 214/2025, LC 227/2026) |

  **Sefaz-AM: legislação tributária**
  | Página | URL | Observação |
  |---|---|---|
  | SILT: últimas normas publicadas | https://sistemas.sefaz.am.gov.br/silt | Lista leis, decretos e resoluções GSEFAZ com data; a URL antiga (online.sefaz.am.gov.br/silt) redireciona para cá |
  | SILT: Decretos | https://sistemas.sefaz.am.gov.br/silt/norma/decreto | Inclui alterações do RICMS e do regulamento da Lei 2.826 (incentivos) |
  | Notícias Sefaz-AM | https://www.sefaz.am.gov.br/noticias?page=0 | HTML renderizado no servidor; inclui comunicados sobre IBS/CBS |

  **Pendências:**
  - O robots.txt de `sistemas.sefaz.am.gov.br` não pôde ser lido (erro ou tempo esgotado). Confirmar com `curl` antes de ativar a coleta do SILT.
  - Não verificado: listagens de Resoluções GSEFAZ e Decretos concessivos no SILT, Portarias da Suframa, DOE-SEFAZ e Diário Oficial do Estado (https://diario.imprensaoficial.am.gov.br/).
  - Fonte complementar recomendada: resoluções do Comitê Gestor do IBS (https://www.cgibs.gov.br/resolucoes).


- **D001-04** `[RESPONDIDO]` Como a versão da base da Calculadora de Tributos é exposta? Qual URL?

  **Resposta (verificado em 25/11/2026):** a base é o repositório oficial https://github.com/ReceitaFederal/calculadora-rtc-regime-regular, e a versão é exposta pelas **releases** do GitHub.
  | Uso | URL | Observação |
  |---|---|---|
  | **Detecção de nova versão (recomendado)** | https://github.com/ReceitaFederal/calculadora-rtc-regime-regular/releases.atom | Feed Atom público, sem autenticação; cada entrada traz versão, data e link |
  | Alternativa via API | https://api.github.com/repos/ReceitaFederal/calculadora-rtc-regime-regular/releases/latest | JSON; sem token, o limite é de 60 requisições/hora por IP (suficiente para a coleta diária, mas compartilhado com outros usos do mesmo IP) |
  | Página humana | https://github.com/ReceitaFederal/calculadora-rtc-regime-regular/releases | Para leitura das notas de versão |

  **Versão vigente:** 1.7.2 (25/11/2026); anterior 1.6.1 (27/10/2026).
  **Regra:** o identificador do item é o nome da tag (ex.: `1.7.2`); nova tag = novo item. Na primeira coleta, aplicar a linha de base (D001-14).

- **D001-05** `Ambos, preferencialmente teremos um admin (Bianca e Katiane) e os devs` Quem pode alterar a frequência e o catálogo de fontes: administradoras pela interface, ou a equipe ClearAI por configuração versionada?
- **D001-06** ✅ **Resolvida** (documento v1.0): portais a cada 6 h; DOU via INLABS diária, após 6h; Calculadora diária (seção 4 do documento).
- **D001-07** `todos` Quais seções do DOU coletar (só DO1, ou também DO2/DO3/extras)?
- **D001-08** ✅ **Resolvida** (documento v1.0): as páginas Legislação, Últimas notícias, Documentos fiscais e Piloto da CBS da Receita são **oficiais**; "Entenda a Reforma" é usada como **referência do cronograma** e verificada mensalmente; como é conteúdo da Receita, mantém o papel `oficial` (Princípio 1), já que a constituição só tem `oficial` e `complementar`. As quatro páginas estão no catálogo da §6.1.
- **D001-09** `manter 5 anos` Prazo de retenção dos originais arquivados e das capturas (há exigência de guarda por N anos?). — *Documento v1.0 (RNF14): mínimo de 5 anos, "confirmar prazo com o fiscal".*
- **D001-10** `por enquanto mantém kmaciel@clearit.com.br como prototipo` Qual endereço de contato vai no user-agent (o protótipo usa `ti@clearit.com.br`)?
- **D001-11** `[PRECISA ESCLARECER — BLOQUEIA PRODUÇÃO]` A resposta anterior ("será configurado o painelfiscal.clearit.com.br") define o endereço do painel, mas não responde à pergunta de rede. Falta a infraestrutura confirmar:
  1. A VM sai direto para a internet ou passa por proxy corporativo? Se houver proxy: endereço, porta e se exige autenticação.
  2. Há inspeção TLS no proxy? Se sim, qual certificado raiz deve ser instalado na VM.
  3. Os domínios abaixo estão liberados na saída: `gov.br`, `sefaz.am.gov.br` (incluindo `sistemas.` e `online.`), `cgibs.gov.br`, `dfe-portal.svrs.rs.gov.br`, `cff.svrs.rs.gov.br`, `nfe.fazenda.gov.br`, `inlabs.in.gov.br`, `camara.leg.br`, `senado.leg.br`, `github.com` e `api.github.com`.
  4. O acesso à API CFF do SVRS usa certificado de cliente (D001-12): o proxy permite autenticação mútua TLS ou é preciso abrir exceção?

- **D001-12** `[RESPONDIDO — VALIDAR COM A BIANCA]` Qual a URL exata e o formato das tabelas de CST e cClassTrib no Portal DF-e SVRS? *(manter o conteúdo da resposta já registrada; só restaurado o identificador)*


- **D001-13** `[PROPOSTA — AGUARDA VALIDAÇÃO DO TRIBUTÁRIO]` Câmara e Senado: quais andamentos da tramitação contam como relevantes? Até a resposta, vale a sugestão do §6.11. — *Critério de busca resolvido em 29/10/2026: LC 214/2025, LC 227/2026 e os termos "IBS", "CBS" e "reforma tributária".*

  **Proposta de resposta:** classificar cada andamento em três níveis e alertar só nos dois primeiros.

  **Nível 1: alerta imediato** (muda ou pode mudar a lei em curto prazo)
  - Apresentação de proposição (PLP, PL, PEC ou MP) que altere a LC 214/2025 ou a LC 227/2026
  - Parecer de relator ou de comissão (apresentado ou aprovado)
  - Aprovação de requerimento de urgência
  - Inclusão na Ordem do Dia do Plenário e votação em Plenário (aprovação ou rejeição)
  - Remessa à outra Casa, envio à sanção, sanção, veto e promulgação
  - Sessão do Congresso que aprecie veto ligado ao tema (manutenção ou derrubada)

  **Nível 2: entra no resumo diário ou semanal** (sinaliza movimento, sem efeito imediato)
  - Designação ou troca de relator
  - Apresentação de emendas e de substitutivo
  - Audiência pública ou debate em comissão sobre o tema
  - Apensação a outra proposição já monitorada

  **Nível 3: registrar sem notificar** (andamento burocrático)
  - Recebimento, leitura, encaminhamento à publicação, despachos de protocolo, juntada de documentos, arquivamento ou desarquivamento automático de fim de legislatura

  **Regra de prioridade adicional:** qualquer andamento dos níveis 1 ou 2 sobe um nível de urgência quando o texto da proposição, ementa, emenda ou parecer mencionar "Zona Franca de Manaus", "Áreas de Livre Comércio", "Amazônia Ocidental", "Suframa" ou os artigos da LC 214/2025 sobre ZFM e ALCs (arts. 438 a 470).

  **Observações:**
  - Vetos são apreciados em sessão conjunta do Congresso Nacional. Confirmar se essa fonte está no escopo ou se só Câmara e Senado são coletados separadamente.
  - Medidas provisórias que alterem as LCs também entram, embora tramitem por rito próprio.
  - Até a validação, aplicar o §6.11. Se ele for mais restritivo que esta proposta, manter o §6.11 e tratar esta lista como alvo da próxima versão.


- **D001-14** `[Respondida]` Na primeira coleta de cada fonte, os itens já publicados (às vezes centenas) entram como **linha de base**: são registrados e classificados, mas não disparam alerta imediato. Confirma? Proposta do plano 001.

  **Resposta proposta:** confirma, com dois ajustes.

  **1. Regra geral (mantida)**
  - Na primeira coleta bem-sucedida de cada fonte, todos os itens encontrados são gravados com a marca `linha_de_base = true`, classificados normalmente e não disparam alerta imediato.

  **2. Ajuste A: resumo único da linha de base**
  - Itens da linha de base com relevância **alta** e data de publicação nos últimos **30 dias** entram em um resumo único, enviado uma vez ao final da primeira coleta.
  - Objetivo: não perder uma norma relevante publicada pouco antes de o sistema entrar no ar.
  - Itens sem data identificável não entram no resumo.

  **3. Ajuste B: regras de robustez**
  - **Coleta com falha:** a linha de base só é considerada criada após uma coleta completa e sem erro. Se a primeira tentativa falhar no meio, a próxima continua como primeira coleta, e os itens parciais não viram "novidades".
  - **Fonte incluída depois:** qualquer fonte adicionada ao sistema no futuro segue a mesma regra na sua primeira coleta.
  - **Reaparecimento:** um item da linha de base que some e volta à listagem (paginação, reordenação, instabilidade do site) não gera alerta.
  - **Alteração de conteúdo:** se um item da linha de base for depois alterado (título, arquivo anexo, nova versão, como nas tabelas cClassTrib ou nas resoluções do CAS), a alteração é tratada como evento novo e segue as regras normais de alerta.
  - **Reprocessamento:** deve haver um comando manual para refazer a linha de base de uma fonte, por exemplo após mudança de layout que quebre a identificação dos itens, sem disparar alertas em massa.

  **Parâmetros a validar:** janela de 30 dias para o resumo e corte de relevância "alta".

- **D001-15** `[Respondida]` DOU via INLABS: só viram item as matérias que casam com uma lista editável de termos (os do §6.11 mais "cClassTrib" e "Comitê Gestor")? Sem esse pré-filtro, a classificação por IA em CPU pode não dar conta do volume. Proposta do plano 001.

  **Resposta proposta:** confirma o pré-filtro por termos, com os ajustes abaixo.

  **1. Filtro em duas etapas antes da IA**
  - **Etapa 1, metadados:** usar os metadados do XML do INLABS (seção, órgão e tipo de ato) para priorizar a Seção 1 e os órgãos ligados ao tema: Suframa, Ministério da Fazenda / Receita Federal, MDIC, Comitê Gestor do IBS e Confaz. Seções 2 e 3 (pessoal, contratos, licitações) ficam fora, salvo casamento de termo forte.
  - **Etapa 2, termos:** só vira item a matéria que casar com ao menos um termo da lista editável. Só esses itens seguem para a classificação por IA.

  **2. Lista de termos (versão inicial, editável)**
  - Termos do §6.11 (LC 214/2025, LC 227/2026, "IBS", "CBS", "reforma tributária")
  - "cClassTrib", "Comitê Gestor"
  - Sugestões de inclusão: "Imposto Seletivo", "Zona Franca de Manaus", "Áreas de Livre Comércio", "Amazônia Ocidental", "Suframa", "crédito presumido"

  **3. Regras de casamento**
  - Ignorar maiúsculas, minúsculas e acentos.
  - Siglas curtas ("IBS", "CBS") só casam como palavra inteira, para não pegar trechos de outras palavras ou códigos.
  - Aceitar variações de citação de lei: "LC 214", "LCP 214", "Lei Complementar nº 214", "Lei Complementar 214/2025".

  **4. Guardar tudo, classificar só o filtrado**
  - O XML bruto de todas as edições é armazenado, mesmo o que não casar.
  - Quando a lista de termos mudar, é possível reaplicar o filtro em um período passado. As matérias que passarem a casar entram pela regra da linha de base (D001-14), sem alerta em massa.

  **5. Controle de volume**
  - Registrar por edição: total de matérias, quantas passaram em cada etapa e o tempo de classificação.
  - Se o volume filtrado ainda superar a capacidade da CPU, aplicar uma pontuação simples por regras (órgão + quantidade de termos) e mandar à IA primeiro as de maior pontuação.

  **6. Governança da lista**
  - A lista de termos é versionada (quem alterou, quando e por quê), e a alteração cabe ao time tributário, não ao desenvolvimento.
  
- **D001-16** `[Respondida]` Regra das 24 h (RNF02): aplicada ao pé da letra, gera alarme falso todo dia nas fontes diárias (DOU, SVRS, Calculadora, Câmara, Senado) e alarme permanente na fonte mensal. Proposta do plano 001: limite por fonte = o maior entre 24 h e a frequência da fonte, mais 1 h de tolerância.

  **Resposta proposta:** separar dois indicadores. A proposta do plano vale para o segundo, não para o RNF02.

  **1. Saúde do coletor (RNF02, mantido ao pé da letra)**
  - Mede o tempo desde a última **tentativa de coleta bem-sucedida**: a página ou API respondeu e foi lida, havendo ou não item novo.
  - Toda fonte é verificada pelo menos a cada 6 h, independentemente da frequência de publicação. Uma fonte mensal continua sendo checada várias vezes por dia; o que é mensal é a publicação, não a coleta.
  - Cada execução faz até 3 novas tentativas com intervalo crescente. Se todas falharem, registra a falha, mas não alerta ainda.
  - **Alerta TI:** mais de 24 h sem nenhuma tentativa bem-sucedida. Com coletas a cada 6 h, isso significa umas 4 execuções seguidas falhando, o que elimina o alarme falso sem relaxar a regra.

  **2. Silêncio da fonte (indicador novo, onde entra a proposta do plano)**
  - Mede o tempo desde o último **item novo** publicado.
  - Limite por fonte = frequência esperada de publicação + tolerância de 25% (mínimo de 1 h). Exemplos: fonte diária = cerca de 30 h; fonte mensal = cerca de 38 dias.
  - O limite considera o calendário: fins de semana, feriados e dias sem expediente não contam para fontes de dias úteis (ex.: DOU). Deve haver uma suspensão manual por fonte para períodos conhecidos, como o defeso eleitoral, quando a Suframa e a Sefaz-AM ficaram de julho a outubro de 2026 sem publicar notícias.
  - **Ação:** aviso ao responsável pela fonte (não alarme de TI), porque silêncio pode ser normal ou indicar mudança de layout que o coletor não percebeu.

  **3. Detecção de quebra silenciosa**
  - Se a coleta "funciona" mas a página passa a retornar zero itens, ou muito menos que o habitual, tratar como falha de saúde do coletor (indicador 1), e não como silêncio. É o sinal típico de mudança de layout ou de página que passou a depender de JavaScript.

  **Proposta de redação para o RNF02:** "3 novas tentativas com intervalo crescente; fonte sem tentativa de coleta bem-sucedida por mais de 24 h alerta TI. A ausência de itens novos é monitorada à parte, com limite por fonte proporcional à frequência de publicação."


- **D001-17** `[Respondida]` O que conta como "bloqueio" para gerar evento de segurança (§6.9)? Proposta do plano 001: robots.txt que proíbe ou está inacessível, e respostas HTTP 401, 403 ou 429.

  **Resposta proposta:** confirma a base, com ajustes de classificação e de ação.

  **1. Eventos de bloqueio (geram evento de segurança e suspendem a fonte)**
  | Situação | Tratamento |
  |---|---|
  | robots.txt proíbe o caminho coletado | Não coletar. Evento imediato |
  | robots.txt retorna 5xx ou tempo esgotado | Tratar como proibição total (RFC 9309). Evento após persistir por 24 h; até lá, usar a última cópia válida do robots.txt, se houver |
  | HTTP 401 ou redirecionamento para página de login | Bloqueio: o sistema não faz login. Evento imediato |
  | HTTP 403 ou 451 | Bloqueio. Evento imediato |
  | Resposta 200 com página de desafio, captcha ou "acesso negado" | Bloqueio disfarçado. Evento imediato (detectar por marcadores no HTML e pela ausência da estrutura esperada) |

  **2. Não é bloqueio (falha de coleta, segue o RNF02 / D001-16)**
  | Situação | Tratamento |
  |---|---|
  | robots.txt retorna 404 ou outro 4xx | Coleta permitida (RFC 9309). Sem evento |
  | HTTP 429 isolado | Limite de taxa: respeitar o cabeçalho `Retry-After` e reduzir a frequência. Vira evento de bloqueio só se persistir por 3 execuções seguidas |
  | HTTP 5xx, tempo esgotado, erro de DNS ou TLS | Instabilidade do site: falha de coleta, sem evento de segurança |

  **3. Ações quando há bloqueio**
  - Suspender automaticamente a coleta daquela fonte. A retomada é manual, após análise.
  - Registrar o evento com fonte, URL, status, trecho da resposta e data/hora. Um evento por episódio, sem repetir a cada execução.
  - Avisar TI/segurança e o responsável pela fonte.

  **4. Regra de conduta (fixa)**
  - Diante de bloqueio, o sistema nunca tenta contornar: sem troca de IP, de user-agent, de proxy ou uso de navegador para burlar desafio. Se a fonte for essencial, o caminho é pedir acesso oficial ao órgão (ex.: canal de dados abertos, API ou liberação do IP do coletor).