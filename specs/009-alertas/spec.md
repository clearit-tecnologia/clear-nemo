# Spec 009 — Alertas

Status: **aprovada em 15/12/2026** (Kaike) · Prazo: até 23/12/2026 (fase 1) · Revisada em 30/11/2026 e atualizada em 09/12 e 15/12/2026 (ver §9; plano revisado em 09/12/2026) · Integração real com Teams e e-mail **em standby** (Kaike, 09/12/2026): aguarda validar como a coleta (scraping) vai chegar · Requisitos: RF34, RF35, RN21, RNF02, ALR-01, ALR-02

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
| RF34 | Alertas por Teams e e-mail; relevância alta entregue em até 15 min. **Desvio registrado:** o documento v1.0 põe o RF34 como prioridade Alta (MVP, fase 1), mas a ligação real com Teams e e-mail está em standby por decisão do Kaike (09/12 e 15/12/2026); até lá, os alertas ficam no painel e em arquivo `.eml`. Em 15/12/2026 o Kaike confirmou que basta o registro deste desvio. |
| RF35 | Resumo semanal para o fiscal, toda segunda-feira até 9h. |
| RN21 | Cadência por relevância: alta imediata, média em resumo diário. O documento também inclui o responsável da área e manda a baixa no resumo semanal; no MVP só o fiscal recebe (ALR-01). |
| ALR-01 | Alertas de conteúdo (normas, diagnósticos, resumos, lembretes) restritos ao time fiscal. |
| ALR-02 | A equipe ClearAI recebe só os alertas operacionais: falhas de coleta (regras do scraper, seção 4 do documento), falhas de infraestrutura de processamento (IA indisponível, fila atrasada, processo parado) e eventos de segurança e integridade (decisão de 29/10/2026). |
| RNF02 | Fonte sem **tentativa de coleta bem-sucedida** há mais de 24 h alerta a equipe ClearAI e o fiscal (spec 001 §6.8 e D001-16). A falha isolada de uma execução só é registrada e aparece no painel, sem alerta. O documento diz "TI"; pela ata, o papel é da equipe ClearAI. |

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
| Resumo diário | itens `media` do dia + diagnósticos aguardando revisão | Teams + e-mail | dias úteis, 17h (São Paulo) (D009-02) |
| Resumo semanal | novidades, prioridades, vigências próximas, ações vencendo/atrasadas, falhas; inclui o que aconteceu no fim de semana, que não tem resumo diário (D009-02) | Teams + e-mail | segunda-feira, entregue até 09h00 (São Paulo) |
| Falha de coleta | fonte sem tentativa de coleta bem-sucedida há mais de 24 h (RNF02, spec 001 §6.8 e D001-16), incluindo a quebra silenciosa (página que passa a vir sem itens ou com muito menos que o habitual). A falha isolada de uma execução **não** gera alerta: é registrada e a fonte aparece `com_falha` no painel (spec 008) | Teams + e-mail para o fiscal **e a equipe ClearAI** | imediato, com agrupamento |
| Silêncio da fonte | fonte sem item novo além do limite proporcional à frequência de publicação (D001-16, indicador 2). Não é falha de coleta | fiscal: no resumo diário; equipe ClearAI: aviso operacional, dentro do horário da equipe (D009-12, decisão técnica de 09/12/2026, sem consulta ao fiscal) | fiscal: resumo diário; equipe ClearAI: um aviso por episódio, até chegar item novo |
| Evento de segurança ou integridade | specs 001 §6.9 e 010 (login falho, acesso negado, falha de credencial, hash divergente, bloqueio de fonte pela D001-17) | Teams + e-mail para a **equipe ClearAI** (bloqueio de fonte: ver D009-12) | imediato, com agrupamento |
| Falha de processamento | Princípio 5 (specs 002, 004, 005): texto não extraível, classificação ou diagnóstico pendente, diff de NT que falhou | Teams + e-mail para o fiscal | imediato, com agrupamento |
| Falha de infraestrutura de processamento | IA indisponível, fila atrasada, processo parado (planos 001 e 002) | Teams + e-mail para o fiscal **e a equipe ClearAI** | imediato, com agrupamento |
| Fila de diagnóstico atrasando | a estimativa da fila de diagnóstico indica que algum item vai passar de 1 h, antes do `diagnostico.atrasado` (D005-01) | e-mail para a **equipe ClearAI**; o atraso também aparece no cartão de pendências do dashboard (D008-07) | aviso, com agrupamento até a fila normalizar; dentro do horário da equipe (C4) |
| Diagnóstico substituto | pré-diagnóstico novo que substitui outro aprovado ou ajustado (spec 006 §5.1, D006-28; campo `substitui_diagnostico_id`) | fiscal: no resumo diário, com o selo "substitui diagnóstico anterior" e o link para revisar (decisão técnica de 15/12/2026, sem consulta ao fiscal) | resumo diário |
| Lembrete de ação | D-3 do prazo (spec 006), à administradora responsável pela ação | Caixa de entrada da aplicação | 1× por ação e prazo |
| Escalonamento de ação | Ação aberta com mais de 5 dias úteis completos de atraso; fins de semana e feriados não contam (decisão MVP D006-03) | Caixa de entrada da aplicação, sempre para Bianca e Katiane, com a responsável atual no aviso (D006-16); sem responsável ativo, o aviso diz "Alguém precisa pegar essa atividade" | 1× por ação, vencimento e destinatária; e-mail fica para fase posterior |
| Resumo da linha de base | fim da primeira coleta completa de cada fonte: itens da linha de base com relevância `alta` publicados nos últimos 30 dias (D001-14, ajuste A; janela e corte parametrizáveis) | Teams + e-mail para o fiscal | 1× por fonte |

