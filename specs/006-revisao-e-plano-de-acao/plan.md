# Plano 006 — Revisão e plano de ação

Status: **aprovado em 14/12/2026** · Spec: 006 · Constituição: v1.1 · Base: planos 001, 002 e 010 · Revisado: 14/12/2026

> Este plano não muda a base técnica nem o texto de nenhuma RN. Reutiliza do plano 001 o banco, as migrações, `nucleo.tornar_imutavel()`, o outbox e a auditoria. Do plano 002, a fila `nucleo.trabalho` (pedido de novo diagnóstico). Do plano 010, a web, `exige(Permissao)`, `receber_upload`, `acesso.usuaria_vigente`, o padrão "correção = nova versão" (§5.4) e `Exportavel`. O contrato de diagnóstico e esforço por ação deve permanecer alinhado à spec e ao plano 005; divergências entre planos devem ser resolvidas antes do código.

## 1. Resumo

- **Revisão como decisão imutável.** Cada diagnóstico recebe no máximo uma linha em `revisao.decisao` (`aprovado`, `ajustado` ou `descartado`, sempre com justificativa). O estado `aguardando_revisao` é derivado da ausência de decisão. Não existe coluna de status mutável.
- **Ajuste = nova versão do diagnóstico.** A versão é criada pelo serviço da 005, com os mesmos validadores (schema, fundamento ≥ 1 de fonte oficial, trecho literal, sem R$). A versão ajustada (origem `humano`) é a aprovada, e a versão da IA continua intacta.
- **Ações geradas por código** a partir do `o_que_fazer` da versão aprovada. A RN16 é obrigatória,
  não pode ser removida na geração e só é concluída com anexo; pode ser cancelada
  excepcionalmente com justificativa e trilha de auditoria (D006-14). A ação RN19 permanece
  durante a consolidação de duplicidades (D006-09).
  A geração é negada no serviço **e** no banco quando não há aprovação (RN15).
- **Responsabilidade rastreável.** Cada diagnóstico tem uma pessoa responsável pela análise,
  alocada por uma administradora; cada ação é alocada por uma administradora a Bianca ou Katiane,
  que se torna sua única responsável formal. A pessoa pode alocar a ação para si.
- **Status das ações em histórico imutável.** Toda mudança (status, prazo, responsável, esforço, descrição) é uma nova linha em `revisao.acao_versao`. Esse é o padrão §5.4 do plano 010, e a escolha está justificada no ADR-62.
- **Conclusão só com evidência anexada e verificada**, garantida também por gatilho no
  banco. O acordo das administradoras sobre a suficiência acontece fora do sistema (D006-21). As evidências ficam em `nucleo.arquivo` (hash, somente leitura, cobertas pela verificação
  de integridade da 010).
- **Ordem sugerida de início (DIA-02)** calculada **na leitura** por uma função pura e explicável:
  ações atrasadas primeiro; depois, vencimento em até 2 dias; nas demais, faixas de urgência de
  até 30, 31–90 e mais de 90 dias/sem data, com menor esforço primeiro dentro da faixa. A sugestão
  da IA é exibida separada e nunca substitui a ordem da regra (D006-13). A mesma função atende
  006, 008 e 009.
- **Lembrete D-3:** a 006 define quais ações estão "devidas" (função SQL) e a 009 envia e deduplica.
- **Escalonamento automático:** ações abertas com mais de 5 dias úteis completos de atraso geram um
  aviso na caixa de entrada da aplicação para as duas administradoras, indicando a responsável
  (D006-16). O aviso sai no 6º dia útil após o vencimento (D006-19). Fins de semana e feriados
  não contam, conforme o calendário útil compartilhado.
  Sem responsável disponível, o aviso traz "Alguém precisa pegar essa atividade".
  E-mail fica para fase posterior; a 009 registra entrega, falha e tentativas.
- **Evidências:** somente PDF e DOCX; a verificação antivírus é obrigatória e falha fechada.
  Links não são aceitos no MVP. O antivírus é local e offline, instalado na VM pela TI antes de 23/12/2026 (D006-24). A recomendação de prazo de guarda superior a 5 anos (próxima entrega, D006-25) usa IA com
  fontes verificáveis, mas a decisão permanece com as administradoras.
- **Sugestão de ordem por IA:** incluída no MVP como recomendação separada da ordenação determinística;
  indisponibilidade da IA não afeta a ordem por regra.
- **Novo diagnóstico a pedido** para efeito `a_avaliar`, enfileirado pelo serviço da 005 (próxima entrega, D006-25).
- **Substituição de diagnóstico:** o novo recebe prioridade e alerta o Fiscal; ações abertas do
  anterior são sinalizadas para reavaliação, sem alteração automática. A substituição é lida do campo
  `substitui_diagnostico_id` (uuid, opcional, aponta para o diagnóstico anterior do mesmo item), formato combinado com o Kaike em 15/12/2026 e usado também pela 007, 008 e 009.
- **Interface oficial: React** (`/app`) sobre a API `/api` (ADR-01 revisto no plano 010). A regra fica toda no Python; o React só exibe. As telas Jinja2 da 006 (`web/templates/revisao/*`) não recebem mais correções e saem do menu (D006-31, 16/12/2026).

## 2. Contexto técnico

**Reusa, sem mudança**

| Item | Uso na 006 |
| --- | --- |
| PostgreSQL 16, psycopg 3, SQL explícito, migrações numeradas | `NNNN_revisao.sql` (número global atribuído no commit; faixa reservada à 006: 0024 a 0029, combinado com o Vinicius em 16/12/2026; 0021 a 0023 e 0030 (`0030_alertas_v2.sql`, da 009) já estão em uso; se a 006 precisar passar da 0029, avisar o Vinicius antes) |
| `nucleo.tornar_imutavel()` + papéis | Todas as tabelas da 006 são imutáveis; não há exceção mutável |
| `nucleo.evento` (outbox) | Publica `revisao.*` e `acao.*` (categoria `conteudo`) |
| `nucleo.auditoria` + `registrar()` (010) | Toda decisão, versão de ação e evidência, na mesma transação, com `item_id` |
| `nucleo.arquivo` + `receber_upload` (010) | Evidências (hash SHA-256, gravadas uma vez, somente leitura) |
| `nucleo.trabalho` (002) | Pedido de novo diagnóstico, enfileirado pelo serviço da 005 |
| Base web (010): FastAPI, API `/api` e React (`/app`), `exige()`, CSRF, `historico_versoes`, `Exportavel`, tema e acessibilidade | API e telas React de revisão e de plano de ação (D006-31) |
| `acesso.usuaria_vigente` (010) | Confirma as identidades ativas de Bianca e Katiane para alocação das ações; as permissões de administradora são verificadas no servidor |
| `nucleo.tempo` | "Hoje" em America/Sao_Paulo para atraso, ordem e lembrete |
| Padrão de testes (001, 010) | Banco clonado de template, provedor OIDC falso, relógio injetável, axe |

**Acrescenta**

| Item | Escolha |
| --- | --- |
| Pacote | `painel/revisao/{decisao,ajuste,geracao,acoes,evidencias,ordem,lembretes,consultas,rotas,exportaveis}.py` |
| Interface | API `src/painel/web/api/{revisao,acoes}.py` e telas React `web/src/telas/{Revisao,RevisaoDetalhe,FormAjustarRevisao,GerarAcoes,Acoes,AcaoDetalhe,FormEvidencia}.tsx`. Os templates Jinja2 `web/templates/revisao/*` ficam congelados e fora do menu (D006-31) |
| Configuração | `config/revisao.yaml` (versionado): janela da ordem, dias do lembrete, prazo padrão do jurídico, tipos e tamanho de evidência |
| Schema | `revisao` (decisões, ações, versões de ação, evidências, pedidos de diagnóstico) |

