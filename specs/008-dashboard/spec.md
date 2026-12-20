# Spec 008 — Dashboard

Status: **aprovada em 15/12/2026** (Kaike), atualizada em 08/12, 09/12 e 15/12/2026 (ver §9) · Prazo: até 23/12/2026 · Requisitos: DSH-01 a DSH-12 (locais); RNF04, RNF23, RNF24 · Interface: React (`/app`) sobre a API `/api` (Kaike, 15/12/2026)

## 1. Objetivo

Dar ao time fiscal uma visão única e rastreável do que importa: prioridades da semana, feed
separado entre Governo e Mercado, painel da Zona Franca com o Mapa de Benefícios, cartões por
tema, linha do tempo de vigências e plano de ação — em desktop e celular, tema claro e escuro,
sem gráficos em R$.

## 2. Usuários

- **Administradoras**: visão completa e acesso às ações de edição de cada feature.
- **Leitura**: mesma visão, sem ações de edição.

## 3. Rastreabilidade de requisitos

O documento v1.0 descreve o dashboard na seção 9, sem IDs, e com escopo financeiro (R$) fora do
MVP acordado. Os critérios usam IDs locais `DSH-xx`. Requisitos oficiais relacionados: **RNF24**
(DSH-07, DSH-08), **RNF23** (DSH-09, WCAG 2.1 AA) e RNF04 (carga em até 3 s).

**Desvio do RNF07:** o documento v1.0 prevê os perfis diretoria, fiscal, TI, comercial, jurídico e
auditor. No MVP, só o time fiscal acessa o painel (Princípio 4), com os perfis administradora e
leitura; o CA008-12 cobre o perfil leitura nesse sentido.
Referência: `referencia/requisitos-v1.0.md`.

| ID local | Descrição |
| --- | --- |
| DSH-01 | Bloco "Prioridades da semana" |
| DSH-02 | Feed separado Governo × Mercado |
| DSH-03 | Painel Zona Franca / Suframa com Mapa de Benefícios |
| DSH-04 | Cartões por tema |
| DSH-05 | Linha do tempo de vigências |
| DSH-06 | Bloco do plano de ação |
| DSH-07 | Data/hora da última atualização em toda tela |
| DSH-08 | Toda informação leva à fonte e ao diagnóstico |
| DSH-09 | Responsivo (desktop e celular), tema claro e escuro, WCAG 2.1 AA (RNF23) |
| DSH-10 | Sem gráficos/valores em R$ |
| DSH-11 | Cartão "Pendências de processamento", só para administradoras (D008-07) |
| DSH-12 | "Resumo do dia" na tela de início (implementado; Kaike, 15/12/2026) |

## 4. Histórias de usuário

- **H1** Como fiscal, quero abrir o painel na segunda-feira e ver as prioridades da semana.
- **H2** Como fiscal, quero separar o que é oficial do que é notícia de mercado.
- **H3** Como fiscal, quero um painel próprio da Zona Franca com o status de cada benefício.
- **H4** Como fiscal, quero ver por tema (locação, notas de débito, split payment, cClassTrib, fornecedores do Simples, compras públicas) o que há de novo.
- **H5** Como fiscal, quero uma linha do tempo do que entra em vigor e quando.
- **H6** Como fiscal, quero ver minhas ações, prazos e atrasos.
- **H7** Como fiscal, quero saber se os dados estão atualizados e se alguma fonte falhou.
- **H8** Como fiscal, quero consultar pelo celular.

## 5. Requisitos funcionais detalhados