### 5.2 Conteúdo
- Em pt-BR; título, fonte, relevância e motivo, vigência, link para o item no painel.
- Alerta imediato de item `alta` sai assim que a relevância é decidida; se o diagnóstico ficar
  pronto depois, é enviado um complemento com o **texto do pré-diagnóstico**, marcado "aguardando
  revisão — não é conclusão", e o link para revisar no painel. Vai na mesma conversa do Teams e no
  mesmo assunto do e-mail (D009-03, C3 resolvido em 09/12/2026).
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
- O escalonamento de ações da 006 é um fluxo separado da matriz de alertas por relevância: o
  aviso vai sempre para as duas administradoras, Bianca e Katiane, com a responsável atual (D006-16).
  Se não houver responsável ativa, o aviso traz o texto de atribuição acordado.
  Essa notificação não é enviada por e-mail no MVP.
- E-mail de alerta (a equipe vai criar; endereço a informar): recebe os alertas operacionais da equipe
  ClearAI (D009-07) e é o **remetente de todos os alertas**, do fiscal e da equipe (D009-04). Enviar
  por ele não muda as listas: o fiscal segue recebendo só o que é dele, e a equipe ClearAI só os
  operacionais (Princípio 10).
- Teams via Workflows (Power Automate) ou bot (D009-01): os conectores e webhooks de entrada do
  Office 365 foram retirados em maio/2026. E-mail pelo Microsoft Graph, com certificado (C5, D009-04); o SMTP foi descartado.

### 5.4 Confiabilidade
- Cada envio é registrado (tipo, canal, destinatário, horário, sucesso/falha).
- Falha de envio → nova tentativa; persistindo, tenta o outro canal e marca o alerta como falho no
  painel (Princípio 5). Nunca só um log.
- Deduplicação: o mesmo item não gera dois alertas imediatos.
- Agrupamento de falhas: uma fonte que passou de 24 h sem sucesso gera um único alerta por
  episódio, e não um por execução, até voltar a funcionar (e então um aviso de "normalizada").
  Fiscal e equipe ClearAI recebem a mesma sequência: um alerta de falha e um aviso de normalização.
- Itens da linha de base (D001-14) não geram alerta imediato, nem quando somem e voltam à
  listagem. Alteração posterior de um item da linha de base segue as regras normais de alerta.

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

