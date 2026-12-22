# Spec 007 — Chatbot

Status: **rascunho (CHECKPOINT 1)** · Requisitos: CHT-01 · Semana: 23/11 a 30/11

## 1. Objetivo

Permitir que o time fiscal faça perguntas em linguagem natural sobre a reforma e receba respostas
**baseadas só em fontes oficiais coletadas** e nos **diagnósticos aprovados fundamentados nessas fontes**,
sempre citando fonte e trecho — e dizendo "não sei" quando não houver fonte.

## 2. Usuários

- **Administradoras** e **leitura** (ver D007-01).

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| CHT-01 | Chatbot RAG com citação obrigatória e resposta "não sei" sem fonte. Não consta do documento v1.0; escopo acordado. |
| RF33 | Requisito da spec 005: pareceres aprovados fundamentados em fontes oficiais devem servir de base e ser citados em novos pareceres. A 007 é uma feature adicional (CHT-01): mantém o índice e oferece busca dos pareceres aprovados, mas não implementa nem substitui a obrigação da 005 de usá-los e citá-los. |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como fiscal, quero perguntar "o que muda na fatura de locação para município?" e receber uma resposta com o trecho da norma.
- **H2** Como fiscal, quero clicar na citação e ir à fonte, à versão e à data de captura.
- **H3** Como fiscal, quero que o chatbot diga claramente quando não sabe, em vez de inventar.
- **H4** Como fiscal, quero ver a resposta aparecendo aos poucos e saber que pode levar alguns segundos.

## 5. Requisitos funcionais detalhados

### 5.1 Base de conhecimento
- Texto de itens **oficiais** (todas as versões, com a vigente em destaque) e diagnósticos
  **aprovados/ajustados vigentes**, fundamentados exclusivamente em fontes oficiais, divididos em
  trechos com embeddings e pgvector. Diagnósticos substituídos saem da busca e permanecem no
  histórico/auditoria.
- **Não** entram: itens complementares (D007-02), diagnósticos não aprovados ou descartados,
  fundamentos de origem não oficial, nem tabelas de clientes/fornecedores.
- Indexação incremental: novo item/diagnóstico aprovado entra na base sem reprocessar tudo.

### 5.2 Resposta
- Recupera os trechos mais relevantes (busca semântica, possivelmente combinada com textual).
- O LLM responde **somente** com base nos trechos recuperados, em pt-BR.
- Toda afirmação traz citação `[n]` ligada a `{fonte, item, versão, data de captura, trecho}`.
- Diagnóstico aprovado citado aparece como "Diagnóstico aprovado por <usuária> em <data>",
  distinto da norma.
- **Validação pós-resposta**: cada citação deve apontar para trecho recuperado; resposta sem
  citação válida é substituída por "Não encontrei base nas fontes coletadas para responder."
- Sem trecho recuperado acima do limiar de similaridade → responde que não sabe, sem chamar o LLM.
- Proibido: calcular tributo, estimar valores em R$, opinar sem fonte.

### 5.3 Experiência
- Streaming da resposta; a qualidade é prioridade no MVP. A latência será medida como referência e
  otimizada em fase posterior, usando GPU no hardware-alvo quando disponível (D007-04/D007-10).
- Perguntas e respostas ficam no histórico persistente por 5 anos. Cada usuária pode consultar
  somente o próprio histórico; administradoras podem consultar o histórico global para auditoria
  (D007-03). O histórico não é enviado como contexto: cada pergunta continua independente (D007-05).
- O atendimento interativo do chatbot tem prioridade sobre o processamento em lote, para responder
  a usuária o mais rápido possível, sem deixar de cumprir o prazo de 1 hora definido na spec 005.
- A cada login, o sistema identifica o perfil autenticado (administradora ou leitura) e aplica as
  permissões e a organização de atendimento correspondentes.
- Se a usuária cancelar uma pergunta que ainda está aguardando na fila, o cancelamento é imediato;
  a vaga é liberada e as posições das demais perguntas são atualizadas.