### 5.1 Blocos
1. **Prioridades da semana** — janela para frente (D008-02, validada pelo fiscal): tudo o que está atrasado
   mais o que vence de hoje até hoje + 7 dias corridos. Entram itens oficiais `alta` (fora da linha
   de base) com data de referência na janela ou prazo vencido, diagnósticos aguardando revisão e
   ações abertas com prazo na janela ou atrasadas. Ordem (D008-05, validada pelo fiscal): atrasadas primeiro,
   depois prazo (sem prazo no fim), depois relevância, depois data de criação (a mais antiga
   primeiro). Cada linha mostra o tipo (item, diagnóstico ou ação). A D008-05 decide como itens,
   diagnósticos e ações se intercalam; **entre as ações**, vale a ordem sugerida de início da spec
   006 §5.6, a mesma do bloco "Plano de ação" (D008-11). Diagnóstico que substitui outro aparece logo
   depois das atrasadas, com o selo "substitui diagnóstico anterior" (D008-12, spec 006 §5.1).
   Só conta como substituição quando o diagnóstico anterior estava aprovado ou ajustado (mesma regra da 006, D006-28).
2. **Feed Governo** (oficial) e **Feed Mercado** (complementar), visualmente distintos; Mercado
   com o aviso "fonte complementar — não fundamenta diagnóstico" e o indicador "ato oficial
   encontrado / buscando". No Feed Governo, item com diagnóstico aprovado mostra o **efeito**
   (positivo, negativo, misto, neutro ou "a avaliar", com as pendências), com filtro por efeito.
   Os dois feeds têm também filtros por fonte e por relevância (D008-13, documento v1.0 seção 9).
   No Feed Mercado, proposições da Câmara e do Senado aparecem com o selo "Congresso — ainda não
   é norma", a situação atual e os eventos de tramitação relevantes.
   Itens ainda em avaliação aparecem no Feed Governo com o selo "em avaliação" e não entram nas
   contagens por relevância (D008-09).
   Itens da linha de base aparecem nos dois feeds agrupados num bloco recolhido, "Linha de base
   (N itens)", fora das contagens por relevância; não entram nas Prioridades nem nos cartões (D008-08).
3. **Zona Franca / Suframa** — itens da trilha `zona_franca`, Mapa de Benefícios com status e
   evidência, sugestões de status pendentes, alterações por capítulo da LC 214.
4. **Cartões por tema** — `locacao`, `notas_de_debito`, `split_payment`, `cclasstrib`,
   `fornecedores_simples`, `compras_publicas`: contagem de novidades, último item, diagnósticos
   pendentes. Os cartões seguem os temas do Perfil Fiscal vigente, de forma dinâmica (D008-04): os
   seis listados vêm primeiro, na ordem acima, e os demais temas depois, na ordem do Perfil. Cartões
   sem novidades nos últimos 7 dias ficam recolhidos.
5. **Linha do tempo de vigências** — datas de vigência e prazos (002) em ordem cronológica, com
   destaque para os próximos 30 dias e para "vigência não identificada".
6. **Plano de ação** — ações por status, responsável e prazo, na **ordem sugerida de início**
   com o destaque "Comece por aqui" (spec 006 §5.6); filtro "minhas ações". O filtro por status fica na
   tela de ações; o filtro por área do documento v1.0 (seção 9) fica fora do MVP (Kaike, 15/12/2026).
7. **Descartados** — aba recolhida (spec 004). Mesmo recolhida, mostra a quantidade de
   descartados com **sinalização de prazo** aguardando decisão do fiscal (spec 004 §5.4).
8. **Saúde da coleta** — estado de cada fonte (último sucesso, falha atual).
9. **Pendências de processamento** (DSH-11, D008-07) — visível só para administradoras (o perfil
   `leitura` não vê o cartão). Mostra as contagens da fila de revisão da spec 002 por motivo
   (vigência não identificada, classificação pendente, tipo de documento "outro"), a linha de base
   agrupada, as falhas de extração de texto e de geração de diagnóstico, as fontes em silêncio
   (D001-16) e as fontes suspensas por bloqueio (D001-17). Cada contagem leva à lista correspondente.