**CA009-07 — Falha de coleta: alerta só depois de 24 h, uma vez por episódio** (Princípio 5, RNF02, D001-16)
Dado uma fonte cujas execuções falham seguidamente (cerca de 4 execuções, com coleta a cada 6 h),
Quando passarem 24 h sem nenhuma tentativa bem-sucedida,
Então um único alerta de falha é enviado, nenhum alerta foi enviado pelas falhas anteriores (que
aparecem no painel como `com_falha`), e um aviso de normalização sai quando a fonte voltar.

**CA009-08 — Sem duplicidade**
Dado um item `alta` já alertado,
Quando ele ganhar uma nova ocorrência de outra fonte,
Então não é enviado novo alerta imediato.

**CA009-09 — Segredos**
Dado o webhook e as credenciais de e-mail,
Quando o sistema iniciar,
Então eles são lidos de variáveis de ambiente/cofre e nunca aparecem em log.

**CA009-10 — Falha de coleta vai à equipe ClearAI** (ALR-02, RNF02)
Dado uma fonte com falha de parser que persiste por mais de 24 h sem tentativa bem-sucedida,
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

**CA009-14 — Resumo da linha de base** (D001-14)
Dado a primeira coleta completa de uma fonte com 200 itens de linha de base, dos quais 2 têm
relevância `alta` e foram publicados nos últimos 30 dias e 1 tem relevância `alta` e foi publicado há 90 dias,
Quando a linha de base for concluída,
Então o fiscal recebe um único resumo com os 2 itens recentes, e nenhum alerta imediato é enviado
para os itens da linha de base.

**CA009-15 — Complemento com o pré-diagnóstico** (D009-03, Princípio 3)
Dado um alerta imediato de item `alta` já enviado e o pré-diagnóstico desse item pronto depois,
Quando o complemento for enviado,
Então ele traz o texto do pré-diagnóstico marcado "aguardando revisão — não é conclusão" e o link para revisar,
chega na mesma conversa do Teams e no mesmo assunto do e-mail, e vai só à lista do fiscal.

**CA009-16 — Escalonamento de ação na caixa de entrada** (D006-03, RN23)
Dada uma ação aberta com mais de 5 dias úteis completos de atraso,
Quando a rotina de alertas for executada,
Então um aviso persistente é criado na caixa de entrada de Bianca e de Katiane (um por destinatária, cada uma vê só o seu), uma única vez por ação, vencimento e destinatária, no 6º dia útil após o prazo (D006-16, D006-19); fins de semana e feriados não contam.
Se não houver administradora responsável ativa, o aviso diz "Alguém precisa pegar essa atividade". Falhas de processamento mantêm o aviso pendente e são reprocessadas sem duplicá-lo; e-mail não é enviado no MVP.

## 7. Fora do escopo

- Alertas de conteúdo para a equipe ClearAI; qualquer alerta para TI interna, SOC, diretoria ou fornecedores.
- SMS, WhatsApp ou push de celular.
- Relatório mensal para a diretoria.
- Preferências de alerta por usuária (ex.: silenciar um tema).

## 8. Dúvidas em aberto

- **D009-01** `[PROPOSTA — PRÓXIMA ENTREGA]` *(integração real com Teams e e-mail fica para a próxima entrega, Kaike 15/12/2026; não bloqueia esta aprovação)* Teams: webhook de um canal do time fiscal ou mensagem direta para cada uma? Webhooks de entrada do Office 365 estão sendo descontinuados; o caminho suportado é Workflows (Power Automate) ou bot — qual está disponível no tenant da ClearIT? — *Atualização (plano 009): os conectores do Office 365 foram retirados de 18 a 22/05/2026 (aviso MC1181996). Restam Workflows ou bot; mensagem direta a uma pessoa só pelo bot. Confirmar com o administrador do Microsoft 365.*

  **Resposta proposta:** no MVP, publicar em um **canal do time fiscal via Workflows (Power Automate)**. É o caminho mais simples, não exige registrar um bot e atende ao time pequeno (Bianca e Katiane). Mensagem direta para cada pessoa fica para versão futura, se houver necessidade, porque exige bot.
  **Confirmar com o administrador do M365:** se o Workflows está liberado no tenant e qual canal será usado.