**Mudanças na base:** nenhuma.

## 3. Verificação da constituição

| Princípio | Como este plano cumpre |
| --- | --- |
| P1 Fonte oficial é a verdade | O ajuste passa pelo validador da 005, que recusa fundamento de fonte `complementar`. A ação herda o fundamento por referência à versão aprovada, sem cópia editável. |
| P2 A IA interpreta, não calcula | RN16, RN19, a recusa sem aprovação e a ordem sugerida são **código**, com motivo exibido (`regra_versao = ordem-v2`). Ajuste humano com R$ ou sem fundamento é recusado. A ação RN19 permanece quando duplicidades são consolidadas. |
| P3 Humano no circuito | Nada vira ação sem decisão `aprovado` ou `ajustado`: serviço + gatilho no banco (CA006-05). Toda decisão exige justificativa e é auditada. A ação do jurídico é obrigatória e só é concluída com a manifestação anexada. O lembrete (alerta de plano) só existe para ação criada a partir de diagnóstico aprovado. |
| P4 Privacidade | As evidências podem conter CNPJ e dados pessoais: ficam só no painel, acessíveis ao time fiscal, nunca entram em prompt (a 007 não as indexa) nem em alertas. O download sai como `attachment`, com `nosniff`. |
| P5 Falhar alto | Regras violadas devolvem 422 ou 409 com mensagem em pt-BR. As violações que escapam do serviço são barradas por gatilho (`P0002`). Falha no pedido de novo diagnóstico aparece na tela e segue pelos eventos da 005. Não existe `except: pass`. |
| P6 CPU primeiro | A sugestão de ordem e a recomendação de guarda usam o serviço local de IA existente; nenhuma chamada a provedor externo. O novo diagnóstico vai para a fila `ia` da 002/005. A ordenação determinística é O(n log n) e continua disponível sem IA. |
| P7 Rastreabilidade | Decisão, versão de diagnóstico, versão de ação e evidência são imutáveis. Corrigir = nova versão. A auditoria guarda antes e depois (prazo, responsável, status), usuária, data e justificativa. A evidência guarda hash. |
| P8 Simplicidade | Nenhuma dependência nova, nenhum processo novo. A ordem é calculada na leitura, sem tabela nem rotina de recálculo. |
| P9 pt-BR | Telas, mensagens, motivos da ordem, eventos e commits em pt-BR. `prazo` é `date`; "hoje" é a data de São Paulo; exibição em `dd/mm/aaaa`. |
| P10 Cada informação a quem age | A ação mantém um responsável formal elegível e único; pessoas relacionadas são registradas separadamente, sem ganhar notificações automáticas. Nenhum lembrete vai a outra área. Os eventos da 006 são `conteudo` e a 009 não os encaminha à equipe ClearAI. |

## 4. Arquitetura

```mermaid
flowchart LR
  subgraph WEB["processo web (010)"]
    R1["Fila de revisão / detalhe"] --> SD["revisao.decisao: aprovar, ajustar, descartar"]
    SD -- "ajuste" --> S005["Serviço da 005: nova_versao_humana (validadores)"]
    R2["Gerar ações"] --> SG["revisao.geracao: o_que_fazer + RN16 + RN19"]
    R3["Plano de ação"] --> ORD["revisao.ordem.ordenar (função pura)"]
    R4["Ação: status, prazo, administradora responsável, evidência"] --> SA["revisao.acoes / evidencias"]
    SA --> UP["receber_upload (010)"]
    R1 -- "a_avaliar: novo diagnóstico" --> SOL["Serviço da 005: solicitar_novo"]
  end
  DB[("PostgreSQL: diagnostico (005), revisao, nucleo")]
  ARQ[["nucleo.arquivo: evidências sha256"]]
  SD --> DB
  S005 --> DB
  SG --> DB
  SA --> DB
  UP --> ARQ
  SOL -- "nucleo.trabalho (fila ia)" --> DB
  DB -- "revisao.acoes_para_lembrete(hoje)" --> F009["009 despachante: lembrete D-3"]
  DB -- "revisao.consultas.acoes_para_escalonamento(con, hoje) (Python)" --> F009
  F009 -- "aviso deduplicado" --> INBOX["Caixa de entrada da aplicação"]
  DB -- "visões + ordenar()" --> F008["008 bloco Plano de ação"]
  DB -- "revisao.decidida" --> F007["007: só diagnóstico aprovado entra no conhecimento"]
  INT["vigia: integridade (010)"] --> ARQ
```

**Ciclo de vida da ação** (cada seta é uma nova linha em `acao_versao`):

```mermaid
stateDiagram-v2
  [*] --> a_fazer: criacao
  a_fazer --> em_andamento
  a_fazer --> concluida: com evidência
  em_andamento --> concluida: com evidência
  a_fazer --> cancelada: justificativa (inclui RN16, D006-14)
  em_andamento --> cancelada: justificativa (inclui RN16, D006-14)
  em_andamento --> a_fazer: justificativa
  concluida --> [*]
  cancelada --> [*]
```

Prazo, responsável, esforço e descrição podem mudar em `a_fazer` e `em_andamento`, sem mudar o status. Atraso é derivado (`prazo < hoje` e status aberto) e não é status (spec §5.2).

**Fluxos principais**

1. **Aprovar/descartar:** `POST /revisao/{diagnostico}/aprovar|descartar` com `exige(REVISAR_DIAGNOSTICO)` e justificativa. Numa transação: `INSERT revisao.decisao` (o UNIQUE por diagnóstico barra a decisão concorrente), auditoria e evento `revisao.decidida`.
2. **Ajustar:** o formulário envia `numero_base`. O serviço da 005 valida e cria a versão `humano`, depois a 006 grava a decisão `ajustado` apontando para ela. Tudo numa transação, com auditoria `nova_versao` e `criar`. Erro de validação → 422 com as mensagens da 005 em pt-BR.
3. **Gerar ações:** o `GET` pré-preenche a partir da versão aprovada, com Bianca como responsável sugerida em todas as ações (D006-23). O `POST` recebe a lista final. O serviço confere: aprovação, RN16 presente e intacta, RN19 preservada quando aplicável, uma administradora responsável (Bianca ou Katiane) por ação, prazo preenchido e esforço da ação. Depois grava `acao` + `acao_versao` nº 1, histórico de alocação, auditoria e evento.
4. **Concluir:** anexar evidência PDF/DOCX (`receber_upload` → validação de tipo, hash e antivírus → `revisao.evidencia`) e, em seguida, `POST /acoes/{id}/concluir`, que grava a versão `concluida`. Se a verificação de segurança estiver indisponível ou inconclusiva, o upload é recusado. O gatilho confere a existência de evidência verificada; não há registro de acordo das administradoras (D006-21).
5. **Substituição:** o diagnóstico novo traz `substitui_diagnostico_id` (§6.1). Quando o diagnóstico apontado estava aprovado ou ajustado (D006-28), a fila prioriza o novo e mostra a marca "substitui diagnóstico anterior". O aviso ao Fiscal sai só pela 009 (T18), para não chegar em dobro (D006-30). As ações abertas do diagnóstico anterior recebem o sinal `reavaliacao_pendente`; nenhum status, responsável ou prazo é alterado automaticamente.