10. **Resumo do dia** (DSH-12) — na tela de início: saudação e até 7 frases sobre o que mudou desde a
   última visita da pessoa (sem visita anterior, nas últimas 24 h): itens novos de relevância `alta`, tramitação
   (andamento citado literalmente, com o aviso de que proposição ainda não é norma), vigências próximas,
   revisões, ações, alertas e coleta. Montado por código, sem IA e sem valores em R$; cada frase leva ao item ou
   à tela correspondente (RNF24). Já implementado na demo; entra nesta spec como está (Kaike, 15/12/2026).

### 5.2 Requisitos gerais
- **Toda tela** mostra "Atualizado em dd/mm/aaaa hh:mm (horário de São Paulo)" — momento da última
  coleta bem-sucedida — e um aviso se alguma fonte está `com_falha`.
- **Toda informação** é clicável até: item normativo → fonte original (URL), versão (hash), data
  de captura → diagnóstico (se houver).
- **Toda contagem** exibida (novidades por tema, contagens por relevância, Zona Franca, Pendências,
  Descartados) leva à lista dos itens que a compõem, e cada item da lista segue a regra acima
  (RNF24: a fonte de cada número).
- Responsivo (≥ 360 px de largura), tema claro e escuro (segue o sistema, com alternância manual).
- **Sem gráficos ou valores em R$.** Contagens e prazos são permitidos. Títulos e ementas das fontes
  podem conter "R$": são exibidos como citação, marcados como texto literal da fonte (D008-06).
- Acessibilidade conforme **WCAG 2.1 nível AA** (RNF23), nos dois temas: contraste mínimo de
  4,5:1 para texto (3:1 para texto grande e componentes de interface), navegação completa por
  teclado com foco visível, rótulos para leitores de tela e nenhuma informação transmitida só
  por cor (relevância e status também por texto ou ícone).
- Identidade visual: marca **"Nemo por ClearIT"** (logo, favicon e títulos), confirmada em 09/12/2026 (D008-03).
- Textos em pt-BR; datas `dd/mm/aaaa`.
- Interface oficial: React (`/app`), consumindo a API `/api` documentada em OpenAPI (Kaike, 15/12/2026).
  As telas Jinja2 da demo saem depois que o React cobrir todos os blocos (plano 008).

## 6. Critérios de aceite

**CA008-01 — Prioridades** (DSH-01)
Dado 2 itens `alta` com data de referência nos próximos 7 dias, 1 diagnóstico aguardando revisão,
1 ação vencendo em 3 dias e 1 ação atrasada,
Quando a fiscal abrir o dashboard,
Então os 5 aparecem em "Prioridades da semana", a atrasada primeiro e os demais por prazo, relevância
e data de criação, cada um com o seu tipo (D008-02 e D008-05).

**CA008-02 — Governo × Mercado** (DSH-02, Princípio 1)
Dado itens oficiais e complementares,
Quando o feed for exibido,
Então cada item aparece só no feed do seu papel, e os de Mercado mostram o aviso de fonte complementar.

**CA008-03 — Zona Franca** (DSH-03)
Dado o Mapa de Benefícios versão 0 e um item da Suframa,
Quando o painel Zona Franca for aberto,
Então mostra os 4 benefícios com status `em_duvida` e o item da Suframa.

**CA008-04 — Cartões por tema** (DSH-04)
Dado itens com tema `split_payment`,
Quando o cartão "Split payment" for exibido,
Então mostra a contagem correta e o último item, com link; há um cartão para cada tema do Perfil
Fiscal vigente, e os temas sem novidades nos últimos 7 dias ficam recolhidos (D008-04).

**CA008-05 — Linha do tempo** (DSH-05)
Dado itens com vigência em 15/11, 01/12/2026 e um com vigência não identificada,
Quando a linha do tempo for exibida,
Então aparecem em ordem, com destaque para os próximos 30 dias, e o não identificado em seção própria.

**CA008-06 — Plano de ação** (DSH-06)
Dado ações em vários status,
Quando o bloco for exibido,
Então mostra status, responsável, prazo e marca as atrasadas.

**CA008-07 — Última atualização** (DSH-07, Princípio 5)
Dado qualquer tela do sistema,
Quando for exibida,
Então mostra data/hora da última atualização em horário de São Paulo, e o aviso de falha quando houver fonte `com_falha`.