- **D009-02** `[RESPONDIDA]` Horário do resumo diário (sugestão: 17h de São Paulo)? Inclui fins de semana?

  **Resposta:** 17h no horário de São Paulo (America/Sao_Paulo), só em dias úteis. O horário do resumo fica configurável.

  **Decisão de 08/12/2026 (fim de semana):** o que acontecer no fim de semana entra no **resumo semanal de segunda-feira** (entregue até as 9h), e não num resumo extra às 8h. Na segunda-feira saem, portanto, o semanal (até 9h) e o diário (17h, só com o que aconteceu na segunda). Substitui a proposta anterior de um resumo extra às 8h, que mandaria duas mensagens com menos de uma hora de diferença. Decisão técnica, sem consulta ao fiscal (orientação do Kaike: só levar ao fiscal o que for necessariamente decisão do fiscal).

  **Decisão de 30/11/2026:** fuso de São Paulo, como no resto do sistema (constituição, Princípio 9). A proposta de usar Manaus foi descartada.

  ✅ Conflito C1 (§9.3) resolvido em 30/11/2026: São Paulo.

- **D009-03** `[RESPONDIDA]` O alerta imediato de `alta` deve esperar o diagnóstico (até 1 h) ou sair já e mandar o diagnóstico depois?

  **Resposta proposta:** sair já. Esperar o diagnóstico descumpriria a RF34 (até 15 minutos). O alerta sai com título, fonte, link e motivo da relevância. Quando o diagnóstico ficar pronto, é enviado como continuação da mesma mensagem: resposta na mesma conversa do Teams e mesmo assunto no e-mail.

  ✅ **Resposta do Kaike de 09/12/2026:** reabrir o C3 e seguir a forma proposta: o complemento leva o texto do pré-diagnóstico, marcado "aguardando revisão — não é conclusão", e vai na mesma conversa do Teams. Ver §9.3, C3.

- **D009-04** `[PROPOSTA — PRÓXIMA ENTREGA]` *(integração real com Teams e e-mail fica para a próxima entrega, Kaike 15/12/2026; não bloqueia esta aprovação)* E-mail: SMTP corporativo ou Microsoft Graph? Remetente? — *Atualização (plano 009): o SMTP AUTH com autenticação básica no Exchange Online fica desativado por padrão no fim de 12/2026 (aviso MC786329); isso pesa a favor do Graph. Confirmar com o administrador do Microsoft 365.*

  **Resposta proposta:** Microsoft Graph. O SMTP com autenticação básica deixa de funcionar daqui a cerca de um mês, antes mesmo de o sistema entrar em produção.
  - **Remetente:** caixa compartilhada dedicada (sugestão: `painelfiscal@clearit.com.br`), e não uma caixa pessoal.
  - **Permissão:** aplicativo registrado no Entra ID com permissão de envio restrita a essa caixa, sem acesso às demais.

  **Confirmar com o administrador do M365:** criação da caixa, registro do aplicativo e restrição de acesso.

  🟡 **Resposta do Kaike de 09/12/2026:** o remetente é o **e-mail de alerta** que a equipe vai criar (substitui a sugestão `painelfiscal@`); ele envia todos os alertas. Segue para o ADM do M365: registro do aplicativo com envio restrito a essa caixa.

  ⚠️ **Efeito no plano** (revisão de 30/11/2026): ver §9.3, C5.

- **D009-05** ✅ **Resolvida** (documento v1.0): RF34 define até 15 minutos para o alerta de relevância alta. CA009-01 atualizado.

- **D009-06** ✅ **Resolvida** — Lembretes e escalonamentos de ação (ver D006-01 e D006-03).

  **Decisão:** ações são alocadas exclusivamente entre Bianca e Katiane; a administradora alocada recebe o lembrete D-3; o escalonamento vai para as duas (D006-16, 15/12/2026). Não há destinatários de outras áreas no MVP. O escalonamento usa a caixa de entrada da aplicação; e-mail fica para fase posterior. Sem responsável ativo, ambas recebem "Alguém precisa pegar essa atividade".