## 5. Modelo de dados

Schema `revisao`. Todas as tabelas são **imutáveis** (`nucleo.tornar_imutavel`). Todo `*_em` é `timestamptz` UTC e `prazo` é `date`.

| Tabela | Conteúdo / chaves |
| --- | --- |
| `decisao` | `id` uuid, `diagnostico_id` **UNIQUE** (FK 005), `versao_decidida_id` (FK `diagnostico.diagnostico_versao`), `item_id`, `decisao` (`aprovado`/`ajustado`/`descartado`), `justificativa` (CHECK `length(btrim(…)) >= 10`), `ator`, `ator_id`, `decidido_em`. CHECK: `ajustado` exige versão de origem `humano` (conferido no serviço; teste dedicado) |
| `diagnostico_alocacao_evento` | Histórico append-only de alocação: diagnóstico, pessoa interna responsável pela análise, evento (`alocada`/`substituida`), autora, data/hora e referência à alocação anterior |
| `acao` | `id` uuid, `diagnostico_id`, `diagnostico_versao_id` (versão aprovada), `item_id`, `origem` (`ia`/`regra_rn16`/`regra_rn19`/`humano`), `indice_o_que_fazer` NULL, `contornos` jsonb NULL (só RN16: textos dos contornos), `exige_anexo` bool (true em RN16), `criada_por`, `criada_em` |
| `acao_versao` | `id`, `acao_id`, `numero` (UNIQUE com `acao_id`), `versao_anterior_id` NULL, `descricao`, `responsavel_ator_id` (FK para usuária administradora; Bianca ou Katiane), `responsavel_nome` (cópia no momento), `prazo` date, `esforco` (`baixo`/`medio`/`alto`), `justificativa_esforco`, `status` (`a_fazer`/`em_andamento`/`concluida`/`cancelada`), `motivo` (`criacao`/`status`/`prazo`/`responsavel`/`esforco`/`descricao`), `justificativa` NULL, `decisao_referenciada_id` NULL (FK `revisao.decisao`), `autor`, `autor_id`, `criado_em`. CHECK: justificativa obrigatória quando `motivo IN ('prazo','responsavel')`, `status = 'cancelada'`, ou conclusão direta de `a_fazer`; cancelamento RN16 também exige `decisao_referenciada_id` |
| `acao_alocacao_evento` | Histórico append-only de alocação da ação a Bianca ou Katiane: pessoa anterior/nova, evento (`alocada`/`alterada`/`encerrada`), administradora autora e data/hora. Uma versão vigente deve ter exatamente uma responsável (RN23) |
| `evidencia` | `id` uuid, `acao_id`, `arquivo_sha256` FK `nucleo.arquivo`, `nome_original`, `extensao` (`pdf`/`docx`), `antivirus_estado` (`limpo`), `descricao` NOT NULL, `autor`, `anexada_em`. Evidência só é criada após validação de tipo, hash e resultado limpo do antivírus |
| `pedido_diagnostico` | `id`, `item_id`, `diagnostico_origem_id`, `justificativa` (o que chegou), `trabalho_chave`, `ator`, `criado_em` |
| `recomendacao_guarda` | `id`, `evidencia_id`, `prazo_recomendado`, `justificativa`, `fontes` (referências verificáveis), `modelo`, `prompt_versao`, `criado_em`, `decisao_admin_id`, `decidido_em`. A recomendação não modifica a retenção sem decisão administrativa |
| `sugestao_ordem` | `id`, `gerada_em`, `modelo`, `prompt_versao`, `itens` (IDs de ações abertas e ordem sugerida), `justificativas`; saída consultiva, sem autoridade sobre `ordenar()` |

**Garantias no banco** (defesa em profundidade; o serviço já valida antes):

```sql
-- 1) Sem aprovação, sem ação (RN15, CA006-05)
CREATE FUNCTION revisao.exigir_aprovacao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM revisao.decisao d
                  WHERE d.diagnostico_id = NEW.diagnostico_id
                    AND d.decisao IN ('aprovado','ajustado')
                    AND d.versao_decidida_id = NEW.diagnostico_versao_id) THEN
    RAISE EXCEPTION 'Ação só pode ser criada a partir de diagnóstico aprovado' USING ERRCODE = 'P0002';
  END IF; RETURN NEW;
END $$;
CREATE TRIGGER acao_exige_aprovacao BEFORE INSERT ON revisao.acao
  FOR EACH ROW EXECUTE FUNCTION revisao.exigir_aprovacao();

-- 2) Conclusão só com evidência; RN16 só com arquivo (RN24, RN16)
CREATE FUNCTION revisao.validar_versao_acao() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE a revisao.acao;
BEGIN
  SELECT * INTO a FROM revisao.acao WHERE id = NEW.acao_id;
  IF NEW.status = 'concluida' AND NOT EXISTS (
       SELECT 1 FROM revisao.evidencia e WHERE e.acao_id = NEW.acao_id
          AND (e.arquivo_sha256 IS NOT NULL OR NOT a.exige_anexo)) THEN
    RAISE EXCEPTION 'Ação só pode ser concluída com evidência anexada'
      USING ERRCODE = 'P0002';
  END IF; RETURN NEW;
END $$;
CREATE TRIGGER acao_versao_valida BEFORE INSERT ON revisao.acao_versao
  FOR EACH ROW EXECUTE FUNCTION revisao.validar_versao_acao();
```

Não há avaliação de suficiência no banco: o acordo das administradoras acontece fora do sistema
(D006-21). As transições de status e "versão anterior
terminal não aceita nova versão" também são validadas no serviço, com testes de inserção direta
para os casos críticos.

**Visões e funções (contrato de leitura)**

- `revisao.diagnostico_situacao`: `diagnostico_id`, `item_id`, `estado` (`aguardando_revisao`/`aprovado`/`ajustado`/`descartado`), `versao_aprovada_id`, pessoa responsável pela análise vigente, `decidido_em`.
- `revisao.fila_revisao`: diagnósticos `aguardando_revisao` com os destaques `baixa_confianca`, `contorno_contrato_licitacao`, `a_avaliar` + `pendencias_avaliacao`, `requer_juridico` + contornos, `rn19_prazo_esgotado` e `vigencia_pendente`, mais a relevância do item (004), substituição pendente e ações abertas a reavaliar. A substituição aparece como marca "substitui diagnóstico anterior" na fila; o aviso ao Fiscal é da 009 (D006-30). Ordem: substituições novas primeiro, depois relevância `alta`, depois data de criação.
- `revisao.acao_vigente`: última versão por ação + `origem`, `exige_anexo`, `item_id`, `qtd_evidencias` e administradora responsável. Atraso **não** é calculado na visão (depende de "hoje"): o Python usa `nucleo.tempo`.
- `revisao.juridico_pendente`: diagnósticos com ação RN16 não concluída e os contornos marcados "aguardando jurídico" (CA006-14).
- `revisao.historico_item`: decisões, versões, pedidos, alocações, mudanças de responsável e cancelamentos por `item_id` (CA006-04, CA006-19–22).
- `revisao.acoes_para_lembrete(p_hoje date, p_dias int)`: ações vigentes `a_fazer`/`em_andamento` com `p_hoje BETWEEN data_lembrete AND prazo`, onde `data_lembrete` é `prazo - p_dias` em dias corridos, recuada para o dia útil anterior pelo `nucleo.calendario` quando não for dia útil (D006-20). Devolve `acao_id`, `prazo`, `responsavel_ator_id`, `responsavel_nome`, `descricao`, `item_id`. Quem consome é a 009 pela caixa de entrada.
- `revisao.consultas.acoes_para_escalonamento(con, hoje)` **em Python** (combinado com o Vinicius em 16/12/2026: o calendário de dias úteis só existe em Python, e uma cópia em SQL poderia divergir): ações abertas com mais de 5 dias úteis completos de atraso, contados por `prazos.dias_uteis_entre` sobre `nucleo.calendario` (exclui fins de semana e feriados nacionais); dispara no 6º dia útil após o vencimento (D006-19); devolve uma linha por destinatária (Bianca e Katiane), com ação, prazo, descrição, item, dias úteis de atraso, destinatária, responsável atual (id e nome) e a chave pronta `escalonamento:<acao_id>:<prazo>:<destinataria>` (D006-16). Responsável ausente/inativo → mesma entrega, com a mensagem de atribuição. O resultado é consumido pela 009 e deduplicado no banco.

