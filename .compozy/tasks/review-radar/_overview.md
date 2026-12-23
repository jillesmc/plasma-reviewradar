---
title: Review Radar — o que precisa de você no GitHub, direto no painel
summary: Um widget do Plasma 6 consulta o GitHub pelo gh CLI e mostra no ícone quantos PRs e issues precisam de você, o que mudou e o que espera outras pessoas. Ele avisa com notificação e som só quando algo passa a precisar de você.
lang: pt-BR
---

```spec:facts
- { icon: bell, tone: good, title: Avisa na hora certa, text: "Notificação e som quando um item **passa** a precisar de você, não a cada consulta." }
- { icon: gauge, tone: good, title: Barato no rate limit, text: "Cerca de 8% da cota GraphQL por hora no padrão; checagens sem novidade não custam nada." }
- { icon: key-round, title: Sem token, text: Usa o login que o gh CLI já tem. }
- { icon: eye-off, title: Somente leitura, text: "Não aprova, não comenta, não faz merge: abre o navegador ou copia comandos." }
```

# Entender

## O problema {#problem source="_spec.md#overview _spec.md#goals"}

Com agentes de código, abrir PR ficou barato e o gargalo virou a espera por review. Pedidos de review chegam sem aviso útil, e os PRs ficam parados. Hoje você precisa entrar no GitHub para saber se algo precisa de você.

O Review Radar resolve isso com um ícone no painel. Sem abrir nada, ele mostra quantos itens precisam de você agora. Um clique abre a lista agrupada em *Needs me*, *Changed* e *Waiting on others*, e mais um clique abre o item no navegador.

```spec:compare
rows:
  - { before: Você abre o GitHub para descobrir se pediram seu review., after: "O badge do ícone mostra `2` e toca o som de *needs me*." }
  - { before: CI quebrado ou conflito no seu PR passa despercebido., after: "O item aparece em **Needs me** com o motivo `CI failing` ou `Conflict`." }
  - { before: "Comentários de bots (coderabbit, greptile) disputam sua atenção.", after: Bots só marcam o item como *Changed*; nunca como *Needs me*. }
  - { before: Não fica claro o que está parado esperando outra pessoa., after: "A seção **Waiting on others** diz quem você espera: `Awaiting review`, `Awaiting author`." }
```

## O que muda para você {#change source="_spec.md#core-features _uiux.md#surface-map"}

O ícone `vcs-merge` no painel ganha quatro sinais. Um **badge** com o número de itens que precisam de você vai até `99+`. Um **ponto** indica mudanças que você ainda não viu. Um **anel** indica itens esperando outras pessoas. Um **pulso** curto toca quando o número do badge sobe. O tooltip resume: "3 need you · 2 changed · 5 waiting · Updated 1 minute ago".

O popup tem 30 grid units de largura. Ele cresce com o conteúdo até 75% da altura da tela e depois rola só na vertical. Cada linha mostra o tipo, `owner/repo#número`, o título em até duas linhas, os motivos em chips e, se mudou, um resumo como "CI: running → failing".

```spec:steps
- title: Algo passa a precisar de você
  text: "O autor pede seu review. Em até 60 s chega a notificação **Review requested** com o som `message-attention`."
  screen:
    title: Review requested
    lines:
      - { text: "acme/api#41 · Add retry to uploader" }
    buttons:
      - { label: Open, main: true }
- title: Você abre o popup
  text: "*Needs me* vem primeiro. Cada linha diz o porquê."
  screen:
    title: Review Radar — @octocat · github.com
    lines:
      - { text: "Needs me (2)" }
      - { text: "acme/api#41 Add retry to uploader", detail: Review requested }
      - { text: "octocat/dotfiles#9 Bump nvim config", detail: CI failing }
      - { text: "Changed (1)" }
      - { text: "Waiting on others (6)" }
- title: Um clique resolve
  text: "Clicar na linha abre o PR no navegador e marca o item como visto. **Mark all as seen** limpa todos os pontos de uma vez."
```