- **D009-07** `[RESPONDIDA]` Qual o e-mail e o canal do Teams da equipe ClearAI para os alertas operacionais? A equipe recebe também fora do horário comercial (RNF01: 8h às 20h, dias úteis)?

  **Resposta proposta:**
  - **Destino:** um grupo de e-mail e um canal do Teams da equipe ClearAI, nunca endereços pessoais, para não depender de uma pessoa. A equipe informa os endereços.
  - **Fora do horário:** os alertas operacionais (falha de coleta, bloqueio, fila parada) acumulam e saem às 8h do próximo dia útil. Exceção: sistema totalmente fora do ar, que alerta a qualquer hora e somente para a equipe de desenvolvimento.

  ⚠️ **Pontos a fechar** (revisão de 30/11/2026): ver §9.3, C4.

  **Observação** Essa depende de conversa com o ADM do M365

  🟡 **Resposta do Kaike de 09/12/2026:** a equipe vai criar um **e-mail de alerta** para os alertas operacionais, e esse mesmo e-mail é o **remetente de todos os alertas** ("inclusive vai para os outros", esclarecido no mesmo dia). Falta: o endereço; se haverá canal do Teams da equipe; e a confirmação da retenção até as 8h, que segue presumida.

  🟡 **Resposta do Kaike de 15/12/2026:** o endereço do e-mail de alerta, o canal do Teams da equipe e a confirmação da retenção até as 8h ficam para a próxima entrega. Segue presumido (`c4-horario-clearai`, `m365-clearai`).

- **D009-08** `[PROPOSTA — PRÓXIMA ENTREGA]` *(integração real com Teams e e-mail fica para a próxima entrega, Kaike 15/12/2026; não bloqueia esta aprovação)* Qual conta é dona dos fluxos do Workflows (Power Automate)? Se a pessoa sair da empresa, o fluxo para.

  **Resposta proposta:** uma conta de serviço dedicada, não pessoal, com a licença necessária, tendo como coproprietárias as administradoras do sistema e um integrante da equipe ClearAI. As credenciais e a lista de fluxos ficam documentadas.

- **D009-09** `[RESPONDIDA]` Itens da linha de base ficam fora dos resumos diário e semanal? Proposta: sim, aparecem só como contagem.

  **Resposta proposta:** sim, seguir a proposta. A exceção é o resumo único da linha de base, enviado uma vez ao final da primeira coleta (D001-14).

- **D009-10** `[RESPONDIDA]` A RN21 manda a relevância `baixa` no resumo semanal; a spec não menciona. Incluir? Proposta: sim, como contagem com link.

  **Resposta proposta:** sim, seguir a proposta. Incluir na spec 009 a contagem de itens `baixa` da semana no resumo semanal, com link para a lista.

- **D009-11** `[RESPONDIDA]` Há limite de alertas imediatos em rajada (ex.: 02/12/2026, quando tudo que vigora em 01/01/2027 sobe para `alta`)? Proposta: acima de 10 em 15 min, vira um aviso agrupado.

  **Resposta proposta:** sim, seguir a proposta, detalhando:
  - Os 10 primeiros alertas da janela de 15 minutos saem individualmente; o excedente sai em um único aviso agrupado ao fim da janela, com a lista completa.
  - Itens da trilha Zona Franca sempre saem individualmente, mesmo em rajada.
  - Cada item continua registrado individualmente no sistema; o agrupamento afeta só a notificação.
  - Coerente com a recomendação de agrupamento da D004-13.

  ⚠️ **Divergência com a D004-13 e com o plano 009** (revisão de 30/11/2026): ver §9.3, C2.

