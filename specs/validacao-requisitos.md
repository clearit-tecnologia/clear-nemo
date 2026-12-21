# Validação das specs contra o documento de requisitos v1.0

Data: 29/10/2026 · Base: `referencia/requisitos-v1.0.md` (transcrição de `~/requisitos.docx`,
conferida com `~/requisitos.pdf`) e `referencia/ata-2026-10-27.md` (reunião com o Fiscal) · Specs avaliadas: 001 a 010 (CHECKPOINT 1) e `constitution.md` v1.0.

## 0. Decisão (29/10/2026)

**Prevalecem o escopo e as prioridades das specs**, definidos no prompt inicial do MVP e acordados
diretamente com o cliente (caminho A da seção 4). O documento de requisitos v1.0 passa a ser
**referência de rastreabilidade**: os IDs oficiais são usados nas specs, mas o roadmap e a regra
"Alta = MVP" do documento não definem a ordem de entrega.

Consequências:

- Os conflitos C1, C2, C3, C5, C11 e C12 (seção 3) ficam resolvidos **a favor das specs**: MVP sem
  R$, sem calculadora e sem validação de XML; 2 perfis; alertas só para o time fiscal; dashboard
  sem R$; adaptador de IA local por padrão; chatbot mantido.
- Requisitos do documento fora do MVP (RF08, RF09, RF12, RF15–RF25, RF27, RF28, RF37, RN01–RN09,
  RN17–RN20 etc.) continuam registrados na seção 4 para as próximas fases; o desenho não deve
  bloqueá-los (Princípio 8).
- **Sugestões compatíveis com o acordado — aplicadas em 29/10/2026:**
  - C4: alerta alto em até 15 min (spec 009).
  - C6: critérios não financeiros da RN10 como regras de elevação (spec 004 §5.3, CA004-13 a 17,
    novas dúvidas D004-08 e D004-09).
  - C9 (parte SVRS): tabelas de CST e cClassTrib do Portal DF-e SVRS como fonte oficial (spec 001
    §6.10, CA001-20/21, D001-12) e diff determinístico de tabela (spec 002 §5.5, CA002-16).
  - C14: WCAG 2.1 AA no dashboard (spec 008, CA008-13).
  - C15: justificativa obrigatória na edição do Perfil Fiscal (spec 003, CA003-16).
  - RN19: ação de TI 15 dias antes da produção de nova NT, gerada por código e sujeita à aprovação
    do fiscal (spec 005 §5.7, CA005-16/17), com datas tipadas da NT na spec 002 (CA002-15).
  - C7: efeito `a_avaliar` com pendências obrigatórias e critérios qualitativos da RN11 (spec 005
    §5.8, spec 006 §5.5, spec 008 feed).
  - C16: `requer_juridico` calculado por código (RN16 + reforço por termos), baixa confiança
    destacada (RN14) e ação obrigatória "Submeter ao jurídico" (spec 005 §5.9, spec 006 §5.5).
  - C10: TI recebe só os alertas de falha de coleta, incluindo fonte sem coleta há mais de 24 h
    (spec 001 §6.8, spec 009 ALR-02, nova dúvida D009-07). Alertas de conteúdo seguem só para o fiscal.
  - C9 (Câmara/Senado): APIs de dados abertos como fontes complementares, com eventos de
    tramitação e vínculo à lei quando sancionada (spec 001 §6.11, spec 002 tipo `proposicao`,
    specs 008 e 009; nova dúvida D001-13).
- **Decididas sem mudança de escopo (29/10/2026):**
  - C8: o RF03 continua só como detector de mudança de versão; a comparação de alíquotas fica
    com o time da ClearIT, fora do sistema (spec 001).
  - C13: regime **Lucro Real** confirmado; regras do Simples interessam quando as entradas vêm
    de optantes do Simples (spec 003).
  - D001-13: busca no Congresso também pelos termos "IBS", "CBS" e "reforma tributária".

## 0.1 Ata de 27/10/2026 (`referencia/ata-2026-10-27.md`)

**Confirma o que está nas specs:** primeira entrega com coleta, exibição de normas e notícias,
dashboard, análise de impacto por IA com fontes e trechos, chatbot (agora **prioritário**) e
priorização de ações por vigência e esforço; XML, ERP e calculadora fora da primeira entrega;
Lucro Real com regras do Simples só para as entradas; cClassTrib de IBS/CBS no painel; acesso
restrito ao Fiscal; diretoria sem alertas no MVP.

