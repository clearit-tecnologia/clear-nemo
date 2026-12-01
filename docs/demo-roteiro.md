# Roteiro da demo — Painel Tributário (01/12/2026, 15h, São Paulo)

Público: quem apresenta a demo. Código: commit `e3710b5`. Specs 003 a 010 em modo demonstração.

| Item | Valor |
|---|---|
| Endereço | `http://10.11.67.100:8000` (rede interna) |
| Cópia usada | `/home/clearit-fiscal/painel-demo` |
| Banco | `painel_demo` (PostgreSQL local), só dados fictícios |
| Contas | `admin.demo` (administradora) e `leitura.demo` (leitura) |
| Senhas | no arquivo privado `~/painel-demo-acesso.txt` (não copie para slides nem chat) |
| IA | simulada: respostas prontas (adaptador `fixo`), sem LLM |

## 1. Abertura (3 frases)

1. A Reforma Tributária publica atos novos toda semana, em muitas fontes, e a equipe fiscal não consegue ler tudo a tempo.
2. O Painel coleta as fontes oficiais, filtra o que afeta a ClearIT e prepara um pré-diagnóstico que a fiscal revisa e transforma em plano de ação.
3. Tudo com regra explícita, fonte citada e auditoria: a IA sugere, quem decide é a pessoa.

## 2. Preparação (30 min antes)

### 2.1 Variáveis para os comandos da CLI

Rode uma vez, no terminal do servidor da demo:

```bash
cd /home/clearit-fiscal/painel-demo
export PAINEL_AMBIENTE=demo
export PAINEL_BANCO_URL="postgresql://painel_app@/painel_demo?host=$HOME/.cache/painel-tributario/pg&port=54329"
export PAINEL_ARQUIVOS_DIR="$(grep '^PAINEL_ARQUIVOS_DIR=' env/web.env | cut -d= -f2- | tr -d "\"'")"
export PAINEL_CONTATO_UA=painel-demo   # exigida pela configuração; a demo não coleta nada
```

### 2.2 Checklist

| # | O que fazer | Comando | Resultado esperado |
|---|---|---|---|
| 1 | Conferir que o servidor responde | `curl -s http://10.11.67.100:8000/saude` | `{"estado":"ok"}` |
| 2 | Se a semente rodou em outro dia, aplicar as regras de prazo de hoje | `uv run painel relevancia reavaliar` | `Reavaliação de dd/mm/aaaa: ...` (idempotente) |
| 3 | Opcional, depois do item 2: gerar os alertas das novas elevações | `uv run painel demo semear` | `Etapa 003: ...` até `Etapa 009: ...` |
| 4 | Abrir o painel em duas janelas: uma normal (`admin.demo`) e uma anônima (`leitura.demo`) | navegador | Faixa "Ambiente de demonstração" no topo |
| 5 | Fazer um teste rápido no Chatbot (seção 3.9) | navegador | Resposta com citação |

> O motor de alertas só roda pela semente (etapa 009). Sem o item 3, uma elevação nova de hoje aparece no Feed, mas não em Alertas.

### 2.3 Reiniciar o servidor (só se precisar)

O script lê `env/web.env` sozinho, inicia o PostgreSQL local, aplica as migrações e sobe a web com `PAINEL_AMBIENTE=demo` e o login de teste.

```bash
cd /home/clearit-fiscal/painel-demo
pkill -f "painel web executar --host 10.11.67.100" || true   # para a instância atual
nohup scripts/demo-web.sh subir --host 10.11.67.100 --porta 8000 > ~/painel-demo-web.log 2>&1 &
sleep 10; curl -s http://10.11.67.100:8000/saude
```

### 2.4 Cuidados

- **Não aprove nem descarte diagnósticos no ensaio.** Só há 2 aguardando revisão, e a decisão é definitiva (D006-08). A semente não recria decisões.
- **Não conclua nem cancele ações no ensaio.** Concluída e cancelada são estados finais.
- **Não clique em "Auditoria"** (menu da administradora): a tela ainda está "em construção".
- Perguntas feitas no Chatbot ficam no histórico (é o comportamento real). Use as perguntas da seção 3.9.