- **D009-12** `[RESPONDIDA]` (revisão de 30/11/2026) A D001-16 manda o aviso de **silêncio da fonte** "ao responsável pela fonte", e a D001-17 manda avisar sobre **bloqueio de fonte** "TI/segurança e o responsável pela fonte". Quem é o responsável pela fonte? Nenhuma spec define esse papel, e o Princípio 10 só tem duas listas (fiscal e equipe ClearAI).
  - Silêncio pode ser normal (fonte sem publicação) ou indicar mudança de layout. É sinal de conteúdo para o fiscal ou sinal técnico para a equipe ClearAI?
  - Bloqueio é evento de segurança, que esta spec manda **só** à equipe ClearAI. O fiscal também precisa saber que uma fonte parou de ser coletada?

  **Proposta da revisão:** silêncio → fiscal e equipe ClearAI, no resumo diário (não imediato), porque não exige ação urgente. Bloqueio → equipe ClearAI imediato, com tipo e URL; o fiscal vê a fonte suspensa no painel (saúde da coleta, spec 008) e recebe a informação no resumo diário, sem detalhes de segurança.

  **Decisão técnica de 09/12/2026, sem consulta ao fiscal:** bloqueio como na proposta. Silêncio: o fiscal no resumo diário; a equipe ClearAI, que não tem resumo diário, recebe um aviso operacional por episódio (até chegar item novo), dentro do horário da equipe (C4). Aplicada no §5.1 e no plano 009 (§6.1).

- **D009-13** `[RESPONDIDA]` (revisão de 30/11/2026) A spec 003 já está implementada e publica eventos que esta spec não prevê: `perfil.nova_versao`, `mapa.status_alterado`, `mapa.sugestao_registrada`, `mapa.sugestao_decidida`, `referencia.carga_recebida` e `referencia.carga_decidida`. Algum deles gera alerta?

  **Proposta da revisão:** sugestão de status do Mapa de Benefícios aguardando decisão e carga de referência aguardando aprovação entram no resumo diário do fiscal (são decisões pendentes da administradora). Os demais ficam só na auditoria e no painel, sem alerta. O plano 009 precisa de uma regra explícita para cada evento (o teste de contrato do plano falha se algum tipo ficar sem rota).

## 9. Revisão de 30/11/2026

Revisão da spec contra as decisões da spec 001 (já implementadas no código) e as respostas propostas
em 30/11/2026 nas specs 004, 005, 006, 008 e 010. Só entrou no corpo da spec (§3, §5 e §6) o que
já está decidido. O que ainda é proposta fica registrado em §9.2 e entra no corpo quando for confirmado.

### 9.1 Aplicado no corpo da spec

| Origem | Situação | O que mudou nesta spec |
| --- | --- | --- |
| D001-16 (regra das 24 h) | Respondida e implementada (`coleta.sem_sucesso_24h`) | A falha isolada de uma execução só é registrada e aparece no painel; o alerta de falha de coleta sai depois de 24 h sem tentativa bem-sucedida, uma vez por episódio (§3 RNF02, §5.1, §5.4, CA009-07, CA009-10). Novo tipo "Silêncio da fonte" (§5.1), com destinatário em aberto (D009-12) |
| D001-17 (bloqueio de fonte) | Respondida e implementada | Bloqueio entra como evento de segurança (§5.1); quem mais recebe fica em aberto (D009-12) |
| D001-14 (linha de base, ajuste A) | Respondida e implementada (`coleta.linha_de_base_concluida`) | Novo tipo "Resumo da linha de base" (§5.1), regra de reaparecimento e alteração (§5.4) e CA009-14 |
| Spec 002 | Implementada (`classificacao.diff_nt_falhou`) | Diff de NT que falhou entra como falha de processamento (§5.1) |
| Spec 003 | Implementada (eventos `perfil.*`, `mapa.*`, `referencia.*`) | Nova dúvida D009-13 |
| D006-01 e D006-03 | Decisões do MVP aplicadas na spec 006 | Lembrete D-3 para a administradora alocada e escalonamento na caixa de entrada para as duas (D006-16); após mais de 5 dias úteis completos de atraso, sem contar fins de semana e feriados, com fallback para ambas se não houver responsável ativo (§5.1). E-mail fica para fase posterior. |
| D009-12 (09/12/2026) | Decisão técnica, sem consulta ao fiscal | Silêncio da fonte: fiscal no resumo diário; equipe ClearAI com aviso operacional por episódio (§5.1) |
| D005-01 (resolvida em 09/12/2026) | Respondida na spec 005 | Novo tipo "Fila de diagnóstico atrasando" à equipe ClearAI (§5.1). Depende de um evento novo da 005 (plano 009 §6.2) |
| D010-07, D010-08 e D010-13 (15/12/2026) | Respondidas na spec 010 | Links do fiscal só abrem na VPN, o que reforça o Workflows em vez do bot (D009-01). Com a atribuição obrigatória ("Sim"), o CA009-13 cobre só contas com papel recusadas pelo próprio painel; tentativas barradas no Entra ID ficam fora do MVP. Verificação de integridade às 03:00 de São Paulo, sem tipo de alerta novo |
| Respostas do Kaike (15/12/2026) | Respondidas | Datas de semana prevista eram da demo e saíram. Os alertas de segurança e de observabilidade vão ao time de IA (equipe ClearAI), como já previsto; as dependências com a 005 e a 010 (§6.2 do plano) se combinam com esse time. E-mail de alerta, Teams da equipe e horário das 8h ficam para a próxima entrega. Novo tipo "Diagnóstico substituto" no resumo diário (§5.1) |