**Responde dúvidas:**
- RN25 "aceito com ressalvas": a ressalva é que o acesso aos dados fica restrito ao Fiscal.
- D010-02 resolvida; anotações em D002-06, D006-01 e D010-04.
- DIA-02 (prioridade) passa a ser rastreada ao RF07, como pedido na reunião.
- Simples: o caso é de **fornecedores** de pequeno porte, não de clientes.

**Conflitos com decisões desta revisão — decididos em 29/10/2026:**
- **Alerta à TI nas falhas de coleta (C10, ALR-02).** A ata diz "remover TI dos destinatários" e
  que "TI interna e SOC não terão ação". O contexto era o alerta de relevância, mas a frase é
  geral. **Decisão:** tudo o que é desenvolvimento, segurança e infraestrutura vai para a
  **equipe ClearAI**. Falhas de coleta e eventos de segurança e integridade são alertados a ela
  (specs 001, 009 e 010). A ação da RN19 passa a ser acompanhar a adequação com o fornecedor
  do sistema fiscal (spec 005), porque o sistema é externo.
- **Eventos de segurança para o SOC** (specs 001 e 010, syslog). A ata diz que o SOC não terá
  ação no tema tributário. **Decisão:** o SOC sai; os eventos de segurança vão para a equipe ClearAI.
- **RF08 (cadastro manual de norma).** No documento, o Fiscal escreveu "não considero viável"; na
  ata ficou "restringir a Bianca e Katiane", sem dizer em que fase. As specs mantêm o RF08 fora
  da primeira entrega, só para administradoras.