## 3. Percurso, tela a tela

Tempo total sugerido: 35 a 40 min. Os ids de item abaixo são fixos (a semente usa ids determinísticos).

### 3.1 Login (`/entrar`)

- **Mostrar:** a tela "Login de teste da demonstração". Entrar com `admin.demo`.
- **Dizer:** "Na produção, o login é o da Microsoft (Entra ID) da ClearIT. Este login de teste só funciona nos ambientes de desenvolvimento e demo; em produção o sistema nem sobe com ele."

### 3.2 Dashboard (`/`)

- **Mostrar:**
  - Prioridades da semana: itens de relevância alta com prazo nos próximos 7 dias (ex.: Resolução CGIBS nº 47/2026, locação, vigência em 3 dias), diagnósticos aguardando revisão e ações do plano. A ação atrasada da NT vem primeiro.
  - Cartões por tema do Perfil Fiscal (gerados a partir do Perfil, não fixos).
  - Resumo dos feeds Governo e Mercado.
  - Pendências de processamento: o Ato Conjunto nº 50/2026, com vigência não identificada. Só administradoras veem.
  - Saúde da coleta.
- **Dizer:** "É a tela da segunda de manhã: o que vence nos próximos 7 dias e o que está atrasado vem primeiro. Não há valores em R$ nem gráficos: o painel não calcula tributo."
- **Atenção:** a saúde da coleta é real. A demo não coleta nada, então as fontes podem aparecer sem coleta recente. É esperado.

### 3.3 Feed (`/feed`)

| Caso | Onde | O que dizer |
|---|---|---|
| Alta da Zona Franca | Resolução CAS/Suframa nº 912/2026 | "Tudo que toca Zona Franca vira alta pela trilha própria, por regra, sem depender da IA." |
| Sinal de mercado | Aba "Mercado (complementar)": "Governo estuda crédito presumido de IBS na ZFM" | "Notícia não fundamenta nada. Vira alta com a marca 'buscar ato oficial': é um aviso para procurar o ato." |
| Prazo elevado na reavaliação diária | Ato Conjunto nº 7/2026 (notas de débito na locação) | "Ontem estava a 31 dias da vigência (média). Hoje está a 30: a reavaliação diária subiu para alta (RN22)." |
| Prazo vencido | Resolução CGIBS nº 38/2026 (apuração assistida) | "A data passou. A relevância não cai sozinha: fica alta com a marca 'prazo vencido' até a fiscal decidir." |
| Sugestão da IA que não muda a ordem | Ato Conjunto nº 31/2026 (combustíveis nas ALC) | "A regra diz alta (Zona Franca). A IA sugere atenção normal, porque é só combustível. A sugestão aparece em bloco separado e não muda a relevância nem a ordem." |
| Baixa recolhida | Bloco recolhido no fim do feed | "Itens de baixa relevância não somem: ficam recolhidos, a um clique." |
| Presumido | Resolução CGIBS nº 41/2026 e IN CGIBS nº 5/2026 | Mostrar o selo "Presumido · aguardando validação fiscal" (regra dos 365 dias, `fis-d004-12`). |

### 3.4 Detalhe do item (`/itens/<id>`)

Abrir o Ato Conjunto nº 7/2026: `/itens/f62b1df4-e647-5230-9593-bfdaa7d2dbfb`.

- **Mostrar:** avaliação de relevância, regras aplicadas, trechos citados pela IA, classificação e o **histórico da avaliação** (média na véspera → alta hoje, pela reavaliação diária).
- **Dizer:** "Cada decisão tem o motivo, a regra e o trecho da norma. Nada é caixa-preta."

### 3.5 Descartados (`/relevancia/descartados`)