**CA008-08 — Rastreabilidade** (DSH-08, Princípio 7)
Dado qualquer item exibido em qualquer bloco,
Quando a fiscal clicar,
Então chega à fonte, versão, data de captura e ao diagnóstico, se existir.

**CA008-09 — Celular** (DSH-09)
Dado uma tela de 375 px de largura,
Quando o dashboard for aberto,
Então todos os blocos são legíveis sem rolagem horizontal.

**CA008-10 — Tema escuro** (DSH-09)
Dado o sistema operacional em tema escuro,
Quando o dashboard for aberto,
Então é exibido em tema escuro, com alternância manual disponível.

**CA008-11 — Sem R$** (DSH-10, Princípio 2)
Dado qualquer tela,
Quando um teste varrer o HTML renderizado,
Então não há "R$" no texto gerado pelo sistema; trechos marcados como texto literal da fonte são
ignorados (D008-06).

**CA008-12 — Perfil leitura** (RNF07)
Dado uma usuária `leitura`,
Quando abrir o dashboard,
Então vê os blocos sem botões de edição/aprovação e sem o cartão "Pendências de processamento".

**CA008-13 — Acessibilidade** (DSH-09, RNF23)
Dado o dashboard nos temas claro e escuro,
Quando rodar a verificação automática de acessibilidade e a navegação for feita só pelo teclado,
Então não há violações de nível A ou AA e todos os blocos e ações são alcançáveis com foco visível.

**CA008-14 — Efeito no feed** (RN11, RN12)
Dado itens com diagnóstico aprovado de efeito `negativo` e `a_avaliar`,
Quando o Feed Governo for exibido,
Então cada item mostra o efeito em texto, o `a_avaliar` mostra as pendências, e o filtro por efeito funciona.

**CA008-15 — Proposições no Feed Mercado** (DSH-02, Princípio 1)
Dado uma proposição da Câmara com evento de aprovação em plenário,
Quando o feed for exibido,
Então ela aparece só no Feed Mercado, com o selo "Congresso — ainda não é norma", a situação e o evento.

**CA008-16 — Desempenho** (RNF04, D008-10)
Dado 12 meses de dados em volume de referência, numa VM dimensionada conforme a D002-16,
Quando o dashboard for carregado repetidas vezes,
Então o carregamento inicial leva até 3 s em pelo menos 95% das medições.

**CA008-17 — Pendências de processamento** (DSH-11, D008-07)
Dado 2 itens com vigência não identificada na fila de revisão, 1 falha de extração e 1 fonte suspensa por bloqueio,
Quando uma administradora abrir o dashboard,
Então o cartão "Pendências de processamento" mostra cada contagem, e cada uma leva à lista correspondente.

**CA008-18 — Em avaliação no Feed Governo** (DSH-02, D008-09)
Dado 1 item oficial `alta` já avaliado e 1 item oficial ainda em avaliação,
Quando o Feed Governo for exibido,
Então os dois aparecem, o segundo com o selo "em avaliação", e só o primeiro entra na contagem de `alta`.

**CA008-19 — Linha de base nos feeds** (DSH-02, D008-08)
Dado 3 itens oficiais da linha de base e 1 item oficial `alta` novo,
Quando o dashboard for aberto,
Então o Feed Governo mostra o item novo e o bloco recolhido "Linha de base (3 itens)", e os itens da linha de base
não aparecem nas Prioridades nem nos cartões por tema.

**CA008-20 — Contagem leva aos itens** (DSH-08, RNF24)
Dado o cartão "Split payment" com contagem 3,
Quando a fiscal clicar na contagem,
Então vê a lista com os 3 itens, cada um com link para fonte, versão e data de captura.