## 6. Contratos com outras features

### 6.1 Exigido da 005 (sem plano ainda)

| Contrato | Forma esperada |
| --- | --- |
| Tabelas | `diagnostico.diagnostico` (I: `id`, `item_id`, `criado_em`) e `diagnostico.diagnostico_versao` (I, padrão 010 §5.4: `numero`, `versao_anterior_id`, `origem` `ia`/`humano`, `autor`, `justificativa`, `conteudo` jsonb no schema `diagnostico.vN`, `baixa_confianca`, `requer_juridico`, `requer_juridico_origem`, `vigencia_pendente`, `rn19_prazo_esgotado`, versões de prompt, schema, modelo e perfil) |
| Ajuste | `nova_versao_humana(con, diagnostico_id, numero_base, campos, ator, justificativa) -> versao_id`, que levanta `ValidacaoDiagnostico(mensagens_pt_br)`. Aplica o schema, fundamento ≥ 1 de fonte oficial, trecho literal, recusa de R$, `requer_juridico` por código **e** a manutenção de `true` herdado (D006-07) |
| Novo diagnóstico | `solicitar_novo(con, item_id, motivo, ator) -> chave_trabalho`, idempotente pela chave `diagnostico:<item>:pedido:<n>`, com prioridade da fila `ia` igual à relevância do item |
| `o_que_fazer` | Itens com `acao`, `prazo_sugerido_data` (NULL se a vigência estiver pendente), `area_sugerida`, `origem` (`ia`/`regra_rn19`), `esforco` e `justificativa_esforco` por item; `prioridade.esforco` agregado é o maior esforço entre as ações |
| Eventos | `diagnostico.gerado`, `diagnostico.falhou`, `diagnostico.atrasado` (consumidos pela 009) |
| Substituição | `substitui_diagnostico_id` (uuid, opcional, aponta para o diagnóstico anterior do mesmo item) em `diagnostico.vigente`, em `diagnostico.situacao` e no payload do `diagnostico.gerado`. Formato combinado com o Kaike em 15/12/2026; consumido pela 006 (T09), 007, 008 (T02) e 009 (T18). Quem cria o campo e quando ele é preenchido: D006-29 e D006-28 |

### 6.2 Eventos publicados (categoria `conteudo`, `versao_esquema = 1`, payload só com ids)

| Evento | Payload | Consumidor |
| --- | --- | --- |
| `revisao.decidida` | `diagnostico_id`, `versao_id`, `item_id`, `decisao` | 007 (só diagnóstico aprovado ou ajustado entra no conhecimento, P3); 009 (sem alerta) |
| `revisao.acoes_criadas` | `diagnostico_id`, `item_id`, `acao_ids` | 008; 009 (sem alerta) |
| `acao.versao_criada` | `acao_id`, `numero`, `motivo`, `status` | 008; 009 (sem alerta) |
| `revisao.diagnostico_solicitado` | `item_id`, `diagnostico_origem_id`, `pedido_id` | 008 |

### 6.3 Para 008, 009 e 010

- **008:** bloco "Plano de ação" e "Prioridades da semana" chamam `revisao.ordem.ordenar()` sobre `revisao.acao_vigente` (CA008-06), e a fila de revisão vem de `revisao.fila_revisao`.
- **009:** `acoes_para_lembrete(hoje, dias)` todo dia. Chave de deduplicação `lembrete:<acao_id>:<prazo>`. Também chama `revisao.consultas.acoes_para_escalonamento(con, hoje)` (Python) e grava um aviso na caixa de entrada, com chave única `escalonamento:<acao_id>:<prazo>:<destinataria>`. A entrega é persistida antes da apresentação; falhas são registradas e reprocessadas sem criar avisos duplicados. O e-mail fica fora do MVP. O escalonamento operacional ocorre após mais de 5 dias úteis completos, sem contar fins de semana e feriados. O resumo semanal usa `ordenar()` para "Comece por aqui".
- **010:** `Exportavel` `diagnosticos` (item, efeito, decisão, data, autor) e `acoes` (descrição, responsável, prazo, esforço, status, atrasada, posição, motivo, item). As evidências entram na verificação de integridade sem nada novo.

### 6.4 Interface da ordem sugerida

```python
@dataclass(frozen=True)
class AcaoOrdenavel: id: UUID; prazo: date; esforco: Literal["baixo","medio","alto"]; status: str; criada_em: datetime
@dataclass(frozen=True)
class Posicao: acao_id: UUID; posicao: int; comece_por_aqui: bool; motivo: str; regra_versao: str = "ordem-v2"
def ordenar(acoes: Iterable[AcaoOrdenavel], hoje: date) -> list[Posicao]: ...
```

Regra `ordem-v2` (D006-13):
1. Só ações `a_fazer` e `em_andamento`.
2. **Atrasadas** (`prazo < hoje`) primeiro, da mais antiga à mais recente; desempate por esforço crescente, `criada_em` e `id`.
3. **Vencimento em até 2 dias** vem em seguida, antes de qualquer ação com prazo maior, independente do esforço; ordenar por prazo e depois por esforço crescente.
4. As demais são agrupadas por urgência: até 30 dias, 31–90 dias e mais de 90 dias ou sem data. Dentro da faixa, menor esforço primeiro; desempate por prazo, `criada_em` e `id`.
5. Motivos exibem prazo, urgência e esforço. No MVP, o `ServicoIA` gera uma lista de IDs de ações abertas em ordem sugerida e uma justificativa curta por posição. A saída é validada contra os IDs recebidos; IDs ausentes ou duplicados invalidam a sugestão inteira. Ela aparece separada da ordem calculada por regra e nunca a substitui. Falha/indisponibilidade da IA deixa a ordenação por regra disponível e informa que a sugestão não foi gerada.
6. A posição 1 recebe `comece_por_aqui`.

A ordem é calculada em cada leitura com `hoje` de São Paulo, o que cobre "recalcular a cada mudança e na virada do dia" sem estado guardado.

## 7. Configuração

`config/revisao.yaml` (versionado; o hash do arquivo é registrado nos logs de subida):