### 9.2 Impacto de propostas de outras specs (aplicar quando confirmadas)

| Proposta | O que muda nesta spec se for confirmada |
| --- | --- |
| D010-10 (certificado no login) | Novo alerta operacional à equipe ClearAI 30 dias antes do vencimento do certificado do aplicativo |

### 9.3 Conflitos a resolver antes da aprovação

- **C1 — Fuso horário.** ✅ **Resolvido em 30/11/2026: São Paulo**, sem emenda à constituição. Histórico: a D009-02 (e, por consequência, a D010-13) propunha America/Manaus. A
  constituição v1.2 (Princípio 9, decisão de 25/11/2026) fixou **America/Sao_Paulo** para a
  interface e para as janelas de agendamento. Pela constituição, o princípio prevalece e a spec se
  ajusta. Adotar Manaus exige emendar a constituição (v1.3), com aprovação da responsável pelo
  produto, e rever as specs 001 a 010, que foram ajustadas para São Paulo em 25/11. Até lá, os
  horários desta spec (resumo diário, semanal até 9h, lembretes) seguem em São Paulo.
> **Atualização de 07/12/2026.** C2 a C5 foram respondidos em 30/11/2026 e estão registrados no adendo
> do plano 009 ("Resoluções C2 a C5"). C4 e C5 seguem como **presumidos** no código
> (`c4-horario-clearai`, `m365-email`, `m365-teams`, `m365-clearai`) até a confirmação do ADM do M365
> e da equipe ClearAI. O texto original de cada conflito fica abaixo como histórico.
>
> **Atualização de 09/12/2026 (respostas do Kaike).** C3 reaberto e resolvido pela proposta de 07/12.
> E-mail de alerta a ser criado: destino da equipe ClearAI e remetente de todos os alertas. Integração real com Teams e e-mail em
> standby até validar como a coleta vai chegar.

- **C2 — Rajada de alertas.** ✅ **Resolvido em 30/11/2026** (adendo do plano 009): linha de base sem
  alerta → Zona Franca sempre individual → elevação diária agrupada por (dia, data de referência) →
  demais: janela de 15 min, 10 individuais + 1 agrupado. O limite de "10 por tipo por hora" foi descartado.
  Histórico: havia três regras diferentes:
  - D009-11: os 10 primeiros alertas de uma janela de 15 min saem individualmente, o excedente sai num aviso agrupado e a trilha Zona Franca sai sempre individual;
  - D004-13: agrupar num aviso só os itens elevados no mesmo dia pela mesma data de vigência;
  - plano 009: limite de 10 por tipo por hora.

  É preciso escolher uma regra. Sugestão: a da D009-11, com a da D004-13 para a elevação diária (que é previsível e cai toda de uma vez). Depois, alinhar o plano.
