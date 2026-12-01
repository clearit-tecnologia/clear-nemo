# Spec 008 — Dashboard

Status: **rascunho (CHECKPOINT 1)** · Requisitos: DSH-01 a DSH-10 (locais); RNF23, RNF24 · Semana: 16/11 a 20/11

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
1. **Prioridades da semana** — itens `alta` dos últimos 7 dias + diagnósticos aguardando revisão
   + ações que vencem nos próximos 7 dias + atrasadas. Ordenadas por prioridade e prazo.
2. **Feed Governo** (oficial) e **Feed Mercado** (complementar), visualmente distintos; Mercado
   com o aviso "fonte complementar — não fundamenta diagnóstico" e o indicador "ato oficial
   encontrado / buscando". No Feed Governo, item com diagnóstico aprovado mostra o **efeito**
   (positivo, negativo, misto, neutro ou "a avaliar", com as pendências), com filtro por efeito.
   No Feed Mercado, proposições da Câmara e do Senado aparecem com o selo "Congresso — ainda não
   é norma", a situação atual e os eventos de tramitação relevantes.
3. **Zona Franca / Suframa** — itens da trilha `zona_franca`, Mapa de Benefícios com status e
   evidência, sugestões de status pendentes, alterações por capítulo da LC 214.
4. **Cartões por tema** — `locacao`, `notas_de_debito`, `split_payment`, `cclasstrib`,
   `fornecedores_simples`, `compras_publicas`: contagem de novidades, último item, diagnósticos
   pendentes. Os temas vêm do Perfil Fiscal.
5. **Linha do tempo de vigências** — datas de vigência e prazos (002) em ordem cronológica, com
   destaque para os próximos 30 dias e para "vigência não identificada".
6. **Plano de ação** — ações por status, responsável e prazo, na **ordem sugerida de início**
   com o destaque "Comece por aqui" (spec 006 §5.6); filtro "minhas ações".
7. **Descartados** — aba recolhida (spec 004). Mesmo recolhida, mostra a quantidade de
   descartados com **sinalização de prazo** aguardando decisão do fiscal (spec 004 §5.4).
8. **Saúde da coleta** — estado de cada fonte (último sucesso, falha atual).

### 5.2 Requisitos gerais
- **Toda tela** mostra "Atualizado em dd/mm/aaaa hh:mm (horário de São Paulo)" — momento da última
  coleta bem-sucedida — e um aviso se alguma fonte está `com_falha`.
- **Toda informação** é clicável até: item normativo → fonte original (URL), versão (hash), data
  de captura → diagnóstico (se houver).
- Responsivo (≥ 360 px de largura), tema claro e escuro (segue o sistema, com alternância manual).
- **Sem gráficos ou valores em R$.** Contagens e prazos são permitidos.
- Acessibilidade conforme **WCAG 2.1 nível AA** (RNF23), nos dois temas: contraste mínimo de
  4,5:1 para texto (3:1 para texto grande e componentes de interface), navegação completa por
  teclado com foco visível, rótulos para leitores de tela e nenhuma informação transmitida só
  por cor (relevância e status também por texto ou ícone).
- Textos em pt-BR; datas `dd/mm/aaaa`.

## 6. Critérios de aceite

**CA008-01 — Prioridades** (DSH-01)
Dado 2 itens `alta` da semana, 1 diagnóstico aguardando revisão e 1 ação vencendo em 3 dias,
Quando a fiscal abrir o dashboard,
Então os 4 aparecem em "Prioridades da semana", ordenados por prioridade e prazo.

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
Então mostra a contagem correta e o último item, com link.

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
Então não há "R$" fora de trechos citados de normas.

**CA008-12 — Perfil leitura** (RNF07)
Dado uma usuária `leitura`,
Quando abrir o dashboard,
Então vê os blocos sem botões de edição/aprovação.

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

## 7. Fora do escopo

- Gráficos financeiros e impacto em R$.
- Relatório mensal para a diretoria.
- Painel para TI ou diretoria.
- Aplicativo nativo de celular.