**CA008-21 — Ações e substituições nas Prioridades** (DSH-01, D008-11, D008-12)
Dado 3 ações abertas na janela, 1 delas atrasada, 1 diagnóstico que substitui outro aprovado, aguardando revisão, e
1 diagnóstico que aponta para um anterior não aprovado,
Quando a fiscal abrir o dashboard,
Então as ações aparecem nas Prioridades na mesma ordem relativa do bloco "Plano de ação" (spec 006 §5.6), e o
primeiro diagnóstico aparece logo depois das atrasadas, com o selo "substitui diagnóstico anterior"; o segundo segue a
ordem comum, sem selo.

**CA008-22 — Filtros do feed** (DSH-02, D008-13)
Dado itens de duas fontes e de relevâncias `alta` e `media` no Feed Governo,
Quando a fiscal filtrar por uma fonte e pela relevância `alta`,
Então só aparecem os itens `alta` daquela fonte, e o mesmo filtro funciona no Feed Mercado.

**CA008-23 — Resumo do dia** (DSH-12, RNF24, Princípio 2)
Dado 2 itens novos de relevância `alta` e 1 ação vencendo desde a última visita da fiscal,
Quando ela abrir a tela de início,
Então o resumo mostra uma frase para cada um, sem valores em R$, e cada frase leva ao item ou à ação.

## 7. Fora do escopo

- Gráficos financeiros e impacto em R$.
- Relatório mensal para a diretoria.
- Painel para TI ou diretoria.
- Aplicativo nativo de celular.

## 8. Dúvidas em aberto

- **D008-01** ✅ **Resolvida** (documento v1.0): o dashboard está na seção 9, sem IDs. Relacionados: RNF04, RNF23 e RNF24. Os IDs locais DSH-xx continuam valendo.

- **D008-02** `[RESPONDIDA]` "Prioridades da semana": semana corrente (segunda a domingo) ou últimos 7 dias corridos?

  **Resposta proposta:** nenhuma das duas. Como o bloco trata de prioridades, a janela olha para frente: tudo o que está atrasado mais o que vence nos **próximos 7 dias corridos**, a partir de hoje. A janela móvel evita o bloco quase vazio no domingo e cheio na segunda, e é coerente com a janela de 7 dias da ordem de início (D006-13). *(Nota de 15/12/2026: a regra final da D006-13 não tem mais janela de 7 dias; usa 2 dias e faixas de 30 e 90 dias. Justificativa atualizada em 15/12/2026: a janela de 7 dias corridos vem do próprio nome do bloco, "da semana", e não da 006; a ordem entre as ações segue a 006, ver D008-11.)*

  **Decisão de 30/11/2026 (presumida):** adotada a resposta proposta, aplicada no §5.1 e no CA008-01 e implementada como `PRESUMIDO(fis-d008)`. Fica para validação do fiscal porque define o que conta como prioridade da semana (prioridade de negócio).

  ✅ **Validação do fiscal de 15/12/2026: Bianca e Katiane confirmaram a resposta proposta (opção "a").** A janela é tudo o que está atrasado mais o que vence nos próximos 7 dias corridos. O marcador `PRESUMIDO(fis-d008)` e o selo na tela saem do código na T01 do plano.

- **D008-03** `[RESPONDIDA]` Há identidade visual da ClearIT (cores, logo, fonte) a seguir?

  **Proposta de encaminhamento:** solicitar ao marketing da ClearIT o manual de marca (logo em SVG, cores e fonte). Até a resposta, o desenvolvimento usa um tema neutro, com cores e fontes definidas como variáveis em um único arquivo, para que a troca pela identidade oficial não exija mudar as telas.

  ⚠️ **Atualização de 08/12/2026:** em 07/12/2026 o frontend adotou a marca "Nemo por ClearIT" (logo, favicon, títulos e e-mails; commit `77a85bd`), sem registro em nenhuma spec. Perguntar ao Kaike se é a identidade oficial. Se for, esta dúvida fica respondida e a marca entra no §5.2.

  ✅ **Resposta do Kaike de 09/12/2026:** sim, "Nemo por ClearIT" é a identidade oficial e já está no dashboard. Aplicada no §5.2.

