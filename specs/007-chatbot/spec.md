# Spec 007 — Chatbot

Status: **aprovada em 15/12/2026** · Requisitos: CHT-01 · Prazo: até 23/12/2026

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
- **Só informação em vigor é citada** (D007-21). Uma versão anterior da norma só é citada no que a
  versão nova não anulou: se a nova mudou, por exemplo, os valores de um tributo e a regra da
  antiga continua valendo, a regra pode ser citada. Trecho que só existe em versão não vigente
  (alterado ou removido pela nova) e norma revogada totalmente não são citados. Trecho igual nas
  duas versões é citado pela versão vigente.

### 5.2 Resposta
- Recupera os trechos mais relevantes (busca semântica, possivelmente combinada com textual).
- O LLM responde **somente** com base nos trechos recuperados, em pt-BR.
- Toda afirmação traz citação `[n]` ligada a `{fonte, item, versão, data de captura, trecho}`.
- Diagnóstico aprovado citado aparece como "Diagnóstico aprovado por <usuária> em <data>",
  distinto da norma.
- PRESUMIDO(fis-d007-texto-href), aguardando validação do fiscal: além do original arquivado (`versao_href`), a
  citação de norma com extração traz `texto_href` = `/itens/{item}/texto?extracao={id}` — o texto arquivado do
  trecho no visualizador da 008 (CA008-08; o original HTML baixa como anexo, então a usuária precisa de "Ler o
  texto"). O item é o do trecho (capítulo da LC 214 → item-capítulo). Diagnóstico: `null`. Campo aditivo no
  contrato (respostas ao vivo, fluxo e histórico; migração 0033).
- **Validação pós-resposta**: cada citação deve apontar para trecho recuperado; resposta sem
  citação válida é substituída por "Não encontrei base nas fontes coletadas para responder."
- Sem trecho recuperado acima do limiar de similaridade → responde que não sabe, sem chamar o LLM.
- Proibido: calcular tributo, estimar valores em R$, opinar sem fonte.

### 5.3 Experiência
- Streaming da resposta; a qualidade é prioridade no MVP. A latência será medida como referência e
  otimizada em fase posterior (D007-04/D007-10). O MVP roda só em CPU; a arquitetura já fica preparada
  para usar GPU depois, só por configuração, mas isso não é prioridade agora (D007-19).
  Nenhuma meta de tempo de geração bloqueia a entrega; o SLA de 1 hora da spec 005 continua obrigatório.
- Perguntas e respostas ficam no histórico persistente por 5 anos. Cada usuária pode consultar
  somente o próprio histórico; administradoras podem consultar o histórico global para auditoria
  (D007-03). O histórico não é enviado como contexto: cada pergunta continua independente (D007-05).
- O atendimento interativo do chatbot tem prioridade sobre o processamento em lote, para responder
  a usuária o mais rápido possível, sem deixar de cumprir o prazo de 1 hora definido na spec 005.
- A cada login, o sistema identifica o perfil autenticado (administradora ou leitura) e aplica as
  permissões correspondentes (por exemplo, o histórico global só para administradoras). A fila, a
  prioridade e os limites são os mesmos para os dois perfis (D007-01).
- Uma resposta é gerada por vez. A fila aceita até 5 perguntas aguardando, no máximo uma por
  usuária; acima disso, a pergunta é recusada com aviso para tentar mais tarde (D007-09). A
  interface mostra a posição na fila.
- Se a usuária cancelar uma pergunta que ainda está aguardando na fila, o cancelamento é imediato;
  a vaga é liberada e as posições das demais perguntas são atualizadas.
- Se a geração da resposta já tiver começado quando a usuária cancelar, o processamento é
  interrompido imediatamente e a pergunta fica registrada como cancelada.
- Cada registro do histórico guarda usuária, conversa, data/hora, pergunta mascarada, resposta,
  fontes citadas, resultado (respondida, sem base, recusada por fila cheia ou cancelada), versão
  do modelo, versão do prompt e versão dos limiares de busca. A versão do Perfil Fiscal não é
  gravada, porque o chatbot não o usa (D007-22).

### 5.4 Privacidade na pergunta (D007-08)
- Antes de processar ou gravar a pergunta, o sistema mascara CPF e CNPJ, com ou sem pontuação,
  inclusive CNPJ alfanumérico, e os nomes de clientes e fornecedores. Os nomes são reconhecidos
  por consulta local à lista das tabelas de referência, que não vai ao índice nem à IA, e trocados
  por "[cliente do setor público]" ou "[cliente do setor privado]" (para fornecedor,
  "[fornecedor]"). Nome não reconhecido não é mascarado (D007-18).
- A usuária é avisada de que a pergunta foi mascarada. A busca, o prompt, a resposta e o histórico
  só recebem a versão mascarada; o valor original não é armazenado.
- A resposta nunca identifica cliente ou fornecedor. Quando a pergunta tratar de um cliente, a
  única informação de perfil permitida é se ele é do setor público ou privado (D007-18).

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

**CA007-05 — Diagnóstico não aprovado, descartado ou substituído** (Princípio 3, D007-07)
Dado um diagnóstico `aguardando_revisao`, um `descartado` e um aprovado que foi substituído, todos sobre o tema,
Quando a pergunta for feita,
Então nenhum deles é usado na resposta; o substituído continua no histórico e na auditoria.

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

**CA007-11 — Fila cheia** (D007-09)
Dado 5 perguntas de usuárias diferentes aguardando na fila,
Quando outra usuária enviar uma pergunta,
Então a pergunta é recusada com aviso para tentar mais tarde, e o registro fica como recusada por fila cheia.

**CA007-12 — Uma pergunta por usuária na fila** (D007-09)
Dado uma usuária com uma pergunta aguardando na fila,
Quando ela enviar outra pergunta,
Então a nova pergunta é recusada com aviso, e a primeira continua na fila.

**CA007-13 — Cancelamento na fila** (D007-09)
Dado uma pergunta na posição 2 da fila e outra na posição 3,
Quando a usuária da posição 2 cancelar,
Então a pergunta sai da fila imediatamente, fica registrada como cancelada e a outra passa para a posição 2.

**CA007-14 — Máscara de CPF e CNPJ** (D007-08, Princípio 4)
Dado uma pergunta com um CPF sem pontuação, um CNPJ com pontuação e um CNPJ alfanumérico,
Quando for enviada,
Então os três são mascarados antes da busca, do prompt e da gravação, a usuária é avisada, e o valor original não aparece no histórico, no `ia_chamada` nem nos logs.

**CA007-15 — Nome de cliente mascarado com setor** (D007-18, Princípio 4)
Dado um cliente do setor público cadastrado nas tabelas de referência,
Quando a pergunta citar o nome dele,
Então o nome é trocado por "[cliente do setor público]" antes da busca, do prompt e da gravação, a usuária é avisada, e a resposta não revela nome nem outros dados do cliente.

**CA007-16 — Versão não vigente não é citada** (D007-21, Princípio 7)
Dado as versões 1.20 e 1.30 de uma NT, em que a 1.30 alterou uma regra e manteve outra igual,
Quando a pergunta tratar da regra alterada,
Então a resposta cita só o texto da 1.30 e nunca o trecho que existe apenas na 1.20; para a regra mantida, a citação aponta a 1.30.

**CA007-17 — MVP só em CPU** (D007-19, Princípio 6)
Dado a VM do MVP sem GPU,
Quando a suíte com o LLM real rodar,
Então todos os critérios de aceite passam só com CPU, e o uso de GPU depende apenas de configuração, sem mudança de código.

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
  resposta, fontes citadas, versão do modelo e versão do Perfil Fiscal (a versão do Perfil Fiscal foi retirada pela D007-22).

- **D007-04** `[RESPONDIDA]` Qual a prioridade entre qualidade da resposta e latência?

  **Resposta (15/12/2026):** No MVP, priorizar a qualidade. Usar a GPU do hardware-alvo para inferência
  quando disponível; a otimização de latência fica para uma etapa posterior. O tempo de resposta será
  medido como referência, mas não há meta de latência do LLM que bloqueie a entrega. A interface mantém
  confirmação de recebimento, documentos encontrados antes da resposta, aviso de espera e opção de
  cancelamento.

  **Atualização (15/12/2026):** A menção a GPU foi substituída pela D007-19: o MVP roda só em CPU.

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

- **D007-10** `[RESPONDIDA]` A latência do modelo é critério de aprovação do MVP?

  **Resposta (15/12/2026):** Não. A prioridade inicial é qualidade; usar GPU no hardware-alvo quando disponível. A medição e otimização de latência ficam para depois, sem meta de tempo de geração como bloqueio do MVP. O SLA de processamento em lote da spec 005 continua obrigatório.

  **Atualização (15/12/2026):** A menção a GPU foi substituída pela D007-19: o MVP roda só em CPU.

- **D007-11** `[RESPONDIDA]` Como separar o RF33 do chatbot (CHT-01)?

  **Resposta (15/12/2026):** O RF33 continua sendo requisito da 005: novos pareceres devem usar e citar
  pareceres aprovados. A 007 é uma feature adicional (CHT-01) e mantém os pareceres aprovados vigentes no
  índice consultável somente quando fundamentados em fontes oficiais. A busca oferecida pela 007 não
  transfere nem substitui a responsabilidade da 005 pelo uso e pela citação exigidos pelo RF33.

- **D007-12** `[RESPONDIDA]` Usuárias sem perfil administradora podem consultar o histórico?

  **Resposta (15/12/2026):** Sim, cada usuária autenticada pode consultar somente o próprio histórico.
  Administradoras também podem consultar o histórico global para auditoria.

- **D007-17** `[SUBSTITUÍDA]` *(Enviada à liderança como D007-11.)* O RF33 fica sem cobertura no MVP? O documento v1.0 pede que pareceres validados sirvam de base e sejam citados nos próximos. A spec 005 deixou o RF33 fora do escopo (ADR-56), e a 007 só oferece o índice. Hoje nenhuma spec cumpre o RF33. Proposta: registrar o RF33 como fase posterior, a ser feito na spec 005 (schema v2) depois que o índice da 007 existir.

  **Resposta (15/12/2026):** Seguir com a proposta: RF33 fica para fase posterior, na spec 005, depois que o índice da 007 existir.

  **Situação:** Substituída pela D007-11 (registrada por outra pessoa e confirmada pela usuária em 15/12/2026): o RF33 continua sendo requisito da spec 005; a 007 só oferece o índice.

- **D007-18** `[RESPONDIDA]` *(Enviada à liderança como D007-12.)* Como o chatbot reconhece um cliente para mascarar o nome e informar o setor? A D007-08 manda mascarar nomes e permite dizer se o cliente é público ou privado, mas as tabelas de clientes ficam fora da base (§5.1) e o nome é mascarado antes do processamento. Sem isso, o chatbot não tem como saber o setor. O plano hoje só mascara CPF e CNPJ. Proposta: a máscara consulta localmente a lista de clientes e fornecedores das tabelas de referência (sem enviá-la ao índice nem à IA) e troca o nome reconhecido por "[cliente do setor público]" ou "[cliente do setor privado]"; nomes não reconhecidos não são mascarados.

  **Resposta (15/12/2026):** Seguir com a proposta.

- **D007-19** `[RESPONDIDA]` *(Enviada à liderança como D007-13.)* A GPU entra no MVP? A §5.3 e a D007-04 falam em usar a GPU do hardware-alvo quando disponível, mas o Princípio 6 da constituição diz "uma única VM sem GPU; GPU é bônus futuro, nunca premissa". Proposta: o MVP é desenhado e aceito em CPU; a GPU vira só uma troca de imagem numa fase posterior, sem mudar o desenho.

  **Resposta (15/12/2026):** O MVP segue pensando em cenário só com CPU, para não contar com recurso que pode não existir. A GPU fica fora do MVP.

  **Resposta final (15/12/2026):** Fica só na CPU no MVP. A arquitetura já deve estar preparada para a GPU, mas isso não é prioridade agora. Esta resposta prevalece sobre a menção a GPU nas D007-04 e D007-10 e está de acordo com o Princípio 6 da constituição.

- **D007-20** `[SUBSTITUÍDA]` *(Enviada à liderança como D007-14.)* As metas de tempo bloqueiam a entrega? A D007-04 diz que não há meta de latência que bloqueie a entrega; a D007-10 define confirmação em até 2 s, primeiro trecho em até 30 s para 90% das perguntas e aviso após 60 s. Proposta: confirmação em até 2 s e aviso com cancelamento após 60 s são critérios de aceite (dependem da interface, não do modelo); os 30 s (meta de 15 s) são medidos na suíte com o LLM real como referência e não bloqueiam a entrega.

  **Resposta (15/12/2026):** Seguir com a proposta.

  **Situação:** Substituída pela D007-10 (registrada por outra pessoa e confirmada pela usuária em 15/12/2026): nenhuma meta de tempo de geração bloqueia a entrega.

- **D007-21** `[RESPONDIDA]` *(Enviada à liderança como D007-15.)* A resposta pode citar uma versão não vigente da norma? A §5.1 indexa todas as versões, com a vigente em destaque, mas não diz como a resposta trata versões revogadas ou substituídas. Proposta: a busca prefere a versão vigente; se a resposta citar uma versão não vigente, a citação mostra "versão não vigente" e a data de substituição.

  **Resposta (15/12/2026):** Só cita a versão antiga se a nova não a tiver anulado totalmente. Exemplo: a nova versão mudou valores de um tipo de tributo, mas a regra da antiga continua valendo. Se a informação for de versão não vigente, não cita.

- **D007-22** `[RESPONDIDA]` *(Enviada à liderança como D007-16.)* O registro do histórico precisa da versão do Perfil Fiscal? A D007-03 pede esse campo, mas o chatbot não usa o Perfil Fiscal como base (§5.1). Proposta: retirar o campo; gravar a versão do modelo, do prompt e dos limiares de busca.

  **Resposta (15/12/2026):** Seguir com a proposta.

- **D007-23** `[PRECISA ESCLARECER]` O que entra até 23/12/2026? O código ainda é o da demo de 01/12. Faltam: modelo de IA real (hoje a resposta é montada copiando frases dos trechos), embeddings reais, streaming com aviso de espera, fila com cancelamento (CA007-09, 11, 12, 13), diagnósticos aprovados na base (CA007-05, CA007-08), filtro de versão vigente (CA007-16), máscara de nomes de clientes e fornecedores (CA007-15), histórico próprio de cada usuária (D007-03) e versão na citação (CA007-01). Também é preciso tirar os "sinais de mercado" de fontes complementares, que a D007-02 deixou fora. Proposta: até 23/12, todos esses itens, exceto os diagnósticos aprovados na base, que dependem do código da 006 ainda em correção (D006-25) e entram logo depois.

- **D007-24** `[PRECISA ESCLARECER]` O modelo de IA e o de embeddings já estão na VM? O plano prevê os dois arquivos de modelo entregues offline na VM. Sem eles, o chatbot só funciona no modo de demonstração, e o CA007-17 (testes com o modelo real em CPU) não pode ser verificado. Proposta: a TI entrega os dois arquivos na VM até 18/12/2026, para dar tempo de testar antes de 23/12.

- **D007-25** `[PRECISA ESCLARECER]` Como o sistema sabe o que a versão nova da norma anulou? A D007-21 permite citar a versão antiga no que a nova não anulou, mas o código não tem como entender isso sozinho. Proposta: quando a versão nova é o documento completo, a busca usa só ela (o que continua valendo já está nela). A versão antiga só continua na busca quando a nova traz apenas as mudanças (por exemplo, uma errata), e isso é marcado por uma administradora no item.

- **D007-26** `[PRECISA ESCLARECER]` CPF ou CNPJ com dígito verificador errado deve ser mascarado? Hoje só é mascarado o número válido; um número digitado errado é gravado como está. Proposta: mascarar qualquer sequência no formato de CPF ou CNPJ, mesmo com dígito errado. O custo é mascarar, às vezes, outro número de 11 ou 14 dígitos que não seja CPF ou CNPJ.

- **D007-27** `[PRECISA ESCLARECER]` O link oficial da consulta de CST e cClassTrib é https://dfe-portal.svrs.rs.gov.br/? Ele está no código como presumido e ainda não foi confirmado pelo fiscal (D007-06, D001-12). Proposta: confirmar esse link, ou informar o correto.
