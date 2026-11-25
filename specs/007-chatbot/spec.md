# Spec 007 — Chatbot

Status: **rascunho (CHECKPOINT 1)** · Requisitos: CHT-01 · Semana: 23/11 a 30/11

## 1. Objetivo

Permitir que o time fiscal faça perguntas em linguagem natural sobre a reforma e receba respostas
**baseadas só na base coletada** (fontes oficiais) e nos **diagnósticos aprovados**, sempre citando
fonte e trecho — e dizendo "não sei" quando não houver fonte.

## 2. Usuários

- **Administradoras** e **leitura** (ver D007-01).

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| CHT-01 | Chatbot RAG com citação obrigatória e resposta "não sei" sem fonte. Não consta do documento v1.0; escopo acordado. |
| RF33 | (Relacionado) O documento pede que pareceres validados sirvam de base aos próximos e que o parecer novo cite os anteriores. A base deste chatbot indexa os diagnósticos aprovados, mas a citação em novos diagnósticos é da spec 005 e não está prevista. |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como fiscal, quero perguntar "o que muda na fatura de locação para município?" e receber uma resposta com o trecho da norma.
- **H2** Como fiscal, quero clicar na citação e ir à fonte, à versão e à data de captura.
- **H3** Como fiscal, quero que o chatbot diga claramente quando não sabe, em vez de inventar.
- **H4** Como fiscal, quero ver a resposta aparecendo aos poucos e saber que pode levar alguns segundos.

## 5. Requisitos funcionais detalhados

### 5.1 Base de conhecimento
- Texto de itens **oficiais** (todas as versões, com a vigente em destaque) e diagnósticos
  **aprovados/ajustados**, divididos em trechos com embeddings (modelo multilíngue pequeno, CPU,
  pgvector).
- **Não** entram: itens complementares (ver D007-02), diagnósticos não aprovados ou descartados,
  tabelas de clientes/fornecedores.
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
- Streaming da resposta; aviso "a resposta pode levar alguns segundos" (CPU).
- Histórico da conversa na sessão; perguntas e respostas registradas para auditoria (ver D007-03).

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

**CA007-04 — Complementar não fundamenta** (Princípio 1)
Dado uma manchete complementar sobre o tema perguntado e nenhum ato oficial,
Quando a pergunta for feita,
Então o chatbot não usa a manchete como fundamento.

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

## 7. Fora do escopo

- Chatbot em Teams (só na interface web no MVP).
- Ações executadas pelo chatbot (criar ação, aprovar diagnóstico).
- Respostas sobre dados de clientes ou fornecedores.

## 8. Dúvidas em aberto

- **D007-01** `[PRECISA ESCLARECER]` O perfil `leitura` usa o chatbot?
- **D007-02** `[PRECISA ESCLARECER]` Manchetes complementares podem aparecer na resposta como "sinal de mercado (não oficial)", separado da resposta fundamentada, ou ficam totalmente fora?
- **D007-03** `[PRECISA ESCLARECER]` Guardar histórico de perguntas/respostas para auditoria? Por quanto tempo? — *O plano 002 já grava o prompt (com a pergunta) em `ia_chamada`, de forma imutável; qualquer resposta diferente de "guardar por pelo menos 5 anos" exige exceção na base.*
- **D007-04** `[PRECISA ESCLARECER]` Tempo máximo aceitável até o primeiro trecho da resposta em CPU (sugestão: até 15 s)?
- **D007-05** `[PRECISA ESCLARECER]` O chatbot considera as perguntas anteriores da conversa? Proposta do plano 007: não; cada pergunta é independente.
- **D007-06** `[PRECISA ESCLARECER]` As tabelas de CST/cClassTrib do SVRS entram na base do chatbot? Hoje elas não geram texto extraído. Proposta: não no MVP.
- **D007-07** `[PRECISA ESCLARECER]` Quando um diagnóstico aprovado é substituído por outro, o antigo sai da base do chatbot? Proposta: sim; fica só o vigente.
- **D007-08** `[PRECISA ESCLARECER]` Pergunta com CNPJ ou CPF: recusar ou mascarar? Proposta: mascarar antes de enviar à IA e avisar a usuária.
- **D007-09** `[PRECISA ESCLARECER]` Duas perguntas ao mesmo tempo: a segunda espera ou é recusada? Proposta: espera, com aviso de posição.
- **D007-10** `[PRECISA ESCLARECER]` Com o modelo de 8B em CPU, a primeira frase da resposta deve levar de 15 a 30 s (D007-04 sugere até 15 s). Aceitável?