**Sugestões novas:**
- ✅ Aplicada — Mapa de Benefícios: incluir o status `substituido` (a ata fala em "mantidos, extintos ou
  substituídos"; hoje há `mantido`, `alterado`, `extinto` e `em_duvida`).
- ✅ Aplicada (spec 006 §5.6, spec 008) — Plano de ação: mostrar uma **ordem sugerida de início** entre todas as ações abertas (por
  vigência e esforço), e não só a prioridade de cada diagnóstico, como pedido para o RF07.
- Não aplicada — Chatbot prioritário: a spec 007 continua na última semana (23/11 a 30/11).

## 1. Resumo

1. **Os IDs de requisito das specs estão, em grande parte, errados.** As specs foram escritas sem o
   documento e usaram IDs "provisórios". De 32 IDs citados, **15 apontam para o requisito errado**
   e 9 estão só parcialmente corretos (seção 2).
2. **O escopo do MVP das specs é bem menor que o do documento.** O documento diz que *"os de
   prioridade Alta compõem o MVP"*, o que inclui simulação em R$ (RF15–RF17, RF21), validação de
   nota fiscal (RF23–RF25) e operações-tipo (RF09). As specs e a constituição excluem tudo isso
   ("sem R$", "sem calculadora"). **Esta é a decisão mais importante a tomar** (seção 4).
   O roadmap do documento (figura da seção 12) organiza esse escopo em 4 fases, e **a ordem das
   specs inverte a do roadmap**: as specs antecipam o parecer de IA, a revisão e o plano de ação
   (Fase 3 do documento, mar–abr/2027) e deixam de fora a validação de XML (Fase 1, nov/2026).
3. **Há conflitos de conteúdo**, não só de numeração: perfis de acesso (2 × 6), destinatários de
   alerta (só fiscal × fiscal + responsável da área), dashboard sem R$ × dashboard financeiro,
   Câmara/Senado fora × dentro das fontes, prazo do alerta (5 × 15 min) (seção 3).
4. **O documento responde 24 das dúvidas `[PRECISA ESCLARECER]`** total ou parcialmente (seção 5).
5. **Três itens do próprio documento ainda estão sem validação do fiscal**: RF08 ("não considero
   viável"), RF12 ("stand by") e RN02 ("não entendi"); RN25 está "aceito com ressalvas" sem dizer
   quais; todos os 26 RNF estão "Pendente" (seção 6).

## 2. Correção da rastreabilidade (ID citado na spec × ID oficial)

> Esta tabela registra o **estado original** das specs (CHECKPOINT 1). A rastreabilidade de todas
> as specs foi corrigida em 29/10/2026 (seção 7, passo 2).

Legenda: ✅ correto · ⚠️ parcialmente correto · ❌ aponta para outro requisito.

| Spec | ID citado | O que a spec diz que é | O que o documento diz | Situação | ID correto para o conteúdo da spec |
| --- | --- | --- | --- | --- | --- |
| 001 | RF01 | Coleta periódica + deduplicação | Coleta com frequência configurável | ⚠️ | RF01 (coleta) + **RF05** (deduplicação) |
| 001 | RF03 | Versão da calculadora, só detector | Versão da base **com alíquotas antes/depois por UF/município** | ⚠️ | RF03 — critério de aceite oficial não atendido |
| 001 | RF05 | Arquivamento com hash | Deduplicação | ❌ | **RF04** |
| 002 | RF02 | Diff de NT | Diff de NT, **schema ou tabela** | ⚠️ | RF02 — falta schema e tabela (cClassTrib/CST) |
| 002 | RF06 | Tipo, tributo, temas | Tipo e tributo | ✅ | RF06 (temas é acréscimo) |
| 002 | RF07 | Vigência e prazos | Vigência e prazos | ✅ | RF07 |
| 003 | RF10 | Perfil Fiscal + exclusão | Cliente público/privado por ente | ❌ | Perfil: **RF14** (versionamento); `clientes_publicos.csv`: **RF10** |
| 003 | RF11 | Mapa de Benefícios + CSV | Perfil de crédito dos fornecedores | ❌ | `fornecedores.csv`: **RF11**; Mapa: sem RF (escopo, seção 2) |
| 003 | RF13 | Pendências de cadastro | Inconsistências **com responsável**, inclui NCM sem cClassTrib | ⚠️ | RF13 |
| 004 | RN10 | Filtro em 2 camadas | Critérios alta/média/baixa (90 dias, R$) | ❌ | RN10 não implementado; filtro = **O2** |
| 004 | RN11 | Trilha Zona Franca = alta | Efeito positivo/negativo/misto/neutro | ❌ | Sem RN oficial (escopo, seção 2) |
| 004 | RN12 | Vigência ≤ 30 dias = alta | Efeito "a avaliar" | ❌ | **RN22** |
| 004 | RN22 | Descartados visíveis | Vigência ≤ 30 dias = alta | ❌ | Sem RN oficial (apoia O2) |
| 005 | RF29 | Parecer em até 1 h | Parecer em até 1 h | ✅ | RF29 |
| 005 | RF30 | Prioridade e prazos | Fundamento obrigatório | ❌ | Prazos: **RF32**; fundamento (já na spec, §5.4): **RF30** |
| 005 | RF26 | Briefing ao fornecedor | Campos/regras alterados + ajustes no emissor, com prazo de homologação e produção | ⚠️ | RF26 — falta prazo de homologação e produção |
| 005 | RN13 | Complementar não gera diagnóstico | Sem fundamento = descartado | ❌ | Complementar: Princípio 1; sem fundamento: **RN13** |
| 006 | RF31 | Revisão com justificativa | Idem | ✅ | RF31 |
| 006 | RF32 | Ações a partir do aprovado | Idem | ✅ | RF32 |
| 006 | RF36 | Lembrete D-3 | Plano de ação + lembretes D-3 | ✅ | RF36 |
| 006 | RN15 | Nada vira ação sem aprovação | Alerta à diretoria e ações só após aprovação | ⚠️ | RN15 — falta a parte "alerta à diretoria" |
| 006 | RN23 | Responsável único | Responsável único + escalonamento após **2 dias úteis** | ⚠️ | Decisão do MVP: aviso após mais de 5 dias úteis completos; ver §5 e D006-03. O prazo diverge do requisito oficial e deve permanecer identificado como desvio de escopo |
| 006 | RN24 | Conclusão com evidência | Idem | ✅ | RN24 |
| 007 | RF33 | Chatbot RAG | Pareceres validados alimentam os próximos pareceres | ❌ | **Chatbot não existe no documento** |
| 008 | — | IDs locais DSH-xx | Seção 9 + RNF04, RNF23, RNF24 | — | Usar seção 9, RNF04, RNF23, RNF24 |
| 009 | RF34 | Teams + e-mail | Teams + e-mail, alta em **15 min** | ✅ | RF34 |
| 009 | RF35 | Cadência imediato/diário/semanal | Resumo semanal segunda até 9h | ⚠️ | Semanal: RF35; cadência: **RN21** |
| 009 | RN21 | Só time fiscal recebe | Matriz: alta → fiscal **e responsável da área** | ❌ | RN21 contradiz a spec |
| 010 | RF38 | Trilha de auditoria | Exportação CSV | ❌ | **RF39** |
| 010 | RF39 | Exportação CSV | Trilha de auditoria | ❌ | **RF38** |
| 010 | RNF06 | SSO Entra ID | SSO + **MFA obrigatório** | ⚠️ | RNF06 |
| 010 | RNF07 | Imutabilidade | Perfis de acesso (6 perfis) | ❌ | **RN26** |
| 010 | RN26 | Dois perfis | Imutabilidade | ❌ | **RNF07** (que exige 6 perfis) |

Também é preciso corrigir a citação de IDs dentro dos critérios de aceite: CA003-02 e CA008-12
citam RN26 como "perfis"; CA001-04 cita RF01 para deduplicação (é RF05); CA001-06/07 citam RF05
para arquivamento (é RF04); CA010-04/05/11 e CA010-09/10/11 trocam RF38 e RF39.

## 3. Conflitos de conteúdo (spec × documento)

| # | Tema | Spec / constituição | Documento | Recomendação |
| --- | --- | --- | --- | --- |
| C1 | Escopo do MVP | Sem R$, sem calculadora, sem validação de XML (005 §7, 008, 002 §7) | Alta = MVP: RF09, RF15–RF17, RF21, RF23–RF25 são Alta | **Decisão necessária** (seção 4) |
| C2 | Perfis de acesso | 2 perfis: administradora e leitura (010) | 6 perfis: diretoria, fiscal, TI, comercial, jurídico, auditor (RNF07) + RN25 | Se o MVP fica com 2, registrar como desvio aprovado e garantir que o modelo de papéis aceite os 6 depois |
| C3 | Destinatários de alerta | Só o time fiscal; recusa outros endereços (009 §5.3, CA009-04) | Alta: fiscal **e responsável da área** (RN21); RF35 "apenas fiscal no momento" só para o resumo semanal | Revisar CA009-04; lembretes de ação (RF36) precisam chegar a responsáveis de outras áreas |
| C4 | Prazo do alerta alto | Sugere 5 min (D009-05) | 15 min (RF34) | Adotar 15 min |
| C5 | Dashboard | "Sem gráficos/valores em R$", sem painel para diretoria/TI (008) | Indicadores em R$, impacto por mudança, linhas de negócio, conformidade da nota, visão por perfil (seção 9) | Depende de C1; o feed precisa mostrar **efeito** (RN11), hoje ausente |
| C6 | Relevância | `alta/media/baixa/nao_se_aplica` por regras + LLM (004) | Critérios objetivos: tipo de alteração + prazo (≤ 90 dias, 90–365) + R$ (RN10) | Incluir na camada 1 os critérios **não financeiros** da RN10 (alteração de alíquota/base/crédito/layout; vigência ≤ 90 dias = alta; 90–365 = média) |
| C7 | Efeito do parecer | `positivo/negativo/neutro/misto` sem critério (005) | Critérios da RN11; "neutro" = < R$ 1 mil; "a avaliar" quando faltam dados (RN12) | Sem R$, adicionar `a_avaliar` e definir neutro sem valor |
| C8 | Calculadora (RF03) | Só detecta versão, não importa nada (001 §6.7) | Evento com alíquotas antes/depois por UF/município | Ler as alíquotas não é calcular; dá para atender RF03 sem ferir o Princípio 2 |
| C9 | Fontes | Câmara e Senado, TOTVS TDN fora; falta Portal DF-e SVRS (CST/cClassTrib), APIs de apuração da CBS, "Documentos fiscais" e "Piloto da CBS" da Receita | Todas listadas na seção 4 | Incluir SVRS (Alta pela O5/RF02) e Câmara/Senado como complementares; APIs de apuração dependem de credencial |
| C10 | Destino do alerta de falha | TI não recebe alertas no MVP (001 §2) | Parser quebrado alerta o **time técnico**; fonte > 24 h sem coleta alerta **TI** (RNF02) | Incluir TI nos alertas operacionais |
| C11 | Provedor de IA | Local por padrão; externo opcional e desligado (Princípio 4/6) | "IA via API corporativa" com retenção zero (seções 7 e 11) | Decidir; impacta o SLA de 1 h em CPU (D005-01) |
| C12 | Chatbot | Spec 007 inteira | Não existe no documento | Manter como acréscimo aprovado ou mover para fase posterior; liberar o ID RF33 para o uso oficial |
| C13 | Regime tributário | Lucro Real "texto aprovado pelo fiscal" (003) | "Lucro Real — a confirmar com o fiscal" e questão em aberto "lucro real ou presumido" | Confirmar com o fiscal antes de fechar a versão 0 do perfil |
| C14 | Acessibilidade | "Acessibilidade básica" (008) | WCAG 2.1 nível AA (RNF23) | Adotar WCAG 2.1 AA |
| C15 | Versionamento do perfil | Antes/depois na auditoria, sem justificativa (003) | Autor, data, valor anterior **e justificativa** (RF14) | Exigir justificativa na edição |
| C16 | Revisão jurídica | `requer_juridico` sem regra (005, D005-04/06) | RN14 (confiança < 0,6 ou contorno com contrato/licitação/societário) e RN16 (aditivo/revisão de preço público → jurídico obrigatório) | Aplicar RN14/RN16 por código, como a matriz de prioridade |

## 4. Requisitos do documento sem cobertura em nenhuma spec

**Prioridade Alta (MVP pelo documento):**

- RF09 operações-tipo; RF12 carga do ERP (fiscal marcou *stand by*); RF15 recálculo; RF16 antes ×
  depois; RF17 projeção 12 meses; RF21 preço para entes públicos; RF23 validação de NF-e; RF24
  validação de NFS-e; RF25 conferência IBS/CBS × recálculo.
- Parcialmente: RF03 (alíquotas), RF13 (NCM sem cClassTrib, responsável), RF14 (justificativa),
  RF26 (prazos de homologação/produção).

**Prioridade Média/Baixa:** RF18, RF19, RF20, RF22, RF27, RF28, RF33 (uso oficial), RF37.

**Regras de negócio sem cobertura:** RN01–RN09 (cálculo e classificação de operações), RN14,
RN16, RN17–RN20 (nota fiscal, incl. **RN19: nova NT gera ação para TI 15 dias antes da produção**,
que cabe no MVP atual), RN25.

**RNF sem cobertura explícita:** RNF01, RNF03–RNF05, RNF09, RNF10, RNF14–RNF16, RNF18, RNF20,
RNF21, RNF25, RNF26. Cobertos parcialmente: RNF02, RNF06 (sem MFA), RNF08 e RNF11 (constituição),
RNF12 (syslog, sem pentest), RNF13, RNF17 (métricas, sem Dynatrace), RNF19, RNF22, RNF23, RNF24.

**Roadmap do documento × specs (figura da seção 12):**

| Fase do documento | Período | Conteúdo | Critério de passagem | Onde está nas specs |
| --- | --- | --- | --- | --- |
| 1 — Monitoramento | nov/2026 | Coletores e base; alertas Teams/e-mail; **validação de XML** | Coleta estável por 2 semanas | 001, 002, 009 ✅; validação de XML ❌ (fora do escopo em 002 e 005) |
| 2 — Impacto | dez/2026 a fev/2027 | Integração com ERP; operações-tipo; motor e dashboard (CBS plena em jan/2027) | Cálculo confere com a apuração | Só o dashboard (008), sem R$ |
| 3 — IA de parecer | mar a abr/2027 | Parecer de IA; fluxo de revisão; plano de ação | 80% dos pareceres aceitos sem ajuste | **Antecipado** para nov/2026 (004, 005, 006, 007) |
| 4 — Evolução | mai/2027 em diante | Créditos e cenários; split payment; relatório mensal | — | Não coberto (split payment só como tema do perfil) |

A arquitetura do documento (figura da seção 11) confirma a dependência que explica essa ordem:
o parecer de IA recebe o resultado do **motor de impacto** (recálculo na calculadora com dados do
ERP), e só depois passa pela revisão fiscal. As specs, ao antecipar a IA, produzem um parecer
**qualitativo**, sem o insumo numérico previsto. As specs também incluem o Perfil Fiscal, o filtro
e o chatbot, que não aparecem no roadmap.

**Ponto de decisão:** há três caminhos coerentes.

- **A) Manter a ordem das specs** (monitoramento + parecer qualitativo + plano de ação já em
  nov/2026). Registrar na constituição que a Fase 3 foi antecipada em versão sem R$ e que a
  validação de XML, as operações-tipo e o motor de impacto ficam para depois, com o motivo.
  Pedir que o documento de requisitos e o roadmap sejam atualizados.
- **B) Seguir o roadmap do documento.** A Fase 1 passa a ser coleta + alertas + **validação de
  XML** (nova spec para RF23, RF24, RF26, RF28, RN18 e RN19). As specs 004–007 saem do primeiro
  ciclo e voltam na Fase 3, ajustadas para receber valores da calculadora. Exige definir de onde
  vêm os XMLs (emissor ou ERP), ponto ainda em aberto na seção 13.