Cada linha tem um menu com **Snooze** (1 hora, 4 horas, amanhã às 09:00, ou até mudar), **Copy link**, **Copy checkout command** (só em PRs, por exemplo `gh pr checkout 41 -R acme/api`) e **Mute**.

## Como um item é classificado {#rules source="_spec.md#tracked-sets-scope _spec.md#status-and-reasons-evaluated-in-this-order-first-match-decides-status"}

O widget acompanha seus PRs abertos, os PRs que pedem seu review direto, os PRs que você já revisou, suas issues e os itens atribuídos a você. Pedidos de review para um **time** são buscados, mas ficam silenciados por padrão. Drafts também.

Um item **precisa de você** quando pelo menos uma destas condições vale:

- pediram seu review direto (também quando pedem de novo depois que você revisou);
- seu PR recebeu `Changes requested`, tem CI falhando, tem conflito ou está pronto para merge;
- outra **pessoa** comentou depois da última vez que você viu o item;
- o item acabou de ser atribuído a você.

Quando nenhuma vale, o item está **esperando outras pessoas**: review pendente, checks rodando, mergeability ainda em cálculo, autor respondendo a seu review, ou issue aberta sem novidade.

**Changed** não é um status à parte. É uma marca: algo no item mudou desde a última vez que você o viu. Valem CI, decisão de review, conflito, draft, reviewers pedidos, último comentário e estado. Uma edição só de título não conta. Se a mudança volta atrás antes de você ver, a marca some. PRs mergeados e fechados aparecem uma vez em *Changed* e saem quando você os vê.

```spec:callout
tone: warn
title: Bots nunca colocam um item em Needs me
text: "Um comentário de conta `Bot` só marca o item como *Changed*. Para tratar um bot como pessoa, adicione o login em **Bots treated as humans**."
```

## Notificação e som {#notify source="_spec.md#notifications-and-sound adrs/adr-004.md"}

Notificações vêm de **transições**, não do estado. Um item que continua falhando no CI não gera aviso a cada consulta. Ele só avisa de novo se o CI passar e voltar a falhar.

```spec:options
- icon: bell
  title: Needs me
  text: "Notificação do KDE ligada por padrão. Som `message-attention`."
  main: true
  points:
    - { text: "Uma notificação por item; mais de 3 numa consulta viram um resumo \"5 items need you\"" }
- icon: refresh-cw
  title: Changed
  text: "Sem notificação por padrão. Som `message-new-instant`."
  points:
    - { text: Notificação opcional nas configurações }
- icon: clock
  title: Waiting on others
  text: "Sem notificação e **sem som** por padrão: cada PR novo que um agente abre entra aqui."
  points:
    - { text: "Notificação e som (`message-sent-instant`) opcionais nas configurações" }
```

Cada consulta toca **no máximo um som**, o da classe mais importante presente: needs me, depois changed, depois waiting (se você ligar o som de waiting). Cada classe pode ficar sem som, usar outro som do tema ou um arquivo seu.

O widget respeita o **Não perturbe**: nenhum som toca, e as notificações vão para o histórico do Plasma. A primeira consulta depois de instalar é **silenciosa**: tudo entra como visto. Depois de suspender ou ficar offline por mais de `max(3 × intervalo completo, 10 min)`, tudo vira **uma** notificação: "While you were away: 2 need you, 3 changed". As esperas que o próprio widget impõe para poupar cota não contam como "away".

Cada instância do widget é independente: tem seu próprio "visto", snooze, mute e histórico de avisos. O normal é usar uma instância por conta.

## Filtros em dois níveis {#filters source="_spec.md#core-features adrs/adr-003.md"}

```spec:options
- icon: shield-check
  title: Escopo (configurações)
  text: Decide o que o widget acompanha.
  points:
    - { text: "Times, drafts, itens atribuídos, repos e orgs excluídos, bots tratados como pessoas" }
    - { text: "Item fora do escopo não aparece, não conta e não avisa", tone: bad }
    - { text: "O rodapé mostra quantos estão silenciados: \"4 out of scope · 2 snoozed · 1 muted\"" }
- icon: search
  title: Filtros de visão (popup)
  text: Só estreitam a lista.
  main: true
  points:
    - { text: "Tipo, relação, status, motivo, repo ou org, e busca por texto" }
    - { text: "O badge, as notificações e os sons continuam iguais", tone: good }
    - { text: "Os filtros ficam salvos; a faixa \"7 hidden by filters · Clear\" sempre mostra que há itens ocultos" }
```

