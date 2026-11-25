# Spec 009 — Alertas

Status: **rascunho (CHECKPOINT 1)** · Requisitos: RF34, RF35, RN21, RNF02, ALR-01, ALR-02 · Semana: 16/11 a 20/11

## 1. Objetivo

Avisar o time fiscal — e **somente** ele — pelo Microsoft Teams e por e-mail, na cadência certa:
imediatamente para relevância alta, em resumo diário para média e em resumo semanal toda
segunda-feira até 9h, além dos alertas operacionais (falhas de coleta, lembretes de ação).
A equipe ClearAI (desenvolvimento, segurança e infraestrutura) recebe **somente** alertas
operacionais: falhas de coleta (spec 001) e eventos de segurança e integridade (spec 010), nunca
alertas de conteúdo. A TI interna e o SOC não recebem alertas (ata de 27/10/2026).

## 2. Usuários

- **Destinatárias**: Bianca e Katiane (time fiscal), para os alertas de conteúdo, de coleta e de
  processamento. Os de segurança vão só à equipe ClearAI.
- **Equipe ClearAI**: só alertas operacionais — falhas de coleta e eventos de segurança e
  integridade (ALR-02).
- **TI interna e SOC**: não recebem (ata de 27/10/2026).
- **Diretoria**: não recebe no MVP.

## 3. Rastreabilidade de requisitos

| ID | Descrição nesta spec |
| --- | --- |
| RF34 | Alertas por Teams e e-mail; relevância alta entregue em até 15 min. |
| RF35 | Resumo semanal para o fiscal, toda segunda-feira até 9h. |
| RN21 | Cadência por relevância: alta imediata, média em resumo diário. O documento também inclui o responsável da área e manda a baixa no resumo semanal; no MVP só o fiscal recebe (ALR-01). |
| ALR-01 | Alertas de conteúdo (normas, diagnósticos, resumos, lembretes) restritos ao time fiscal. |
| ALR-02 | A equipe ClearAI recebe só os alertas operacionais: falhas de coleta (regras do scraper, seção 4 do documento), falhas de infraestrutura de processamento (IA indisponível, fila atrasada, processo parado) e eventos de segurança e integridade (decisão de 29/10/2026). |
| RNF02 | Fonte sem coleta há mais de 24 h alerta a equipe ClearAI (spec 001 §6.8). O documento diz "TI"; pela ata, o papel é da equipe ClearAI. |

Referência: `referencia/requisitos-v1.0.md` (documento de requisitos v1.0). Escopo e prioridade seguem o acordado com o cliente (ver `validacao-requisitos.md`, seção 0). IDs com prefixo local (ex.: `FLT-01`) não existem no documento e são escopo acordado.

## 4. Histórias de usuário

- **H1** Como fiscal, quero saber na hora quando sai algo de relevância alta.
- **H2** Como fiscal, quero um resumo diário do que é média, para não ser interrompida.
- **H3** Como fiscal, quero toda segunda-feira, antes das 9h, um resumo da semana.
- **H4** Como fiscal, quero ser avisada quando uma fonte quebrar.

## 5. Requisitos funcionais detalhados

### 5.1 Tipos de alerta
| Tipo | Gatilho | Canal | Cadência |
| --- | --- | --- | --- |
| Relevância alta | item com relevância final `alta` (e diagnóstico, quando houver) | Teams + e-mail | imediato |
| Resumo diário | itens `media` do dia + diagnósticos aguardando revisão | Teams + e-mail | 1×/dia (horário: D009-02) |
| Resumo semanal | novidades, prioridades, vigências próximas, ações vencendo/atrasadas, falhas | Teams + e-mail | segunda-feira, entregue até 09h00 (São Paulo) |
| Falha de coleta | spec 001 §6.8, incluindo fonte sem coleta há mais de 24 h (RNF02) | Teams + e-mail para o fiscal **e a equipe ClearAI** | imediato, com agrupamento |
| Evento de segurança ou integridade | specs 001 §6.9 e 010 (login falho, acesso negado, falha de credencial, hash divergente) | Teams + e-mail para a **equipe ClearAI** | imediato, com agrupamento |
| Falha de processamento | Princípio 5 (specs 002, 004, 005): texto não extraível, classificação ou diagnóstico pendente | Teams + e-mail para o fiscal | imediato, com agrupamento |
| Falha de infraestrutura de processamento | IA indisponível, fila atrasada, processo parado (planos 001 e 002) | Teams + e-mail para o fiscal **e a equipe ClearAI** | imediato, com agrupamento |
| Lembrete de ação | D-3 do prazo (spec 006) | Teams + e-mail | 1× por ação |