- **C3 — Continuação do alerta `alta` (D009-03).** ✅ **Reaberto e resolvido em 09/12/2026 (Kaike):**
  o complemento leva o texto do pré-diagnóstico, marcado "aguardando revisão — não é conclusão"
  (Princípio 3 preservado: não chega como conclusão), com link para revisar, e responde na mesma
  conversa do Teams e no mesmo assunto do e-mail (§5.2, CA009-15). Consequências:
  - **Teams:** responder na mesma conversa exige que o fluxo do Workflows devolva o identificador da
    mensagem (resposta síncrona) ou o uso de bot. Levar ao ADM do M365 junto com a D009-01. Enquanto
    isso não existir, o complemento vai como mensagem nova "continuação de".
  - **Código:** a demo implementa a resolução de 30/11 (sem o texto da IA; `regras.py` e `motor.py`,
    `_continuacao`). Ajustar na revisão do plano 009, junto com o adendo.
  Histórico — resolução anterior, de 30/11/2026 (adendo do plano
  009, já implementado): a continuação **não leva o conteúdo da IA**, só "Pré-diagnóstico pronto para
  revisão" e o link. No e-mail, vai no mesmo assunto (`In-Reply-To`); no Teams, vai como mensagem nova
  "continuação de". ⚠️ **Em 07/12/2026, o responsável pela spec propôs reabrir:** levar o conteúdo e
  responder na mesma conversa do Teams. Aceito pelo Kaike em 09/12/2026. Histórico da discussão:
  - Responder "na mesma conversa do Teams" não funciona com o Workflows como o plano 009 prevê (gatilho HTTP que responde 202, sem o identificador da mensagem). Exige que o fluxo devolva esse identificador (resposta síncrona) ou o bot. O "mesmo assunto no e-mail" funciona com qualquer canal.
  - A proposta diz "o diagnóstico é enviado". O plano 009 supõe só o aviso "pré-diagnóstico pronto para revisão", com link e sem o conteúdo da IA, porque diagnóstico não revisado não pode chegar como conclusão (Princípio 3). Definir se o conteúdo vai no alerta.
- **C4 — Horário silencioso da equipe ClearAI (D009-07).** 🟡 **Atualização de 09/12/2026 (Kaike):** o
  destino será um e-mail de alerta criado pela equipe, que também é o **remetente de todos os
  alertas** (D009-04). Não recebe alertas de conteúdo: sem conflito com o ALR-02 e o Princípio 10.
  A retenção até as 8h segue presumida. **Resolvido como presumido em 30/11/2026**
  (`c4-horario-clearai`): o alerta é gravado na hora; a entrega dos operacionais da equipe ClearAI fica
  retida até as 8h do próximo dia útil; eventos de segurança saem sempre na hora; "sistema fora do ar"
  (despachante parado ou banco fora) alerta a qualquer hora, só à equipe de desenvolvimento.
  Aguarda confirmação. Histórico:
  - Definir o que é "sistema totalmente fora do ar": despachante parado, vigia parado, banco fora, todos os processos?
  - Definir se eventos de **segurança** (credencial, integridade, login negado) também esperam as 8h. Sugestão: segurança sai sempre imediato.
  - O fiscal continua recebendo na hora as falhas que também vão a ele.
  - O plano 009 supõe envio 24×7 e precisa ser ajustado.
- **C5 — E-mail pelo Graph com certificado (D009-04 + D010-10).** 🟡 **Resolvido como presumido em
  30/11/2026** (`m365-email`): Graph é o canal principal, com certificado e registro de aplicativo
  separado do login; a tarefa do SMTP (T04) sai. Aguarda o ADM do M365. Hoje só existe o canal
  `arquivo` (gera `.eml`). Histórico: o plano 009 implementa SMTP
  primeiro e usa segredo de cliente no Graph. Se a D009-04 for confirmada, o Graph passa a ser o
  canal principal (a tarefa do SMTP perde prioridade), e pela D010-10 o aplicativo do e-mail deve
  usar certificado, com registro separado do login. O plano e as tarefas precisam ser revistos.