```yaml
versao_formato: 1
ordem:
  vencimento_iminente_dias: 2
  urgencia_dias: { alta: 30, media: 90 }       # baixa: > 90 dias ou sem data
lembrete: { dias_antes: 3, contagem: corridos, se_nao_util: dia_util_anterior }   # RF36, D006-20
juridico: { prazo_padrao_dias_uteis: 10 }     # D006-12
justificativa: { minimo_caracteres: 10 }
evidencia:                                    # D006-05
  extensoes: [pdf, docx]
  max_mb: 25
  guarda_minima_anos: 5
  antivirus_indisponivel: bloquear
escalonamento:
  dias_uteis_apos_vencimento: 5                # calendário útil exclui fins de semana e feriados; decisão MVP D006-03; dispara no 6º dia útil (D006-19)
  destinatarias: [bianca, katiane]             # D006-16
  canal_mvp: caixa_entrada
  email: fase_posterior
```

Não há variável de ambiente nova. As permissões vêm da matriz da 010:
- `REVISAR_DIAGNOSTICO`: aprovar, ajustar, descartar e pedir novo diagnóstico;
- `GERIR_ACOES`: gerar, editar, anexar, concluir e cancelar;
- `VER`: telas de consulta.

**Rotas da API** (prefixo `/api`; todas com `exige`; escrita com CSRF; consumidas pelas telas React, D006-31):

| Rota | Permissão |
| --- | --- |
| `GET /revisao`, `GET /revisao/{diagnostico}` | `VER` |
| `POST /revisao/{diagnostico}/aprovar` · `/ajustar` · `/descartar` | `REVISAR_DIAGNOSTICO` |
| `POST /itens/{item}/novo-diagnostico` | `REVISAR_DIAGNOSTICO` |
| `GET /revisao/{diagnostico}/gerar-acoes`, `POST /revisao/{diagnostico}/acoes` | `GERIR_ACOES` |
| `GET /acoes` (ordem sugerida, filtros por status, responsável e "minhas ações"), `GET /acoes/{id}` | `VER` |
| `POST /acoes/{id}/status` · `/prazo` · `/responsavel` · `/esforco` · `/evidencias` · `/concluir` · `/cancelar` | `GERIR_ACOES` |
| `GET /acoes/{id}/evidencias/{ev}` (download `attachment`) | `VER` |
| `POST /acoes/{id}/recomendacao-guarda/decidir` | `GERIR_ACOES` |

Os destaques (CA006-15) usam texto + ícone com `aria-label`, nunca só cor: "Baixa confiança", "A avaliar: <pendências>", "Contorno com contrato/licitação", "Exige manifestação do jurídico", "Prazo já esgotado pela RN19". "Comece por aqui" também é texto.

## 8. Decisões técnicas (ADRs curtos)

**ADR-60 Revisão como decisão imutável, estado derivado.**
- Contexto: P3 e P7; a 005 grava o diagnóstico como imutável.
- Decisão: tabela `revisao.decisao`, UNIQUE por diagnóstico. `aguardando_revisao` é a ausência de linha.
- Alternativas: coluna `status` mutável no diagnóstico (fere a imutabilidade da 005 e exige exceção); várias decisões por diagnóstico (reabre a revisão sem regra clara, D006-08).
- Consequência: a concorrência entre as duas administradoras se resolve pelo UNIQUE ("outra pessoa já decidiu; recarregue"). Corrigir um diagnóstico já decidido = pedir novo diagnóstico.

**ADR-61 Ajuste pelo serviço da 005, com os mesmos validadores.**
- Decisão: a 006 nunca grava `diagnostico_versao` por conta própria; chama `nova_versao_humana`. `requer_juridico` = regra sobre a nova versão **ou** valor herdado da versão anterior (suposição da D006-07).
- Alternativa: validação própria na 006 (duas regras do P2 divergindo com o tempo).
- Consequência: a 006 depende do contrato §6.1.

**ADR-62 Status das ações em histórico imutável (`acao_versao`).**
- Contexto: o plano 010 §5.4 recomenda histórico imutável; P7 pede antes e depois; CA006-12 pede prazo anterior e novo.
- Decisão: entidade `acao` estável + `acao_versao` imutável. Toda mudança é uma nova versão com `motivo`; vigente = maior `numero`; concorrência otimista por `numero_base`.
- Alternativas: (a) status mutável + auditoria (exceção declarada, como `sessao`), mais simples de consultar, mas a trilha depende de a aplicação lembrar de auditar e um UPDATE errado apaga o estado anterior; (b) tabela só de status + outra de versões de prazo e responsável (duas linhas do tempo para juntar na leitura).
- Consequência: uma tabela, uma visão, o mesmo componente `historico_versoes`. O volume é trivial (dezenas de ações por mês).

**ADR-63 Regras de geração no código, com trava dupla.**
- Decisão:
  - A RN16 é inserida pelo serviço; o POST sem ela ou com o texto alterado → 422. Cancelamento excepcional exige justificativa e é registrado como nova versão e auditoria (D006-14).
  - A ação RN19 permanece na consolidação de duplicidades; as ações duplicadas são unidas a ela, sem apagar histórico (D006-09).
  - A aprovação é exigida por gatilho.
- Alternativa: só validação no serviço (um caminho novo, como CLI ou script, poderia contorná-la).

**ADR-64 Conclusão com evidência garantida pelo banco.**
- Decisão: gatilho em `acao_versao` (§5). A evidência é anexada antes da conclusão, em requisição própria, e a tela de concluir lista as evidências já anexadas.
- Alternativa: anexo e conclusão na mesma requisição (formulário multiparte grande; repetir o upload se a conclusão falhar).

**ADR-65 Ordem determinística e sugestão consultiva de IA.**
- Decisão: `ordenar()` em Python (§6.4), com atrasadas primeiro, depois vencimento em até 2 dias,
  e as demais por faixa de urgência com menor esforço primeiro. No MVP, a IA também gera uma
  sugestão ordenada, com justificativas, exibida separadamente; ela nunca substitui a regra.
- Alternativas: colocar ações de maior esforço antes das que vencem em até 2 dias; usar a
  sugestão da IA como ordem executável. Ambas foram descartadas para preservar prioridade por prazo
  e decisão humana.
- Consequência: 006, 008 e 009 mostram a mesma ordem; a regra é testável por propriedades.

**ADR-66 Lembrete: a 006 decide o que está "devido", a 009 envia.**
- Decisão: função `acoes_para_lembrete(hoje, dias)`; a 009 deduplica por `lembrete:<acao>:<prazo>`. Se o despachante estiver parado em D-3, o lembrete sai quando ele voltar, até o próprio prazo.
- Alternativa: a 006 publica `acao.lembrete_devido` por rotina própria (mais um laço e um agendador para a mesma coisa).

**ADR-69 Escalonamento automático para a caixa de entrada da aplicação.**
- Decisão: a 009 consome ações abertas com mais de 5 dias úteis completos de atraso (fins de semana e feriados não contam) e cria um aviso idempotente na caixa de entrada de Bianca e de Katiane, indicando a responsável (D006-16), no 6º dia útil após o vencimento (D006-19). Sem responsável disponível, o aviso traz "Alguém precisa pegar essa atividade". E-mail fica para fase posterior.
- Cada ação/vencimento/destinatária tem uma chave única; a tentativa, falha e eventual sucesso ficam na trilha. Uma falha de entrega não gera novo aviso lógico nem apaga o alerta pendente.
- O prazo de 5 dias úteis (em vez dos 2 dias úteis da RN23) e o público restrito às administradoras são decisões de escopo do MVP; o texto da RN23 não é alterado.