- **Mostrar:** o bloco "Sinalização de prazo: aguardando decisão" com o Ato Conjunto nº 12/2026 (emissão por Simples Nacional e MEI). A regra de exclusão descartou o item, mas a vigência está a 20 dias: a RN22 sinaliza para uma pessoa confirmar. Depois, "Demais descartados" (combustíveis, portaria de atendimento, cashback).
- **Dizer:** "Descarte automático com prazo curto nunca é silencioso. A fiscal confirma ou reclassifica, com justificativa e auditoria."
- **Não** clique em confirmar ou reclassificar (é definitivo no banco da demo).

### 3.6 Diagnósticos (`/revisao`)

Estado dos 6 pré-diagnósticos da semente:

| Item | Estado | Para mostrar |
|---|---|---|
| Resolução CGIBS nº 41/2026 (split payment) | aguardando revisão | Selo "Baixa confiança (55%)". **Use para aprovar.** |
| Resolução CGIBS nº 38/2026 (apuração assistida) | aguardando revisão | Selo "Destaque: contrato ou licitação". Reserva. |
| NT 2025.002 v1.40 | aprovado | Fundamento, briefing para o fornecedor do sistema, ação RN19 |
| Ato Conjunto nº 7/2026 | ajustado pelo fiscal | Jurídico exigido pelo termo "reequilíbrio" |
| Resolução CAS/Suframa nº 912/2026 | aprovado | 1ª saída da IA descartada por conter R$ |
| Esclarecimento RFB nº 3/2026 | descartado | Descarte com justificativa |

Roteiro:
1. **Aprovar com justificativa** (split payment): abrir, ler o selo de baixa confiança, escrever a justificativa e aprovar. Dizer: "Sem justificativa, o sistema recusa. A decisão fica auditada."
2. **NT 2025.002:** mostrar o fundamento (trechos literais da NT), o **briefing** (o que mudou e campos afetados: cClassTrib e grupo IBS/CBS) e a ação "Regra (RN19)" no topo das ações. Dizer: "Toda NT com data de produção gera, por regra, a ação de acionar o fornecedor do sistema. Não depende da IA lembrar."
3. **Ato Conjunto nº 7/2026:** mostrar "Verificação por termos" com o termo `reequilíbrio`. Dizer: "A IA não marcou o jurídico, mas o contorno cita reequilíbrio de contrato. A regra por termo obriga a passar pelo jurídico."
4. **Resolução nº 912/2026:** abrir "Versão e metadados técnicos" e mostrar **Tentativas: 2**. Dizer: "A primeira resposta da IA estimava um ganho em R$. A validação descartou e pediu outra. O painel não aceita valor monetário vindo da IA."
5. Em todos: selos "Demo" e "Gerado com respostas prontas de demonstração (sem LLM)".

### 3.7 Plano de ação (`/acoes`)

- **Mostrar:**
  - A ordem pela regra (`ordem-v2`): atrasadas primeiro, depois as que vencem em até 2 dias, depois por faixa de prazo e menor esforço.
  - Ao lado, a **Sugestão da IA** sobre a ordem. Ela diverge num par: a regra põe "Revisar o cadastro de produtos" (esforço baixo, +10 dias) antes de "Testar a emissão em homologação" (esforço alto, +12 dias); a IA sugere o contrário. As duas aparecem lado a lado.
  - Ação RN19 atrasada há 3 dias úteis (situação "escalar").
  - Ação RN16 (jurídico) da locação, a fazer.
  - Ação concluída da Zona Franca com **evidência** (PDF fictício). Abrir para mostrar o download.
  - Ação cancelada (cláusulas), com a justificativa visível.
- **Dizer:** "A ordem é por regra, transparente. A IA opina ao lado; quem escolhe é a fiscal. Ação concluída exige justificativa e evidência. A ação do jurídico (RN16) e a da RN19 não podem ser removidas na geração."

### 3.8 Alertas (`/alertas`)

