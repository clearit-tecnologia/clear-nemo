# Constituição — Painel Tributário ClearIT

Versão: 1.2 · Data: 25/11/2026 · Status: **proposta (aguardando aprovação)**

Esta constituição define os princípios inegociáveis do Painel Tributário. Toda spec, plano,
tarefa e linha de código deve respeitá-los. Quando uma spec ou plano entrar em conflito com
um princípio, **o princípio prevalece** e a spec é corrigida.

Alterar esta constituição exige aprovação explícita da responsável pelo produto e registro
no histórico ao final do documento.

## Referências e precedência

- **Escopo e prioridade** vêm do prompt do MVP e da reunião com o Fiscal de 27/10/2026
  (`referencia/ata-2026-10-27.md`), ambos acordados com o cliente. **Prevalecem** sobre o roadmap
  e sobre a regra "prioridade Alta = MVP" do documento de requisitos.
- O **documento de requisitos v1.0** (`referencia/requisitos-v1.0.md`) é a referência de
  **rastreabilidade**: specs e critérios de aceite usam seus IDs (RF, RN, RNF). Escopo acordado
  sem ID no documento usa IDs locais (ex.: `FLT-01`, `DSH-01`).
- As decisões que conciliam os dois estão em `specs/validacao-requisitos.md` (seções 0 e 0.1).

## Premissas confirmadas

- A ClearIT apura pelo **Lucro Real** e não é optante do Simples. Regras do Simples interessam só
  para as **entradas** (notas de fornecedores de pequeno porte), nunca para a emissão.
- O sistema fiscal (backoffice/emissor) é **externo** e continuará externo, com troca prevista para
  meados de 2027. Ajustes nele são acompanhados com o fornecedor, a partir do painel.
- A Calculadora de Tributos fica com o time da ClearIT, **fora do sistema**. O painel só detecta a
  mudança de versão da base.

---

## Princípio 1 — Fonte oficial é a verdade

- Só **fontes oficiais** (Receita Federal, CGIBS, Portal NF-e, NFS-e Nacional, Portal DF-e SVRS,
  DOU via INLABS, Suframa, Sefaz-AM, Planalto) podem fundamentar um diagnóstico, uma resposta do
  chatbot ou uma mudança de status no Mapa de Benefícios.
- **Fontes complementares** (portais de notícia, RSS e as APIs de dados abertos da Câmara e do
  Senado) guardam apenas manchete ou ementa e link e servem só como **sinal**: disparam a busca do
  ato oficial correspondente. Proposição legislativa ainda **não é norma**.
- Todo item carrega o papel da sua fonte (`oficial` ou `complementar`) e esse papel nunca é
  inferido pela IA.

## Princípio 2 — A IA interpreta, não calcula

- A IA nunca calcula tributo, alíquota, base de cálculo ou valor em R$.
- Todo diagnóstico tem `fundamento` com pelo menos um par `{fonte, trecho}` de fonte oficial.
  Diagnóstico sem fundamento é **descartado automaticamente**.
- Toda saída da IA é JSON validado por schema versionado. Saída inválida é rejeitada, nunca
  "consertada" silenciosamente.
- Prompts e schemas ficam versionados no repositório, e cada diagnóstico registra a versão do
  prompt, do schema, do modelo e do Perfil Fiscal usados.
- **Regras de negócio são aplicadas por código, de forma explicável; a IA pode sugerir, não
  decidir.** Isso vale, entre outras, para: elevação de relevância por prazo (RN10, RN22),
  encaminhamento obrigatório ao jurídico (RN16), ação de adequação a nova NT (RN19), matriz de
  prioridade e ordem sugerida de início das ações (DIA-02). Quando a regra e a IA divergem, vale a
  regra, e a divergência é registrada.
- Quando não há base para dizer o efeito de uma mudança, a IA usa `a_avaliar` e **diz o que
  falta** (RN12). Nunca preenche a lacuna com suposição.

## Princípio 3 — Humano no circuito

- Nada vira ação, alerta de plano, mudança de benefício ou conhecimento do chatbot (como
  diagnóstico) sem **aprovação do fiscal**.
- Toda decisão humana (aprovar, ajustar, descartar, editar o Perfil Fiscal) exige justificativa e
  fica na auditoria.
- A IA sugere; a administradora decide.
- O que o filtro descartou **nunca volta sozinho**. Se uma regra de prazo indicar que um item
  descartado seria relevante, a tela sinaliza e a administradora decide; nenhum alerta é enviado.
- Contorno que envolve aditivo contratual, revisão de preço em contrato público, estrutura
  societária ou litígio vai **obrigatoriamente ao jurídico**, por uma ação que só é concluída com a
  manifestação anexada (RN16).

## Princípio 4 — Privacidade

- A IA **nunca** recebe listas de clientes ou fornecedores (CNPJ, razão social, município
  individual). Recebe apenas **resumos agregados** — por exemplo, "há clientes municipais",
  "40% das compras vêm do Simples".
- O **acesso aos dados é restrito ao time fiscal** (ata de 27/10/2026; ressalva da RN25). Nenhuma
  outra área tem perfil no painel no MVP.