- **C) Híbrido.** Fase 1 = specs 001, 002, 003, 009 e 010 + validação de XML. Filtro e parecer
  qualitativo (004–006) entram logo em seguida, antes do motor de impacto, e o chatbot (007) fica
  para depois.

O critério de passagem da Fase 1 ("coleta estável por 2 semanas") é atingível em qualquer dos
três. O que pesa: a validação de XML responde a um risco já em curso (multa por falta dos campos
IBS/CBS desde 01/08/2026, RN18), enquanto o parecer de IA antecipado entrega valor ao fiscal mais
cedo. A escolha é do produto e do fiscal.

## 5. Dúvidas `[PRECISA ESCLARECER]` respondidas pelo documento

| Dúvida | Resposta do documento |
| --- | --- |
| D001-01, D002-05, D003-07, D004-07, D005-07, D006-06, D008-01 | Descrições oficiais na seção 2 deste relatório e em `referencia/requisitos-v1.0.md` |
| D001-04 | Calculadora: API REST pública, também instalável localmente (URL exata ainda não informada) |
| D001-06 | Frequências: 6 h para portais; DOU diária após 6h; Calculadora e SVRS diárias; Câmara/Senado diária; "Entenda" mensal; TOTVS semanal manual |
| D001-08 | "Legislação", "Últimas notícias", "Documentos fiscais" e "Piloto da CBS" da Receita são **oficiais**; "Entenda a Reforma" é **referência** |
| D001-09 | Retenção mínima de 5 anos (RNF14, ainda a confirmar com o fiscal) |
| D002-04 | Parcial: o diff vale para NT, **schema e tabela** (RF02); não fala de CGIBS nem Suframa |
| D004-01 | Parcial: O2 exige 100% dos itens com relevância e justificativa; não há meta de precisão |
| D005-02 | Parcial: o documento prevê "API corporativa com retenção zero" (RNF11); falta confirmar o contrato |
| D005-04 | Confiança < 0,6 → revisão humana obrigatória (RN14) |
| D005-06 | Parcial: contorno com aditivo ou revisão de preço público vai obrigatoriamente ao jurídico (RN16); não diz quem é o jurídico |
| D006-01 | Oficialmente, ações têm responsável de fiscal, comercial, jurídico ou TI (seção 7); decisão do MVP restringe a alocação a Bianca ou Katiane, uma das administradoras do Fiscal |
| D006-03 | Oficialmente, RN23 prevê escalonamento após 2 dias úteis; decisão do MVP implementa aviso após mais de 5 dias úteis completos, sem contar fins de semana e feriados, na caixa de entrada da aplicação. E-mail fica para fase posterior; sem responsável ativo, o aviso vai para ambas com "Alguém precisa pegar essa atividade". O prazo de 5 dias permanece como desvio do requisito oficial |
| D009-03 | Parcial: alerta à diretoria só após aprovação (RN15); alerta ao fiscal pode sair antes do parecer |
| D009-05 | 15 minutos (RF34) |
| D010-02 | Parcial: o documento prevê 6 perfis, incluindo auditor só leitura (RNF07) |
| D010-03 | MFA obrigatório (RNF06); expiração de sessão não definida |
| D010-04 | Valores por cliente só para fiscal, diretoria e comercial da conta (RN25) |
| D010-06 | Parcial: retenção de 5 anos (RNF14); formato do syslog não definido |