### 5.2 Conteúdo
- Em pt-BR; título, fonte, relevância e motivo, vigência, link para o item no painel.
- Alerta imediato de item `alta` sai assim que a relevância é decidida; se o diagnóstico ficar
  pronto depois, é enviado um complemento (ver D009-03).
- **Nunca** contém dados de clientes ou fornecedores individuais.
- Item complementar `alta` chega marcado "sinal de mercado — ato oficial ainda não localizado";
  proposição da Câmara ou do Senado chega marcada "proposição legislativa — ainda não é norma".
- Alerta operacional para a equipe ClearAI: na falha de coleta, fonte, URL, tipo de falha,
  número de tentativas, data e hora da falha e do último sucesso; no evento de segurança, tipo,
  data e hora, usuária ou conta envolvida e origem. **Nunca** contém texto de norma, diagnóstico
  ou dado de cliente/fornecedor. Como o acesso aos dados é restrito ao Fiscal, a mensagem traz
  tudo o que é preciso para agir, sem depender de link para o painel.

### 5.3 Destinatários
- Duas listas fechadas e configuráveis: **fiscal** (alertas de conteúdo e falhas de coleta) e
  **equipe ClearAI** (só alertas operacionais). Endereço fora da lista permitida de cada uma é
  recusado (ALR-01, ALR-02).
- Destino da equipe ClearAI: e-mail e canal do Teams da equipe (D009-07).
- Teams via Workflows (Power Automate) ou bot (D009-01): os conectores e webhooks de entrada do
  Office 365 foram retirados em maio/2026. E-mail via SMTP corporativo ou Microsoft Graph (D009-04).

### 5.4 Confiabilidade
- Cada envio é registrado (tipo, canal, destinatário, horário, sucesso/falha).
- Falha de envio → nova tentativa; persistindo, tenta o outro canal e marca o alerta como falho no
  painel (Princípio 5). Nunca só um log.
- Deduplicação: o mesmo item não gera dois alertas imediatos.
- Agrupamento de falhas: a mesma fonte falhando várias vezes gera um alerta, não um por tentativa,
  até voltar a funcionar (e então um aviso de "normalizada"). Fiscal e equipe ClearAI recebem a
  mesma sequência: um alerta de falha e um aviso de normalização.

## 6. Critérios de aceite

**CA009-01 — Alta imediato** (RF34, RN21)
Dado um item que recebe relevância `alta`,
Quando a decisão for gravada,
Então em até 15 minutos (RF34) as administradoras recebem Teams e e-mail com link para o item.

**CA009-02 — Média no resumo diário** (RN21)
Dado três itens `media` no dia,
Quando o horário do resumo diário chegar,
Então um único resumo é enviado com os três, e nenhum alerta imediato foi enviado para eles.

**CA009-03 — Semanal** (RF35)
Dado uma segunda-feira,
Quando forem 09h00 em São Paulo,
Então o resumo semanal já foi entregue.

**CA009-04 — Só fiscal** (ALR-01)
Dado uma tentativa de configurar `diretoria@clearit.com.br` como destinatário,
Quando salvar,
Então é recusada por não pertencer à lista permitida.

**CA009-05 — Falha de envio** (Princípio 5)
Dado o webhook do Teams fora do ar,
Quando um alerta for enviado,
Então há nova tentativa, o e-mail é enviado, e o painel mostra "falha no envio pelo Teams".

**CA009-06 — Sem dados individuais** (Princípio 4)
Dado qualquer alerta gerado,
Quando um teste inspecionar o conteúdo,
Então não há CNPJ ou razão social das tabelas de referência.

**CA009-07 — Agrupamento de falhas** (Princípio 5)
Dado uma fonte falhando em 4 coletas seguidas,
Quando os alertas forem avaliados,
Então só um alerta de falha é enviado, e um aviso de normalização quando a fonte voltar.

**CA009-08 — Sem duplicidade**
Dado um item `alta` já alertado,
Quando ele ganhar uma nova ocorrência de outra fonte,
Então não é enviado novo alerta imediato.