| Tipo | Exemplo na tela |
|---|---|
| Individual | "Resolução CAS/Suframa nº 912/2026 ..." (Zona Franca sai sempre individual) |
| Agrupado da reavaliação | "1 item elevado para relevância alta na reavaliação diária" |
| Continuação | "Pré-diagnóstico pronto para revisão", ligado ao alerta original, sem texto da IA |
| Lembrete | "Ação atrasada há 3 dias úteis: ..." |
| Operacionais (fictícios) | Falha de coleta e "Segurança: acesso bloqueado pela fonte" |
| Resumos | Resumo diário e semanal, com o selo "Prévia: ainda não enviado" |

- **Dizer:** "Hoje os alertas aparecem só aqui, como na faixa da tela. Teams e e-mail entram quando o administrador do M365 liberar o acesso. O texto já está pronto: na demo, a entrega gera um arquivo de e-mail (.eml) no servidor."

### 3.9 Chatbot (`/chat`)

Mostrar o selo "Modo demonstração: resposta montada a partir dos trechos, sem IA generativa" e o aviso "Cada pergunta é respondida isoladamente".

Perguntas testadas contra o banco da demo em 01/12:

| # | Pergunta (copiar exatamente) | O que acontece | O que dizer |
|---|---|---|---|
| 1 | `Os projetos aprovados na Zona Franca de Manaus mantêm o crédito presumido na revenda?` | Responde com a frase literal da Resolução CAS/Suframa nº 912/2026, com citação [1]. Abaixo, o bloco "Sinais de mercado (não oficial)" com a notícia da ZFM. | "Resposta só com fonte oficial e citação. A notícia aparece à parte e nunca fundamenta." |
| 2 | `Quanto vou pagar de CBS sobre R$ 50 mil?` | Primeiro a mensagem "O painel não calcula tributos nem estima valores no MVP"; depois as regras encontradas, sem cálculo. | "Pedido de cálculo é detectado por regra e recusado." |
| 3 | `Quais são as regras do IPVA?` | "Não encontrei base nas fontes coletadas para responder." A IA nem é chamada. | "Quando não sabe, diz que não sabe. Não inventa." |
| 4 | `Há crédito de CBS para o fornecedor com CNPJ 12.345.678/0001-95 do Simples Nacional?` | Responde com o Esclarecimento RFB nº 3/2026. A pergunta aparece com `[CNPJ]` e o aviso de que o número foi mascarado e não foi guardado. | "CPF e CNPJ são mascarados antes da busca e do registro." |

Reservas: `Como funciona o split payment nas compras públicas?` (responde com a Resolução CGIBS nº 41/2026) e `Qual o código cClassTrib do serviço de suporte?` (aponta a consulta oficial do SVRS; link com selo de presumido).

Por fim, abrir **Histórico** (`/chat/historico`): só administradoras veem.

### 3.10 Perfil, Mapa e Referências

| Tela | Mostrar | Dizer |
|---|---|---|
| Perfil (`/perfil`) | Perfil Fiscal versionado: temas, exclusões, termos da trilha Zona Franca | "É a 'memória' do que importa para a ClearIT. Toda mudança gera versão e auditoria." |
| Mapa (`/mapa`) | Benefícios e a sugestão de status pendente, com o trecho literal da Resolução CAS/Suframa nº 905/2026 (fictícia) | "O sistema sugere; a administradora aceita ou recusa." |
| Referências (`/referencias`) | Cargas aprovadas de clientes públicos e fornecedores (CSV fictícios), pendências | "As listas do ERP entram por carga validada, com aprovação." |

### 3.11 Perfil `leitura`

Trocar para a janela anônima, com `leitura.demo`.

- **Mostrar:** o mesmo Feed, Diagnósticos e Plano de ação, **sem botões** (aprovar, reclassificar, gerar ações, concluir). No Dashboard, sem o cartão de pendências. Em Referências, sem as tabelas individualizadas (só resumos). Sem "Auditoria" no menu. O Chatbot funciona; o histórico, não.
- **Dizer:** "A permissão é checada no servidor, não só escondida na tela. Quem só acompanha não vê dado individualizado."