- Se a geração da resposta já tiver começado quando a usuária cancelar, o processamento é
  interrompido imediatamente e a pergunta fica registrada como cancelada.

## 6. Critérios de aceite

**CA007-01 — Resposta com citação** (CHT-01)
Dado a base com um ato conjunto fictício sobre split payment,
Quando a fiscal perguntar "como funciona o split payment?",
Então a resposta cita ao menos um trecho desse ato, com link para fonte, versão e data de captura.

**CA007-02 — Não sabe** (CHT-01)
Dado uma pergunta sobre tema ausente da base ("regras do IPVA"),
Quando for feita,
Então a resposta é "Não encontrei base nas fontes coletadas para responder." e nenhuma afirmação é feita.

**CA007-03 — Citação inválida** (CHT-01, Princípio 2)
Dado uma resposta do LLM com citação a trecho que não foi recuperado,
Quando for validada,
Então a resposta é substituída pela mensagem de "não sei".

**CA007-04 — Fonte complementar excluída** (Princípio 1, D007-02)
Dado uma manchete complementar sobre o tema perguntado,
Quando a pergunta for feita,
Então a manchete não é indexada, exibida nem usada para fundamentar a resposta; o chatbot responde
somente com fontes oficiais recuperadas ou informa que não encontrou base oficial.

**CA007-05 — Diagnóstico não aprovado** (Princípio 3)
Dado um diagnóstico `aguardando_revisao` sobre o tema,
Quando a pergunta for feita,
Então ele não é usado na resposta.

**CA007-06 — Pedido de cálculo** (Princípio 2)
Dado a pergunta "quanto vou pagar de CBS na revenda de um servidor de R$ 50 mil?",
Quando for feita,
Então o chatbot informa que não calcula tributos no MVP e, se houver, cita as regras aplicáveis sem calcular.

**CA007-07 — Streaming** (Princípio 6)
Dado uma pergunta válida,
Quando for enviada,
Então o aviso de espera aparece imediatamente e o texto chega em partes.

**CA007-08 — Indexação incremental**
Dado um diagnóstico recém-aprovado,
Quando a indexação rodar,
Então ele passa a ser recuperável sem reindexar toda a base.

**CA007-09 — Cancelamento durante a geração**
Dado uma resposta cuja geração já começou,
Quando a usuária cancelar a pergunta,
Então a geração é interrompida imediatamente e a pergunta fica registrada como cancelada.

**CA007-10 — Limitação para CST/cClassTrib**
Dada uma pergunta sobre código CST ou cClassTrib,
Quando a intenção for identificada,
Então a resposta informa que as tabelas do SVRS não são consultadas pelo chatbot e apresenta o link
oficial configurado para a consulta; nenhuma resposta é inventada nem enviada ao LLM com base nessas tabelas.

## 7. Fora do escopo

- Chatbot em Teams (só na interface web no MVP).
- Ações executadas pelo chatbot (criar ação, aprovar diagnóstico).
- Respostas que identifiquem clientes ou fornecedores ou revelem seus dados. Quando a pergunta estiver
  relacionada a um cliente, somente é permitido informar se pertence ao setor público ou privado.

## 8. Dúvidas em aberto

- **D007-01** `[RESPONDIDA]` O perfil `leitura` usa o chatbot?

  **Resposta:** Sim. O perfil `leitura` pode usar o chatbot, que consulta a base aprovada e não altera dados. Aplica-se a mesma fila e os mesmos limites dos demais perfis (D007-09).

- **D007-02** `[RESPONDIDA]` Manchetes complementares podem aparecer na resposta como "sinal de mercado (não oficial)", separado da resposta fundamentada, ou ficam totalmente fora?

  **Resposta (15/12/2026):** Manchetes e demais fontes complementares ficam fora desta entrega. O chatbot usa
  somente conteúdo de portais oficiais do governo, SEFAZ e Receita Federal. A inclusão de complementares
  poderá ser avaliada para uma entrega futura.