**CA009-09 — Segredos**
Dado o webhook e as credenciais de e-mail,
Quando o sistema iniciar,
Então eles são lidos de variáveis de ambiente/cofre e nunca aparecem em log.

**CA009-10 — Falha de coleta vai à equipe ClearAI** (ALR-02, RNF02)
Dado uma fonte com falha de parser,
Quando o alerta for enviado,
Então o fiscal e a equipe ClearAI recebem; o alerta da equipe traz fonte, URL, tipo de falha, tentativas e último sucesso, sem texto de norma.

**CA009-11 — Equipe ClearAI não recebe conteúdo** (ALR-01, ALR-02)
Dado um item de relevância `alta` e uma falha de extração de PDF (spec 002),
Quando os alertas forem enviados,
Então só o time fiscal recebe ambos; a equipe ClearAI não recebe nenhum dos dois.

**CA009-12 — Lista da equipe ClearAI restrita** (ALR-02)
Dado uma tentativa de incluir `diretoria@clearit.com.br` na lista da equipe ClearAI,
Quando salvar,
Então é recusada por não pertencer à lista permitida da equipe ClearAI.

**CA009-13 — Evento de segurança** (ALR-02)
Dado cinco tentativas de login negadas para a mesma conta em 10 minutos,
Quando os alertas forem avaliados,
Então a equipe ClearAI recebe um único alerta com tipo, conta, origem e horário; o time fiscal não recebe.

## 7. Fora do escopo

- Alertas de conteúdo para a equipe ClearAI; qualquer alerta para TI interna, SOC, diretoria ou fornecedores.
- SMS, WhatsApp ou push de celular.
- Relatório mensal para a diretoria.
- Preferências de alerta por usuária (ex.: silenciar um tema).

## 8. Dúvidas em aberto

- **D009-01** `[PRECISA ESCLARECER]` Teams: webhook de um canal do time fiscal ou mensagem direta para cada uma? Webhooks de entrada do Office 365 estão sendo descontinuados; o caminho suportado é Workflows (Power Automate) ou bot — qual está disponível no tenant da ClearIT? — *Atualização (plano 009): os conectores do Office 365 foram retirados de 18 a 22/05/2026 (aviso MC1181996). Restam Workflows ou bot; mensagem direta a uma pessoa só pelo bot. Confirmar com o administrador do Microsoft 365.*
- **D009-02** `[PRECISA ESCLARECER]` Horário do resumo diário (sugestão: 17h de São Paulo)? Inclui fins de semana?
- **D009-03** `[PRECISA ESCLARECER]` O alerta imediato de `alta` deve esperar o diagnóstico (até 1 h) ou sair já e mandar o diagnóstico depois?
- **D009-04** `[PRECISA ESCLARECER]` E-mail: SMTP corporativo ou Microsoft Graph? Remetente? — *Atualização (plano 009): o SMTP AUTH com autenticação básica no Exchange Online fica desativado por padrão no fim de 12/2026 (aviso MC786329); isso pesa a favor do Graph. Confirmar com o administrador do Microsoft 365.*
- **D009-05** ✅ **Resolvida** (documento v1.0): RF34 define até 15 minutos para o alerta de relevância alta. CA009-01 atualizado.
- **D009-06** `[PRECISA ESCLARECER]` Lembretes de ação para responsável fora do time fiscal (ver D006-01).
- **D009-07** `[PRECISA ESCLARECER]` Qual o e-mail e o canal do Teams da equipe ClearAI para os alertas operacionais? A equipe recebe também fora do horário comercial (RNF01: 8h às 20h, dias úteis)?
- **D009-08** `[PRECISA ESCLARECER]` Qual conta é dona dos fluxos do Workflows (Power Automate)? Se a pessoa sair da empresa, o fluxo para.
- **D009-09** `[PRECISA ESCLARECER]` Itens da linha de base ficam fora dos resumos diário e semanal? Proposta: sim, aparecem só como contagem.
- **D009-10** `[PRECISA ESCLARECER]` A RN21 manda a relevância `baixa` no resumo semanal; a spec não menciona. Incluir? Proposta: sim, como contagem com link.
- **D009-11** `[PRECISA ESCLARECER]` Há limite de alertas imediatos em rajada (ex.: 02/12/2026, quando tudo que vigora em 01/01/2027 sobe para `alta`)? Proposta: acima de 10 em 15 min, vira um aviso agrupado.