- Se for usado provedor externo de IA: dados anonimizados e contrato/configuração de
  **retenção zero**. O provedor externo é opcional e desligado por padrão.
- Segredos (INLABS, webhook do Teams, chave de API, Entra ID) existem **só** em variáveis de
  ambiente ou cofre. Nunca em código, logs, fixtures ou commits.

## Princípio 5 — Falhar alto

- Coletor, parser, extração ou validação que quebra gera **alerta visível** ao time fiscal e
  registro estruturado. Nunca silêncio, nunca `except: pass`. Falhas de coleta também alertam a
  equipe ClearAI (Princípio 10).
- Fonte sem coleta bem-sucedida há mais de 24 h é falha (RNF02). Isso é verificado por uma rotina
  **independente dos coletores**, para detectar também o agendador parado.
- Conteúdo vazio ou muito curto é tratado como falha, não como "sem novidade".
- Toda tela mostra quando houve a última atualização bem-sucedida e se há fonte com falha.

## Princípio 6 — CPU primeiro

- Tudo roda bem em CPU, numa única VM sem GPU.
- Trabalho pesado de IA (classificação, diagnóstico) roda em **fila assíncrona**, um por vez,
  com timeout e nova tentativa. Interfaces interativas usam streaming e avisam a espera.
- GPU é bônus futuro, nunca premissa de desenho.

## Princípio 7 — Rastreabilidade

- Toda informação exibida aponta para a **fonte**, a **versão** e a **data de captura**.
- Registros normativos e diagnósticos são **imutáveis**: corrigir cria nova versão.
- Toda alteração feita por pessoa fica na trilha de auditoria (usuário, data, antes, depois).

## Princípio 8 — Simplicidade

- Preferir menos peças. Agendador em processo em vez de orquestrador. Um banco (PostgreSQL)
  para dados relacionais, fila e vetores, salvo justificativa no plano.
- Toda dependência nova precisa de justificativa no `plan.md`.
- Fora do MVP não se implementa, mas o desenho **não bloqueia** as fases seguintes:
  integração com o ERP (em stand-by até o novo sistema, em meados de 2027), upload e validação de
  XML (fase posterior), cadastro manual de norma (restrito a Bianca e Katiane, fase a definir) e
  uso da Calculadora de Tributos (em revisão, sem prioridade).

## Princípio 9 — Português do Brasil

- Todo texto visto pelo usuário (telas, alertas, e-mails, mensagens de erro, exportações) e
  todos os artefatos do projeto (specs, planos, tarefas, commits) em pt-BR.
- Datas no formato `dd/mm/aaaa` e horário de São Paulo (America/Sao_Paulo) na interface;
  armazenamento em UTC.

## Princípio 10 — Cada informação vai só a quem age sobre ela

- **Time fiscal** (Bianca e Katiane, administradoras): único público dos alertas de conteúdo
  (normas, diagnósticos, resumos, lembretes de ação) e único com acesso aos dados.
- **Equipe ClearAI**: responde por **desenvolvimento, segurança e infraestrutura** do painel.
  Recebe só alertas operacionais (falhas de coleta, eventos de segurança e integridade), sem texto
  de norma nem dado de cliente ou fornecedor.
- **TI interna e SOC** não têm papel no painel. **Diretoria** não recebe alertas no MVP.
- **Fornecedor do sistema fiscal** não acessa o painel; recebe do fiscal, fora do sistema, o
  briefing das mudanças.
- Listas de destinatários são fechadas: endereço fora da lista permitida é recusado.

---

## Regras de processo (Spec-Driven Development)

1. Ordem obrigatória: constituição → spec → plano → tarefas → código.
2. Nenhum código de produção antes da aprovação da spec e do plano da feature.
3. Dúvidas não respondidas ficam marcadas `[PRECISA ESCLARECER]`; ninguém inventa a resposta.
4. Critérios de aceite no formato **Dado / Quando / Então**, rastreados a IDs de requisito.
5. Teste antes ou junto com o código; um commit por tarefa.
6. Se a implementação contradisser a spec: parar, atualizar a spec, avisar. Código e spec
   nunca divergem.

## Histórico

| Versão | Data | Alteração | Aprovado por |
| --- | --- | --- | --- |
| 1.0 | 29/10/2026 | Criação a partir da seção 6 do prompt do MVP | pendente |
| 1.1 | 29/10/2026 | Referências e precedência (prompt e ata prevalecem; documento v1.0 para rastreabilidade); premissas confirmadas (Lucro Real, sistema fiscal externo, calculadora fora do sistema); SVRS, Câmara e Senado nas fontes (P1); regras por código e efeito `a_avaliar` (P2); descartados não voltam sozinhos e jurídico obrigatório (P3); acesso restrito ao Fiscal (P4); fonte parada há 24 h e alerta à equipe ClearAI (P5); fases futuras atualizadas pela ata (P8); novo Princípio 10, sobre papéis e destinatários | pendente |
| 1.2 | 25/11/2026 | P9: fuso da interface e das janelas de agendamento passa de America/Manaus para **America/Sao_Paulo** (decisão do usuário em 25/11/2026); specs, planos e tarefas 001–010 ajustados | usuário (25/11/2026) |