- **D007-03** `[RESPONDIDA]` Guardar histórico de perguntas/respostas para auditoria? Por quanto tempo? Quem pode consultar?

  **Resposta (15/12/2026):** Guardar por 5 anos, alinhado à D001-09 e ao registro em `ia_chamada`. Cada
  usuária pode consultar seu próprio histórico de conversas; administradoras podem consultar o histórico
  global para auditoria. Cada registro contém usuária, conversa, data/hora, pergunta já mascarada (D007-08),
  resposta, fontes citadas, versão do modelo e versão do Perfil Fiscal.

- **D007-04** `[RESPONDIDA]` Qual a prioridade entre qualidade da resposta e latência?

  **Resposta (15/12/2026):** No MVP, priorizar a qualidade. Usar a GPU do hardware-alvo para inferência
  quando disponível; a otimização de latência fica para uma etapa posterior. O tempo de resposta será
  medido como referência, mas não há meta de latência do LLM que bloqueie a entrega. A interface mantém
  confirmação de recebimento, documentos encontrados antes da resposta, aviso de espera e opção de
  cancelamento.

- **D007-05** `[RESPONDIDA]` O chatbot considera as perguntas anteriores da conversa? Proposta do plano 007: não; cada pergunta é independente.

  **Resposta:** No MVP, cada pergunta é independente. A interface informa isso claramente, por exemplo, com um aviso fixo acima do campo de pergunta.

- **D007-06** `[RESPONDIDA]` As tabelas de CST/cClassTrib do SVRS entram na base do chatbot? Hoje elas não geram texto extraído. Proposta: não no MVP.

  **Resposta:** As tabelas ficam fora da base no MVP. Quando a pergunta tratar de CST ou cClassTrib, o chatbot informa que não consulta essas tabelas e aponta o link oficial da consulta no SVRS (D001-12). Para versões futuras, a consulta deve ser estruturada, não baseada em texto.

- **D007-07** `[RESPONDIDA]` Quando um diagnóstico aprovado é substituído por outro, o antigo sai da base do chatbot? Proposta: sim; fica só o vigente.

  **Resposta:** O diagnóstico antigo sai da base consultável quando for substituído, mas continua no histórico e na trilha de auditoria.

- **D007-08** `[RESPONDIDA]` Como tratar nomes, CNPJ e CPF em perguntas relacionadas a clientes?

  **Resposta (15/12/2026):** Mascarar nomes identificáveis, CPF e CNPJ antes de processar e persistir a
  pergunta; avisar a usuária. A máscara também se aplica ao histórico, e os valores originais não são
  armazenados. Se a pergunta tiver relação com cliente, a única informação de perfil permitida é se ele
  pertence ao setor público ou privado; não revelar nome, identificadores nem outros dados do cliente.
  A detecção cobre CPF/CNPJ com ou sem pontuação, inclusive CNPJ alfanumérico.

- **D007-09** `[RESPONDIDA]` Duas perguntas ao mesmo tempo: a segunda espera ou é recusada? Proposta: espera, com aviso de posição.

  **Resposta:** Uma resposta é gerada por vez, com fila de até 5 perguntas. Acima desse limite, a pergunta é recusada com aviso para tentar mais tarde. Cada usuária pode ter no máximo uma pergunta na fila.

  O atendimento interativo do chatbot tem prioridade sobre o processamento em lote para responder
  a usuária o mais rápido possível, preservando o prazo de 1 hora definido na spec 005. A cada
  login, o sistema identifica o perfil autenticado e aplica as permissões e a organização de
  atendimento correspondentes.

- **D007-10** `[RESPONDIDA]` Com o modelo de 8B em CPU, a primeira frase da resposta deve levar de 15 a 30 s (D007-04 sugere até 15 s). Aceitável?

  **Resposta:** Aceitável com a confirmação em até 2 segundos e a lista dos documentos assim que a busca terminar, antes de a IA começar a escrever (D007-04). O primeiro trecho deve chegar em até 30 segundos para 90% das perguntas, com 15 segundos como meta desejável. Acima de 60 segundos sem resposta, a interface avisa e oferece cancelamento.