- **D008-04** `[RESPONDIDA]` Os cartões por tema são fixos (os seis listados) ou seguem todos os temas do Perfil Fiscal?

  **Resposta proposta:** seguem os temas do Perfil Fiscal, de forma dinâmica. Os seis listados são a ordem padrão de exibição; temas novos entram depois deles. Cartões sem itens no período ficam recolhidos.

  **Decisão de 30/11/2026:** seguir a resposta proposta. Aplicada no §5.1 e no CA008-04.

- **D008-05** `[RESPONDIDA]` Como ordenar "Prioridades da semana", que mistura itens, diagnósticos e ações? Proposta do plano 008: atrasadas, depois por prazo, depois por relevância.

  **Resposta proposta:** sim, seguir a proposta. Desempate final: data de criação (mais antiga primeiro). Cada linha mostra o tipo (item, diagnóstico ou ação), para a usuária distinguir o que está vendo.

  **Decisão de 30/11/2026 (presumida):** adotada a resposta proposta, aplicada no §5.1 e no CA008-01 e implementada como `PRESUMIDO(fis-d008)`. Fica para validação do fiscal pelo mesmo motivo da D008-02. O ADR-96 do plano 008 diverge e será revisto na revisão do plano.

  ✅ **Validação do fiscal de 15/12/2026: Bianca e Katiane confirmaram a resposta proposta (opção "a").** O prazo vem antes da relevância. O ADR-96 do plano v2 (15/12/2026) já segue esta ordem.

- **D008-06** `[RESPONDIDA]` Títulos e ementas das fontes podem conter "R$". Eles contam como texto citado (permitido) no teste do CA008-11? Proposta: sim, marcados como texto literal da fonte.

  **Resposta proposta:** sim, seguir a proposta. O texto da fonte é exibido com marcação visual de citação, e o teste do CA008-11 verifica a ausência de "R$" apenas no texto gerado pelo sistema, ignorando os trechos marcados como literais.

  **Decisão técnica de 09/12/2026, sem consulta ao fiscal (orientação do Kaike: só vai ao fiscal o que é necessariamente dele):** seguir a resposta proposta. Aplicada no §5.2 e no CA008-11. O código da demo já marca o texto da fonte com a classe `trecho-fonte`.

- **D008-07** `[RESPONDIDA]` A fila de revisão da spec 002 (vigência não identificada, classificação pendente) e as falhas de processamento aparecem no dashboard? O plano 002 conta com isso, mas a spec 008 não prevê.

  **Resposta proposta:** sim. Incluir na spec 008 um cartão "Pendências de processamento", visível só para administradoras (não para o perfil `leitura`), com:
  - quantidade de itens na fila de revisão, por motivo (vigência não identificada, classificação pendente);
  - falhas de processamento e de coleta, incluindo os indicadores de saúde do coletor e de silêncio da fonte (D001-16) e os eventos de bloqueio (D001-17).

  Cada contagem leva à lista correspondente. Criar o ID DSH correspondente na spec 008.

  **Decisão de 30/11/2026:** seguir a resposta proposta. Criados o DSH-11, o item 9 do §5.1 e o CA008-17; o CA008-12 passa a cobrir o perfil `leitura`. A implementação inclui ainda o motivo "tipo de documento outro" da fila de revisão e a linha de base agrupada.

- **D008-08** `[RESPONDIDA]` Itens da linha de base aparecem nos feeds? Proposta: agrupados e recolhidos.

  **Resposta proposta:** sim, seguir a proposta, mantendo a mesma regra da fila de revisão (D002-10).

  **Decisão técnica de 09/12/2026, sem consulta ao fiscal (orientação do Kaike: só vai ao fiscal o que é necessariamente dele):** seguir a resposta proposta. Aplicada no §5.1 e no CA008-19. Itens da linha de base também ficam fora das Prioridades e dos cartões por tema, como já faz o código da demo.