A separação existe para que um filtro rápido de triagem nunca cale pedidos de review por dias.

# Decidir

## Atualização sem gastar a cota {#polling source="_spec.md#polling-and-limits adrs/adr-001.md"}

A cada 60 s, o widget faz uma checagem barata de novidades no GitHub. Quando não há nada novo, essa checagem não gasta cota. A consulta completa, que classifica tudo, roda a cada 3 min. Ela roda antes disso quando a checagem barata vê atividade, mas nunca com menos de 60 s entre duas consultas completas.

```spec:limits
- { label: Checagem rápida de novidades, value: 60, unit: s, min: 60, max: 600, text: "Nunca abaixo do intervalo que o GitHub pede." }
- { label: Consulta completa, value: 180, unit: s, min: 120, max: 3600, text: "Cerca de 21 pontos de cota cada; ≈ 420 por hora no padrão." }
- { label: Cota GraphQL baixa, value: 500, unit: pontos, text: "Abaixo disso, a consulta completa espera pelo menos 10 min até o reset." }
```

Quando a cota acaba, nada é consultado até o reset, nem o refresh manual. A faixa diz "GitHub rate limit reached — resumes at 18:40". Quando o GitHub pede para desacelerar, o widget espera o tempo pedido e dobra o intervalo, até 30 min. O intervalo volta ao normal depois de uma consulta bem-sucedida.

## Decisões que mudam o que você aprova {#decisions source="adrs/adr-001.md adrs/adr-002.md adrs/adr-003.md adrs/adr-004.md"}

```spec:decisions
- adr: ADR-001
  title: Polling híbrido
  chosen: "Checagem de `/notifications` com ETag a cada 60 s, mais a consulta GraphQL completa a cada 3 min ou quando há atividade."
  why: "A resposta 304 com ETag não consome cota; a consulta completa a cada minuto custaria ≈ 25% da cota por hora."
  dropped:
    - { text: GraphQL a cada 60 s, why: Caro demais para um widget sempre ligado. }
    - { text: Só notificações, why: "Elas não trazem CI, conflito nem decisão de review." }
- adr: ADR-002
  title: O backend Python decide tudo
  chosen: "Um script Python stdlib consulta o gh, classifica, compara com o estado salvo e decide notificações e som, devolvendo só códigos; o QML escreve todo o texto (traduzível) e desenha."
  why: "As regras ficam testáveis com fixtures; a trava de arquivo nunca segura a rede, então um clique nunca espera nem é sobrescrito por uma consulta lenta."
  dropped:
    - { text: Lógica em QML com LocalStorage, why: Difícil de testar e sem trava entre instâncias. }
    - { text: Serviço residente (systemd/DBus), why: Quebra a instalação por cópia e aumenta a manutenção. }
- adr: ADR-004
  title: Som pelo canberra, notificação pelo evento do Plasma
  chosen: "A notificação usa o evento `notification` do `plasma_workspace`, que não toca som; o som toca à parte com `canberra-gtk-play`."
  why: "Um plasmoid não consegue instalar o próprio notifyrc; o canberra segue o tema de som do usuário."
  dropped:
    - { text: notifyrc próprio com sons, why: "Exige instalação fora do `kpackagetool6`." }
    - { text: QtMultimedia, why: Não resolve os sons do tema. }
```

## Erros e estados {#states source="_dx.md#errors _uiux.md#s9-placeholders"}

O widget nunca mostra contagens zeradas antes da primeira consulta. Ele mostra "Checking GitHub…". Sem o gh instalado, o popup diz "GitHub CLI not found". Sem login, mostra o comando `gh auth login --hostname github.com` com botão de copiar. Offline, a última lista continua visível, com a faixa "Offline — showing data from 14:02" e o ícone esmaecido. Se o token não dá acesso às notificações, o widget atualiza só a cada 3 min e explica isso nas configurações.