**ADR-70 Evidência validada e retenção deliberada.**
- Decisão: apenas PDF/DOCX até 25 MB; verificar extensão, conteúdo real, hash e antivírus antes de criar a evidência. Scanner indisponível ou resultado inconclusivo bloqueia o upload. URL externa não é evidência.
- A retenção mínima é de 5 anos. O `ServicoIA` local pode recomendar prazo maior com fontes verificáveis; a recomendação é registrada, mas somente decisão explícita das administradoras altera o prazo aplicável.
- A sugestão de retenção não é uma decisão jurídica automatizada e não altera/exclui arquivos por conta própria.

**ADR-67 Responsabilidade formal da ação restrita ao time Fiscal.**
- Decisão: uma administradora aloca a ação a Bianca ou Katiane, inclusive a si mesma. A pessoa
  alocada é a responsável única conforme RN23; a alteração mantém histórico. O diagnóstico também
  tem uma pessoa responsável pela análise, alocada por uma administradora.

**ADR-68 Novo diagnóstico a pedido pela fila da 005.**
- Decisão: só para diagnóstico decidido com efeito `a_avaliar`. Exige justificativa ("o que chegou"), grava `pedido_diagnostico` e chama `solicitar_novo`. O diagnóstico anterior e as ações dele permanecem.
- Quando o novo diagnóstico substituir o anterior, ele recebe prioridade e gera alerta ao Fiscal. As
  ações abertas do anterior ficam sinalizadas para reavaliação, sem alteração automática.
- Alternativa: liberar para qualquer diagnóstico (fila `ia` em CPU; a spec só pede `a_avaliar`).

## 9. Dependências

Nenhuma nova. FastAPI, React (ADR-01 revisto no plano 010), python-multipart (upload), pydantic e psycopg já foram justificados nos planos 001 e 010. A conferência do tipo do arquivo fica no `receber_upload` da 010.

| Dependência | Justificativa (1 linha) | Alternativa descartada |
| --- | --- | --- |
| — | Ordem, regras e telas usam só a stdlib e a base existente | Biblioteca de workflow ou máquina de estados (ex.: `transitions`), desnecessária para quatro estados |

## 10. Estratégia de testes

Base dos planos 001 e 010. Enquanto as tabelas reais da 005 não existirem, os diagnósticos vêm de uma **fixture de migração de teste** que segue o contrato §6.1, com um validador falso que reproduz as recusas da 005.

| CA | Tipo | Como testar |
| --- | --- | --- |
| 01 | integração | POST aprovar sem justificativa → 422 em pt-BR e 0 linhas em `decisao`. Com justificativa → `aprovado`, auditoria com justificativa e evento `revisao.decidida`. Sessão `leitura` → 403 (`REVISAR_DIAGNOSTICO`). |
| 02 | integração | Ajuste de `como_afeta` → versão `humano` com `versao_anterior_id` = versão da IA; decisão `ajustado` aponta para ela; UPDATE na versão da IA → `P0001`; o histórico mostra 2 versões e "Vigente". |
| 03 | integração | Ajuste sem fundamento → 422 com a mensagem da 005; nenhuma versão nem decisão. Variações: trecho não literal; "R$" em `como_afeta`. |
| 04 | integração | Descartar com justificativa → `descartado`; POST de ações → 409; `historico_item` mostra o descarte. |
| 05 | integração | Diagnóstico aguardando → POST de ações → 409. INSERT direto em `revisao.acao` → `P0002` (gatilho). |
| 06 | integração | Versão aprovada com 3 itens em `o_que_fazer` → GET mostra 3 linhas com prazo sugerido, esforço e justificativa definidos por item; edição + POST → 3 ações nº 1 com os valores correspondentes. |
| 07 | integração | POST sem uma administradora responsável por ação → 422. Só Bianca ou Katiane podem ser alocadas; troca exige justificativa e mantém histórico. |
| 08 | integração (006 + 009) | Ação `em_andamento` com prazo em 27/11/2026; relógio em 24/11 → `acoes_para_lembrete` a devolve; o despachante (009) entrega 1 lembrete; nova execução em 24/11 e 25/11 → nenhum novo; prazo em 01/12/2026 (D-3 no sábado) → lembrete em 27/11; envio registrado em `alertas.entrega`. Fecha na T17 da 009. |
| 09 | integração | Ação concluída em 22/11, prazo em 27/11; relógio em 24/11 → a função não a devolve; 0 alertas. |
| 10 | integração | Concluir sem evidência → 422. INSERT direto de versão `concluida` → `P0002`. |
| 11 | integração | Upload de PDF/DOCX + descrição → concluir, sem registro de concordância; o `sha256` em `nucleo.arquivo` confere com os bytes; antivírus limpo obrigatório; extensão/tipo não permitido ou scanner indisponível → upload bloqueado; UPDATE em `evidencia` → `P0001`. |
| 12 | integração | Reprogramar com justificativa → versão `motivo=prazo`; auditoria com `antes.prazo`, `depois.prazo`, ator e data. Sem justificativa → 422 e CHECK no banco. |
| 13 | integração | `requer_juridico=true` → a linha RN16 aparece sem o botão remover; POST sem ela ou com o texto alterado → 422. |
| 14 | integração | Ação RN16 sem PDF/DOCX verificado → concluir recusado (`exige_anexo`). Com PDF/DOCX limpo → `concluida`; `juridico_pendente` vazia. |
| 15 | integração + a11y | Fila com `baixa_confianca`, `a_avaliar` (com pendências) e contorno de licitação → o HTML contém cada texto e ícone com `aria-label`; axe sem violações A/AA nos dois temas. |
| 16 | unidade + integração | `ordenar(A=+30, B=+10, C=-2)`, todas de esforço baixo → C, B, A; C com `comece_por_aqui` e motivo "atrasada há 2 dias; esforço baixo". A tela `/acoes` mostra a mesma ordem. |
| 17 | unidade | `ordenar(A=baixo,+2; B=alto,+5)` → A, B; vencimento em até 2 dias tem prioridade independente do esforço. |
| 18 | unidade | Na mesma faixa de urgência e fora da janela de 2 dias, menor esforço vem primeiro; validar também a sugestão IA separada quando divergir. |
| 19 | integração | Uma administradora aloca a pessoa responsável pela análise; histórico exibe quem alocou, para quem e quando. |
| 20 | integração + e2e | Diagnóstico novo para item com diagnóstico aprovado anterior: aparece primeiro na fila, com a marca "substitui diagnóstico anterior", e a 009 avisa o Fiscal (D006-30); ações abertas do anterior ficam sinalizadas para reavaliação sem mudança automática. |
| 21 | integração | Alocar, trocar ou encerrar responsável da ação registra autora, pessoa anterior/nova e data/hora; só Bianca/Katiane podem receber a alocação e sempre há exatamente uma responsável vigente. |
| 22 | integração | Com evidência verificada, uma administradora conclui a ação sem avaliação ou concordância da outra; não existe rota nem tabela de avaliação de evidência (D006-21). |