## 8. Dúvidas em aberto

- **D008-01** ✅ **Resolvida** (documento v1.0): o dashboard está na seção 9, sem IDs. Relacionados: RNF04, RNF23 e RNF24. Os IDs locais DSH-xx continuam valendo.

- **D008-02** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` "Prioridades da semana": semana corrente (segunda a domingo) ou últimos 7 dias corridos?

  **Resposta proposta:** nenhuma das duas. Como o bloco trata de prioridades, a janela olha para frente: tudo o que está atrasado mais o que vence nos **próximos 7 dias corridos**, a partir de hoje. A janela móvel evita o bloco quase vazio no domingo e cheio na segunda, e é coerente com a janela de 7 dias da ordem de início (D006-13).

- **D008-03** `[PRECISA ESCLARECER]` Há identidade visual da ClearIT (cores, logo, fonte) a seguir?

  **Proposta de encaminhamento:** solicitar ao marketing da ClearIT o manual de marca (logo em SVG, cores e fonte). Até a resposta, o desenvolvimento usa um tema neutro, com cores e fontes definidas como variáveis em um único arquivo, para que a troca pela identidade oficial não exija mudar as telas.

- **D008-04** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` Os cartões por tema são fixos (os seis listados) ou seguem todos os temas do Perfil Fiscal?

  **Resposta proposta:** seguem os temas do Perfil Fiscal, de forma dinâmica. Os seis listados são a ordem padrão de exibição; temas novos entram depois deles. Cartões sem itens no período ficam recolhidos.

- **D008-05** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` Como ordenar "Prioridades da semana", que mistura itens, diagnósticos e ações? Proposta do plano 008: atrasadas, depois por prazo, depois por relevância.

  **Resposta proposta:** sim, seguir a proposta. Desempate final: data de criação (mais antiga primeiro). Cada linha mostra o tipo (item, diagnóstico ou ação), para a usuária distinguir o que está vendo.

- **D008-06** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` Títulos e ementas das fontes podem conter "R$". Eles contam como texto citado (permitido) no teste do CA008-11? Proposta: sim, marcados como texto literal da fonte.

  **Resposta proposta:** sim, seguir a proposta. O texto da fonte é exibido com marcação visual de citação, e o teste do CA008-11 verifica a ausência de "R$" apenas no texto gerado pelo sistema, ignorando os trechos marcados como literais.

- **D008-07** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` A fila de revisão da spec 002 (vigência não identificada, classificação pendente) e as falhas de processamento aparecem no dashboard? O plano 002 conta com isso, mas a spec 008 não prevê.

  **Resposta proposta:** sim. Incluir na spec 008 um cartão "Pendências de processamento", visível só para administradoras (não para o perfil `leitura`), com:
  - quantidade de itens na fila de revisão, por motivo (vigência não identificada, classificação pendente);
  - falhas de processamento e de coleta, incluindo os indicadores de saúde do coletor e de silêncio da fonte (D001-16) e os eventos de bloqueio (D001-17).

  Cada contagem leva à lista correspondente. Criar o ID DSH correspondente na spec 008.

- **D008-08** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` Itens da linha de base aparecem nos feeds? Proposta: agrupados e recolhidos.

  **Resposta proposta:** sim, seguir a proposta, mantendo a mesma regra da fila de revisão (D002-10).

- **D008-09** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` Itens ainda em avaliação aparecem no Feed Governo? Proposta: sim, com o selo "em avaliação".

  **Resposta proposta:** sim, seguir a proposta. Enquanto estiverem em avaliação, não entram nas contagens por relevância dos cartões.

- **D008-10** `[PROPOSTA — AGUARDA CONFIRMAÇÃO]` Criar o CA008-16 para o RNF04 (dashboard em até 3 s com 12 meses de dados)? O plano já testa assim.

  **Resposta proposta:** sim, criar o CA008-16, especificando as condições do teste: carga de 12 meses de dados em volume de referência, VM dimensionada conforme a D002-16 e meta de até 3 s no carregamento inicial em 95% das medições.