Para diagnóstico, o mesmo backend roda no terminal:

```spec:tabs
- label: Ver o que o widget vê
  code: |
    python3 contents/code/radar.py poll --host github.com --dry-run
  text: "Imprime o snapshot completo, com motivos e cota, sem gravar estado nem avisar."
- label: Estado salvo
  code: |
    python3 contents/code/radar.py state --host github.com
- label: Recomeçar
  code: |
    python3 contents/code/radar.py act --host github.com reset
  text: A próxima consulta volta a ser silenciosa (baseline).
```

## Fora do escopo {#scope source="_spec.md#non-goals-out-of-scope"}

```spec:excluded
- { icon: ban, text: "Agir no GitHub (aprovar, comentar, fazer merge, pedir review de novo)", why: O widget é somente leitura por decisão sua. }
- { icon: ban, text: Vários hosts ou contas na mesma instância, why: Adicione outra instância do widget para outro host. }
- { icon: ban, text: "Repos que você só observa, menções soltas, discussions e releases", why: "Fora de \"criei, me pediram review, revisei, me atribuíram\"." }
- { icon: ban, text: Publicação na KDE Store, why: Convenção do plugin; só GitHub Releases. }
- { icon: ban, text: Avatares baixados do GitHub, why: A rede fica restrita ao gh. }
```

# Entregar

## Ordem de entrega {#delivery source="_slices.md"}

Primeiro vem o backend com a classificação. Logo depois vêm o ícone e a lista, e com isso o widget já resolve o problema central no seu painel. Em seguida vêm o polling híbrido e as notificações. Filtros, ações por item e configurações podem andar em paralelo. A publicação fecha.

```spec:delivery
- { slice: S1, label: Backend que consulta e classifica }
- { slice: S2, label: Ícone com badge e lista agrupada, milestone: "No seu painel: o número do que precisa de você e a lista Needs me → Changed → Waiting, atualizada a cada 3 min." }
- { slice: S3, label: Polling híbrido e proteção da cota }
- { slice: S4, label: "Notificações, sons e Não perturbe", milestone: "MVP completo: você é avisado quando algo passa a precisar de você." }
- { slice: S5, label: Escopo e filtros de visão }
- { slice: S6, label: "Snooze, mute e copiar" }
- { slice: S7, label: Páginas de configuração e sons }
- { slice: S8, label: "README, screenshots e publicação", milestone: "plasma-reviewradar público com release v0.1.0." }
```

## Para conferir antes de aprovar {#confirm source="_spec.md#assumptions-and-defaults _spec.md#notifications-and-sound _spec.md#known-risks"}

```spec:confirm
- title: Suposições que a entrevista não decidiu
  text: "Item recém-atribuído conta como *Needs me* até ser visto. Pedido de review retirado some em silêncio. Um review de outra pessoa conta como novo comentário."
  section: rules
- title: Limite de 200 itens por conjunto
  text: "Acima de 200 PRs abertos num conjunto, a lista corta e o rodapé avisa \"Showing 200 of N\"."
  section: polling
- title: Checagem rápida depende do escopo do token
  text: "Se o login do gh não tiver acesso a `/notifications`, a latência sobe para até 3 min. A correção sugerida é `gh auth refresh -s notifications`."
  section: states
- title: Sons dependem do libcanberra
  text: "Sem `canberra-gtk-play`, não há som; só notificações. Ele está instalado nesta máquina."
  section: decisions
- title: Revisão por pares aplicada, sem segunda rodada
  text: "Uma rodada de revisão encontrou 6 bloqueadores e 16 melhorias; todos foram incorporados (resumo em `qa/peer-review-summary-round1.md`). As correções não passaram por uma segunda revisão."
  section: decisions
- title: Duas instâncias na mesma conta custam o dobro
  text: "Instâncias independentes fazem consultas e avisos separados. É a escolha que você fez; o README vai recomendar uma instância por conta."
  section: notify
```