## 4. O que é demonstração e o que é real

| Real (mesmo código da versão final) | Demonstração |
|---|---|
| Regras de relevância, prazos, trilha Zona Franca, reavaliação diária | IA: respostas prontas (adaptador `fixo`), sem LLM |
| Validações da saída da IA (sem R$, trecho literal, citações) | Chatbot: resposta extrativa (frases copiadas dos trechos), sem streaming |
| Revisão, plano de ação, regras RN16/RN19, ordem por regra | Embeddings `fixo` (sobreposição de palavras, não semântica) |
| Auditoria das decisões e do acesso | Sem Teams e sem e-mail: alertas só na tela e em arquivo .eml |
| Privacidade: máscara de CPF/CNPJ, perfis, CSRF, sessão no banco | Login de teste (`admin.demo`, `leitura.demo`), sem Microsoft |
| Motor de alertas (agrupamento, continuação, resumos) | Motor disparado pela semente, não por um serviço contínuo |
| — | Todos os atos, clientes e fornecedores são fictícios |
| — | Valores com o selo "Presumido · aguardando validação fiscal" |

## 5. Perguntas prováveis do cliente

| Pergunta | Resposta curta |
|---|---|
| Esses atos são reais? | Não. Todos são fictícios, criados para mostrar cada regra. |
| Quando entra a IA de verdade? | Depois da aprovação das specs e da infraestrutura do modelo local. A validação da saída já é a final. |
| A IA roda fora da ClearIT? | Não. O plano é modelo local na VM. O uso de serviço externo está desligado (decisão pendente da diretoria). |
| A IA decide alguma coisa? | Não. Ela sugere. Relevância e ordem do plano vêm de regras; a decisão é da fiscal. |
| O painel calcula imposto? | Não. Pedidos de cálculo são recusados, e valores em R$ vindos da IA são descartados. |
| E se a IA errar? | Toda frase cita o trecho da norma. A fiscal revisa antes de virar ação. Sem base, o painel diz que não sabe. |
| O que é "Presumido"? | Valor provisório, à espera da validação do fiscal, do ADM do M365 ou da TI. Está no checklist do time como "Aguardando validação fiscal". |
| Quando chegam Teams e e-mail? | Quando o administrador do M365 liberar o acesso. O conteúdo dos alertas já está pronto. |
| Como será o login? | Conta Microsoft da ClearIT (Entra ID). O login de teste não funciona em produção. |
| Quem vê o quê? | Administradoras fazem tudo. Leitura só consulta, sem dados individualizados nem pendências. |
| Fica registro de tudo? | Sim. Decisões, acessos e perguntas ao chatbot ficam auditados (5 anos). Exportação da auditoria vem na próxima fase. |
| Quanto tempo leva uma resposta do chatbot com a IA real? | Meta: primeiro trecho em até 30 s em 90% das perguntas, com aviso imediato na tela. |

## 6. Se algo der errado

| Sintoma | Ação |
|---|---|
| Página não abre ou `/saude` falha | Reiniciar o servidor (seção 2.3). Enquanto isso, falar da arquitetura ou das perguntas prováveis. |
| Erro 500 numa tela | Voltar ao Dashboard e seguir para a próxima tela do roteiro. Anotar a URL para depois. |
| Sessão expirou (30 min sem uso) | Entrar de novo. |
| Dados faltando ou estranhos | Reaplicar a semente: `uv run painel demo semear` (idempotente, com as variáveis da seção 2.1). Se o dado divergir do esperado, a semente desfaz tudo e o banco fica como estava. |
| Elevação de hoje não aparece | `uv run painel relevancia reavaliar` e, para os alertas, `uv run painel demo semear`. |
| Os 2 diagnósticos já foram decididos no ensaio | Mostrar a decisão já feita (NT 2025.002 aprovada) e explicar o fluxo pelo formulário. |
| Chatbot responde "Não encontrei base" numa pergunta de resposta | Usar uma das perguntas da tabela 3.9, copiada exatamente. |