Continuam abertas, entre outras: D001-02, D001-03, D001-05, D001-07, D001-10, D001-11, D002-01,
D002-02, D002-03, D002-06, D003-01 a D003-06, D003-08, D004-02 a D004-06, D005-01, D005-03,
D005-05, D006-02, D006-04, D006-05, D007-01 a D007-04, D008-02 a D008-04, D009-01, D009-02,
D009-04, D009-06, D010-01, D010-05, D010-07.

## 6. Pontos a levar ao fiscal sobre o próprio documento

- **RF08 — "não considero viável"**: as specs tratam como fase 2 e a constituição (Princípio 8)
  pede que o desenho não o bloqueie. Se o fiscal confirmar a inviabilidade, retirar o RF08 do
  documento e da constituição.
- **RF12 — "stand by"**: sem carga do ERP, RF09, RF15–RF20 e RN06–RN09 também ficam travados.
- **RN02 — "não entendi"**. Explicação sugerida: *a Calculadora da Receita é atualizada em
  versões (ex.: base V0039, depois V0040), e uma alíquota pode mudar de uma versão para outra. Se
  parte das notas foi calculada na V0039 e parte na V0040, somar os dois resultados mistura regras
  diferentes. A regra diz que todo cálculo guarda a versão usada e que, para somar, o sistema
  primeiro recalcula tudo na mesma versão.* Só se aplica se o MVP tiver cálculo (C1).