Testes de base (sem CA): imutabilidade das tabelas `revisao.*`; responsável da ação limitado a Bianca ou Katiane; alteração de responsável gera histórico; escalonamento após mais de 5 dias úteis completos, sem contar fins de semana e feriados, executado uma única vez por ação/vencimento; aviso chega a ambas as administradoras, com ou sem responsável (sem responsável, com o texto acordado); falha da caixa de entrada não duplica aviso e mantém tentativa pendente; e-mail não é exigido no MVP; antivírus indisponível bloqueia o upload; recomendação de guarda apresenta fontes e não altera o prazo sem decisão administrativa; sugestão de IA só contém IDs de ações abertas existentes e falha sem afetar `ordenar()`; pedido de novo diagnóstico idempotente; concorrência de decisões; download de evidência com `Content-Disposition: attachment` e `nosniff`.

## 11. Ordem de implementação

Um commit por tarefa, em pt-BR, com teste junto. Nada começa antes da aprovação da spec 006 e deste plano.

| # | Tarefa | CA / entrega | Bloqueio |
| --- | --- | --- | --- |
| T00 | `revisao.ordem.ordenar()` + testes de unidade e de propriedades | 16, 17, 18 | — (pode começar já) |
| T01 | `NNNN_revisao.sql`: tabelas, gatilhos `exigir_aprovacao` e `validar_versao_acao`, visões, `acoes_para_lembrete`; teste de catálogo de imutabilidade | base | migração da 005 (`diagnostico.*`); antes dela, fixture de teste |
| T02 | `config/revisao.yaml` + carregador validado | base | D006-05, D006-12 (padrões) |
| T03 | Serviço de decisão: aprovar e descartar, auditoria, evento | 01, 04 | T01 |
| T04 | Ajuste via `nova_versao_humana` + decisão `ajustado` | 02, 03 | contrato da 005 §6.1; D006-07 |
| T05 | Geração de ações: pré-preenchimento, inclusão de ação nova, RN16 obrigatória, RN19 preservada e alocação de responsável formal entre Bianca e Katiane | 05, 06, 07, 13 | T03; D006-01, D006-09, D006-10 |
| T06 | Versões da ação: status, prazo, responsável, esforço; transições; justificativas | 12 | T05; D006-08 |
| T07 | Evidências PDF/DOCX com antivírus fail-closed e conclusão; visão `juridico_pendente` | 10, 11, 14, 22, 24 | T06; antivírus disponível; D006-05 |
| T08 | Pedido de novo diagnóstico (`a_avaliar`) — próxima entrega (D006-25) | base §5.5 | `solicitar_novo` da 005 |
| T09 | Telas React e API de revisão: fila, alocação do responsável pela análise, alerta de substituição (pelo `substitui_diagnostico_id`), reavaliação das ações abertas, histórico, aprovar, ajustar e descartar | 01–04, 15, 19–21 | T03, T04; base web da 010 (fase A) |
| T10 | Telas React e API de ações: gerar ações, alocar Bianca/Katiane, plano com ordem determinística e sugestão de IA separada, detalhe e histórico | 06, 07, 12–14, 16, 18, 19, 23 | T05–T07, T14 |
| T11 | `Exportavel` de diagnósticos e ações | exportação (010) | T10 da 010 |
| T12 | Integração com a 009: lembrete D-3 e escalonamento na caixa de entrada; `acoes_para_escalonamento` em Python; deduplicação, retry e fallback para ambas | 08, 09, 23 | T17 da 009 (pronta em 16/12/2026) |
| T13 | Acessibilidade (axe, teclado, dois temas) das telas novas | 15 | T12 da 010 |
| T14 | Serviço de sugestão de ordem por IA, schema restrito a IDs existentes e testes; falha não afeta regra | 18 | T05 do 002; T05 |
| T15 | Recomendação assistida de guarda superior a 5 anos, com fontes verificáveis e decisão administrativa explícita — próxima entrega (D006-25) | 25 | Serviço de IA local do 002; T07 |
| T16 | Nova semente da demo: apagar as ações da demo e recriá-las com as regras aprovadas (responsável única, evidência só PDF/DOCX verificada, sem links) | base | T05–T07 (D006-27) |

Prioridade: T00 a T03 primeiro (independentes da 005), depois T04 a T07 assim que o contrato da 005 estiver fixado.
Até 23/12/2026 entram todas as tarefas, exceto T08 e T15, que ficam para a próxima entrega (D006-25). A substituição de diagnóstico (CA006-20) entra até 23/12, na T09.

## 12. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| R1 A 005 ainda não tem plano; o contrato §6.1 pode mudar | Retrabalho no ajuste e na geração | Contrato explícito aqui; fixture de teste; revisão cruzada quando o plano 005 for escrito |
| R2 Esforço único por diagnóstico | O desempate da DIA-02 não diferencia ações do mesmo diagnóstico | Esforço e justificativa por ação no schema da 005; resumo do diagnóstico = maior esforço entre as ações (D006-10) |
| R3 Alocação sem rastreabilidade | Não fica claro quem analisa ou quem é responsável pela ação | Histórico imutável registra pessoa, papel, alocação/alteração, autora e data/hora (D006-01) |
| R4 Esforço passa à frente de ação que vence em até 2 dias | Ação urgente fica atrasada | Prazo de até 2 dias tem prioridade; sugestão da IA aparece separada (D006-13) |
| R5 Evidências com dados pessoais ou de clientes | Exposição (LGPD) | Só o time fiscal acessa; nunca vão para IA nem alerta; download `attachment`; retenção pela D006-05 |
| R6 Arquivo malicioso ou scanner indisponível | Malware armazenado ou evidência não verificada | Somente PDF/DOCX; verificar conteúdo, hash e antivírus; indisponibilidade bloqueia upload |
| R7 Disco cresce com anexos | Falta de espaço | Limite de 25 MB; deduplicação por conteúdo (001); monitorar o volume |
| R8 "Hoje" calculado em UTC por engano | Atraso e lembrete com um dia de erro | Sempre `nucleo.tempo.hoje_local()`; teste perto da meia-noite UTC (21h em São Paulo) |
| R9 Decisão definitiva incomoda na prática | Pedido para "desfazer" | Novo diagnóstico a pedido; D006-08 |

## 13. Decisões e dependências vigentes