- **D008-09** `[RESPONDIDA]` Itens ainda em avaliação aparecem no Feed Governo? Proposta: sim, com o selo "em avaliação".

  **Resposta proposta:** sim, seguir a proposta. Enquanto estiverem em avaliação, não entram nas contagens por relevância dos cartões.

  **Decisão de 30/11/2026:** seguir a resposta proposta. Aplicada no §5.1 e no CA008-18.

- **D008-10** `[RESPONDIDA]` Criar o CA008-16 para o RNF04 (dashboard em até 3 s com 12 meses de dados)? O plano já testa assim.

  **Resposta proposta:** sim, criar o CA008-16, especificando as condições do teste: carga de 12 meses de dados em volume de referência, VM dimensionada conforme a D002-16 e meta de até 3 s no carregamento inicial em 95% das medições.

  **Decisão técnica de 09/12/2026, sem consulta ao fiscal (orientação do Kaike: só vai ao fiscal o que é necessariamente dele):** seguir a resposta proposta. Criado o CA008-16. Ficou fora da demo de 01/12; entra nas tarefas definitivas.

- **D008-11** `[RESPONDIDA]` Em "Prioridades da semana", as ações seguem a ordem da spec 006? Hoje a mesma ação aparece em ordens diferentes na mesma tela: no bloco "Plano de ação", pela ordem da 006 §5.6 (atrasadas, até 2 dias, faixas de 30 e 90 dias, menor esforço); nas Prioridades, pela D008-05 (atrasadas, prazo, relevância, criação). Proposta: entre as ações, as Prioridades usam a mesma ordem da 006; a D008-05 só decide como itens, diagnósticos e ações se intercalam.

  **Decisão técnica de 15/12/2026, sem consulta ao fiscal (orientação do Kaike: só vai ao fiscal o que é necessariamente dele):** seguir a proposta. É alinhamento com uma regra já decidida na spec 006. Aplicada no §5.1 e no CA008-21.

- **D008-12** `[RESPONDIDA]` Diagnóstico que substitui outro vem primeiro nas Prioridades? A spec 006 §5.1 diz que ele recebe prioridade para revisão, mas, pela D008-05, diagnóstico não tem prazo e cai para o fim da lista. Proposta: sim, ele aparece logo depois das atrasadas, com o selo "substitui diagnóstico anterior".

  **Decisão técnica de 15/12/2026, sem consulta ao fiscal (orientação do Kaike: só vai ao fiscal o que é necessariamente dele):** seguir a proposta, coerente com a spec 006 §5.1. Aplicada no §5.1 e no CA008-21.

  **Complemento de 15/12/2026 (decisão técnica do responsável pela spec, alinhada com a Ágatha na D006-28):** a marca é o campo `substitui_diagnostico_id`, que sempre aponta para o diagnóstico anterior do item. O selo e a posição só valem quando o anterior estava aprovado ou ajustado, como a prioridade na fila da 006. Aplicado no §5.1 e no CA008-21.

- **D008-13** `[RESPONDIDA]` O feed ganha filtros por fonte e por relevância? O documento v1.0 (seção 9) pede filtros por fonte, relevância e efeito; a spec só tem o filtro por efeito. Proposta: sim, incluir os dois filtros no Feed Governo e no Feed Mercado.

  **Decisão técnica de 15/12/2026, sem consulta ao fiscal (orientação do Kaike: só vai ao fiscal o que é necessariamente dele):** seguir a proposta; o documento v1.0 já pede os filtros. Aplicada no §5.1 e no CA008-22.

- **D008-14** `[RESPONDIDA]` Qual é o "volume de referência" do CA008-16? Nenhuma spec fixa o número de itens por dia. Proposta (padrão do `painel dev semear`, T10): por dia útil, 40 itens oficiais (DOU já filtrado pelos termos da D001-15, mais CGIBS, Receita, NF-e e Suframa) e 15 complementares (notícias e proposições), cerca de 14 mil itens em 12 meses. Distribuição: alta 3%, média 12%, baixa 55% e não se aplica 30%; cerca de 1.600 diagnósticos e 2.500 ações. Os números são parâmetros do comando; depois da primeira semana de coleta real, o volume medido substitui a estimativa.

  **Decisão técnica de 16/12/2026, sem consulta ao fiscal (orientação do Kaike: só vai ao fiscal o que é necessariamente dele):** seguir a proposta. É o padrão do `painel dev semear` (T10) e a base da medição do CA008-16 (T11).