- **RN25 — "aceito com ressalvas"**: registrar quais são as ressalvas.
- **Pequena inconsistência**: RN14 diz impacto "de R$ 100 mil **ou mais**"; a seção 7 diz "**acima
  de** R$ 100 mil". Alinhar (sugestão: "R$ 100 mil ou mais", como RN10).
- **RNF01–RNF26** estão todos "Pendente"; o documento diz que para o fiscal importam RNF10, RNF11 e
  RNF13–RNF16, e o restante é validado com TI.

## 7. Próximos passos

1. ~~Decidir C1 e a ordem das fases~~ — **decidido: caminho A** (seção 0).
2. ~~Corrigir a rastreabilidade e os IDs dos critérios de aceite das specs 001–010~~ — **feito em
   29/10/2026**. Escopo sem ID no documento recebeu IDs locais: `MAP-01` (003), `FLT-01`/`FLT-02`
   (004), `DIA-01`/`DIA-02` (005), `CHT-01` (007), `ALR-01` (009), além dos `DSH-xx` já existentes (008).
3. ~~Fechar nas specs as dúvidas respondidas~~ — **feito**: as respostas que não contradizem o
   acordado foram marcadas "Resolvida"; as que contradizem receberam uma nota com o que diz o
   documento e continuam abertas (D006-01, D006-03, D005-02).