| ID | Decisão vigente | Efeito no plano |
| --- | --- | --- |
| D006-01 | Uma administradora aloca cada ação para Bianca ou Katiane; a alocada é a única responsável formal. Responsável pela análise do diagnóstico também é alocada por uma administradora | Guardar alocação anterior/nova, autora e data/hora; sem responsáveis externos ao Fiscal |
| D006-02 | Uma aprovação do Fiscal basta; análise jurídica é fora do sistema | Uma decisão por diagnóstico |
| D006-03 | Escalonamento automático entra no MVP após mais de 5 dias úteis completos de atraso; fins de semana e feriados não contam; caixa de entrada da aplicação; e-mail em fase posterior; as duas administradoras recebem, com a indicação da responsável (D006-16), no 6º dia útil (D006-19) | 009 idempotente, com tentativas/falhas auditadas; texto da RN23 não muda; prazo do MVP difere dos 2 dias úteis oficiais e fica registrado como desvio de escopo |
| D006-05 | Somente PDF/DOCX até 25 MB; antivírus obrigatório e fail-closed, local e offline na VM (D006-24); guarda mínima de 5 anos | IA local pode recomendar prazo maior com fontes verificáveis; decisão explícita das administradoras; sem link como evidência |
| D006-07 | `requer_juridico` herdado não pode ser removido | Validação na criação da versão humana |
| D006-08 | Decisão final; ações concluídas/canceladas são terminais; concluir de `a_fazer` é permitido com evidência e justificativa | Travas de transição e testes |
| D006-09 | RN19 é preservada ao consolidar duplicidades | Unir duplicadas à ação RN19 e manter trilha |
| D006-10 | Esforço e justificativa por ação; esforço agregado do diagnóstico é o maior das ações | Alinhado ao schema atualizado da spec e do plano 005 |
| D006-11 | Links externos não são aceitos como evidência no MVP | Evidência somente PDF/DOCX verificado |
| D006-12 | Prazo padrão jurídico: 10 dias úteis, editável; se a vigência vier antes, 2 dias úteis antes dela | Função de prazo útil |
| D006-13 | Regra: atrasadas, vencimento em até 2 dias, urgência (≤30, 31–90, >90/sem data) e menor esforço primeiro; IA sugere à parte | `ordem-v2`; CA006-17/18 |
| D006-14 | RN16 pode ser cancelada excepcionalmente com justificativa, histórico e destaque; sem segunda aprovação | Não bloquear cancelamento no gatilho; auditar como nova versão |
| 15/12/2026 (Kaike) | Substituição marcada por `substitui_diagnostico_id` (uuid, opcional, aponta para o diagnóstico anterior do mesmo item) em `diagnostico.vigente`/`situacao` e no payload do `diagnostico.gerado` | T09 lê o campo; 008 (T02) e 009 (T18) dependem dele. Campo criado pelo Vinicius na 005, migração 0021 (D006-29); substituição só com anterior aprovado ou ajustado (D006-28) |
| 16/12/2026 (Vinicius) | `acoes_para_escalonamento` em Python, com a chave pronta; aviso de substituição só pela 009 (D006-30); próxima migração da 006: 0024 | T12; T09 sem aviso próprio |
| 16/12/2026 (Vinicius) | Migrações da 006 na faixa 0024 a 0029; a 009 passou a usar a 0030 (`0030_alertas_v2.sql`, já commitada) para não colidir | T01 e demais migrações da 006 numeradas dentro da faixa; passar da 0029 só depois de combinar com o Vinicius |
| D006-31 (16/12/2026) | Correções da 006 só na API `/api` e nas telas React; telas Jinja2 da 006 congeladas e fora do menu | T09, T10 e T13 trabalham sobre o React; nenhuma correção nos templates `web/templates/revisao/*` |
| — | Contratos de eventos, autenticação e notificações continuam sujeitos aos planos 005, 009 e 010 | Revisar compatibilidade antes da implementação |

> Nota (29/10/2026): nomes de eventos e visões de outras features alinhados aos planos que os publicam (004, 005, 003 e 006). As colunas exatas são confirmadas na primeira tarefa de contrato.

## Adendo (01/12/2026) — demo e respostas de 30/11

> **Registro histórico da demo.** O código da demo foi escrito antes da aprovação formal da spec e deste plano,
> como exceção autorizada pelo usuário em 30/11/2026, para a demo de 01/12/2026 (código até o commit `e3710b5`).
> As respostas e contradições listadas abaixo documentam apenas aquele estado da demo; não são requisitos vigentes.
> Em caso de divergência, prevalecem a spec atual e as seções consolidadas deste plano, sem alteração de RN.
>
> **Presumidos.** O que depende do fiscal, do ADM do M365 ou da TI segue com valor presumido: `PRESUMIDO(<id>)` no
> código e na configuração e, na tela, o selo "Presumido · aguardando validação fiscal". Esses itens estão no
> checklist do time com o status "Aguardando validação fiscal".
>
> **Ambiente da demo.** Banco separado `painel_demo`, só dados fictícios (`painel demo semear`, etapas 003 a 009),
> `PAINEL_AMBIENTE=demo`, login de teste e IA pelo adaptador `fixo`. Roteiro: `docs/demo-roteiro.md`.

### Registro histórico da demo (não representa decisões vigentes)

As respostas abaixo foram registradas durante a validação da demo. As decisões atuais dos itens D006-01,
D006-03, D006-05, D006-11 e D006-13 estão consolidadas nas seções anteriores e na tabela de decisões
vigentes (§13); em caso de divergência, prevalecem aquelas decisões.

### Respostas de 30/11

| Dúvida | Resposta | Efeito no plano |
|---|---|---|
| D006-01 | Saem `responsavel_*`; entram `executor_area` (áreas da D005-12), `executor_nome` (opcional, com guarda de CPF/CNPJ) e `acompanhante` (uma das administradoras) | ADR-67 sai. `PRESUMIDO(fis-d006-01)` |
| D006-02 | Uma decisão por diagnóstico; sem dupla aprovação | `decisao` UNIQUE por diagnóstico. `PRESUMIDO(fis-d006-02)` |
| D006-03 | A 006 não agenda | `prazos.situacao_prazo()` → `no_prazo`, `lembrete_d3`, `vence_hoje`, `atrasada`, `escalar`; a 009 consome |
| D006-05 | Lista de extensões + assinatura do arquivo | `antivirus='sem_verificacao'` com aviso. `PRESUMIDO(ti-antivirus, fis-d006-05)`. Expurgo depois |
| D006-07 | Já garantido | Pela `nova_versao_humana` (005) |
| D006-08 | Concluída e cancelada são terminais | Gatilho recusa versão após estado terminal; `concluida` exige justificativa + evidência (C10: o plano só exigia ao cancelar e reprogramar) |
| D006-09 | RN19 preservada ao consolidar duplicidades | Unir ações duplicadas à RN19, sem apagar os registros |
| D006-11 | Link `https://` sem cópia na demo (`link_sem_copia`) | Link nunca conclui a RN16 |
| D006-12 | Prazo do jurídico em dias úteis | `prazo_juridico(hoje, vigencia)` (C8: o plano usava dias corridos) |
| D006-13 + D005-03 | Regra `ordem-v2`: atrasadas; até 2 dias; depois faixa de urgência (≤ 30, ≤ 90, > 90) e menor esforço primeiro. A IA vira `sugestao_ordem`, lado a lado quando diverge | CA006-17 reescrito (C5). `PRESUMIDO(fis-d006-13)` |
| D006-14 | Cancelamento da RN16 sem segunda administradora | O gatilho deixa de barrar o cancelamento; ação cancelada com `destaque` (C6) |

### Contradições com o plano

- C3: valem os nomes da 005; corrigir o plano 006 §5, §6.1 e §6.2.
- C9: limite de 25 MB e 9 tipos de arquivo (10 extensões em `config/revisao.yaml`); o plano tinha 20 MB e 6 tipos.
- C4, C5, C6, C8 e C10: ver a tabela acima.

### Na demo

- Migração `0017_revisao.sql`. Telas `/revisao` (fila, detalhe, aprovar, ajustar, descartar, gerar ações) e
  `/acoes` (lista, detalhe, status, concluir, cancelar, evidências).
- Ordem `ordem-v2` + Sugestão da IA (adaptador `fixo`) lado a lado; evidência em arquivo (PDF fictício) e link.

### Cortes da demo

- Reprogramar (CA006-12), voltar para `a_fazer`, cópia de link e proteção SSRF, antivírus real, expurgo.
- Pedido de novo diagnóstico, `Exportavel`, axe, envio de alertas, IA real na sugestão, ajuste de fundamento e de
  `o_que_fazer`.

### Presumidos desta feature

`fis-d006-01`, `fis-d006-02`, `fis-d006-05`, `fis-d006-13` e `ti-antivirus`.