- **D008-15** `[PRESUMIDA]` `PRESUMIDO(fis-d008-visualizador-texto)` Como a fiscal lê o documento do item sem sair do painel, se o original de portal (HTML) só baixa como anexo (ADR-92)? Decisão de 20/12/2026, aprovada pelo usuário, para validação do fiscal:
  - o visualizador (`/app/itens/{id}/texto`, sobre `GET /api/itens/{id}/texto`) mostra **só o texto extraído**, como texto puro, página a página, com método de extração, versão do documento (número, hash curto, captura) e o link do original; nada do HTML do portal roda na origem do painel;
  - o original HTML continua baixando como anexo com CSP `sandbox` (CA008-08, ADR-92); PDF e texto puro continuam abrindo na aba;
  - na página do item, o link principal passa a ser o **documento** (`url_documento`, versão mais recente); o endereço onde o item foi visto vira "Página da fonte" (`item.url_fonte`);
  - a semente da demo arquiva um original fictício (texto puro) de cada item oficial fictício, para o visualizador e o "Abrir o original" funcionarem na demonstração; notícias e proposições continuam sem documento.

## 9. Atualização de 08/12, 09/12 e 15/12/2026

Alinha a spec às respostas de 30/11/2026, registradas no adendo de 01/12 do plano 008, e ao código da demo
(`src/painel/dashboard/`), que já segue essas respostas.

### 9.1 Aplicado no corpo da spec

- §3: novo DSH-11 (Pendências de processamento).
- §5.1: Prioridades com janela para frente e ordem explícita (D008-02 e D008-05, presumidas); cartões dinâmicos
  pelo Perfil Fiscal (D008-04); "em avaliação" no Feed Governo (D008-09); novo bloco 9, Pendências (D008-07).
- §6: CA008-01, CA008-04 e CA008-12 reescritos; novos CA008-17 e CA008-18.
- Em 09/12/2026, decisões técnicas sem consulta ao fiscal: D008-06 (§5.2 e CA008-11), D008-08 (§5.1 e novo
  CA008-19) e D008-10 (novo CA008-16).
- Em 09/12/2026, resposta do Kaike: D008-03 respondida (marca "Nemo por ClearIT", §5.2).

### 9.2 O que falta para a aprovação

- ✅ **Aprovada pelo Kaike em 15/12/2026**, com o plano e as tarefas; prazo de implementação até 23/12/2026.
- **Validação do fiscal:** ✅ D008-02 e D008-05 confirmadas por Bianca e Katiane em 15/12/2026 (opção "a" nas duas).
- Em 15/12/2026: D008-11 a D008-13 respondidas como decisões técnicas (alinhamento com a spec 006 e com o
  documento v1.0), sem consulta ao fiscal; aplicadas no §5.1 e nos CA008-21 e CA008-22.
- **Plano 008:** revisado em 15/12/2026 (v2, a partir da demo). Falta aprovar; as tarefas definitivas vêm depois.
  A correção do teste do CA008-11 é a T01 do plano.
- Em 15/12/2026, respostas do Kaike: a interface oficial é o React (§5.2); o "Resumo do dia" entra como está
  implementado (DSH-12, §5.1 item 10, CA008-23); as datas de semana prevista eram da demo e saíram da spec.
- Em 15/12/2026, segunda resposta do Kaike ("Pode e Finaliza"): filtro por área do bloco Plano de ação fora do
  MVP (§5.1 item 6); "time de IA" = equipe ClearAI, confirmado pelo responsável pela spec.