4. ~~Registrar na constituição as decisões~~ — **feito**: `constitution.md` v1.1 (29/10/2026),
   ainda **aguardando aprovação** da responsável pelo produto, como a própria constituição exige.
5. ~~Aplicar as sugestões priorizadas~~ — **feito em 29/10/2026** (seção 0). Restam C8, C9
   (Câmara/Senado), C10 e C13. C7, C16, C10 e C9 (Câmara/Senado) aplicadas em seguida; C8 decidida (não aplicar) e C13
   resolvida (Lucro Real). Todas as sugestões da seção 3 foram tratadas.
6. Pendente: levar ao fiscal as novas dúvidas D001-12, D001-13 (só os andamentos relevantes) e D004-09, e à equipe ClearAI a D009-07. (D004-08 resolvida em
   29/10/2026: descartados não sobem automaticamente pelo prazo; a tela mostra uma sinalização e o
   fiscal decide.)
7. **Planos e tarefas (29/10/2026):** `plan.md` e `tasks.md` gerados para as specs 001 a 010, em
   rascunho. Os planos 001, 002 e 010 fixam a base técnica; as mudanças na base pedidas pelos planos
   seguintes estão no adendo ao fim do plano 002. Os nomes de eventos e visões entre features foram
   alinhados aos planos que os publicam. Cada spec ganhou as dúvidas novas levantadas pelo seu plano.
   Nada é implementado antes da aprovação de cada spec e plano (constituição, regras 1 e 2).
