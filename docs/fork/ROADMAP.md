# Roadmap do fork

> MEERONANCE — projeto em evolução a partir do Nagstamon. Visão: [VISAO.md](VISAO.md). Requisitos e critérios de aceite: [BACKLOG.md](BACKLOG.md).
>
> **Este roadmap não autoriza implementação.** Os pacotes autorizados até aqui estão em *Estado*, abaixo da tabela; cada execução exige aprovação expressa do dono (ver [governança](../../FORK.md#governança)). Não há datas prometidas.

## Fases e pacotes
Cada fase é dividida em pacotes, a menor unidade que pode ser autorizada. Pacote indica tema e ordem; não é versão, prazo nem promessa. Objetivos, exclusões, riscos, testes e prova esperada de cada um estão em [PACOTES.md](PACOTES.md).

| Pacote | Objetivo | Pré-requisitos | P0 e P1 | P2 e P3 |
|---|---|---|---|---|
| 0A — Baseline verificável | Ligar o estado atual a um commit, com testes e falhas conhecidas. | autorização para executar a suíte | B-131 | — |
| 1A — Sanitização de logs | Nenhum segredo em registro. | 0A | B-015 | — |
| 1B — TLS | Mesma política de conexão em todos os caminhos. | 0A | B-016 | — |
| 1C — Acesso, segredos e scripts | Autorizar por capacidade e proteger credenciais e execução. | 0A; 1A | B-001, B-017, B-018, B-019, B-020, B-004 | — |
| 1D — Downtime, GMUD e resultado das ações | Ação com alvo, prazo e resultado corretos. | 0A; decisão do dono sobre a escalada para `CRITICAL` | B-002, B-005, B-021 | — |
| 2A — Estado da fonte e snapshots | Falha nunca parece ausência de problema. | 0A | B-024 | — |
| 2B — Polling e isolamento | Um conector com defeito não afeta os outros. | 2A | B-023, B-133 | — |
| 2C — Inicialização e encerramento | Abrir e sair sem crash nem espera acumulada. | 2B | B-025, B-026 | — |
| 2D — Saúde do processo e idempotência | Detectar parada e nunca repetir escrita às cegas. | 1D; 2A; 2B | B-022, B-027, B-028 | — |
| 2E — Compatibilidade crítica | Confirmar ou descartar falhas conhecidas em versões atuais. | 0A; ambiente de laboratório ou respostas gravadas | B-006, B-013, B-134, B-135, B-136, B-137, B-138, B-139 | — |
| 3A — Testes, CI e cadeia de suprimentos | A mesma suíte local e no CI, com dependências auditadas. | 0A | B-003, B-032 | B-033 |
| 4A — Pesquisa, filtros, comentários e tabela | Achar e entender o alerta sem sair da tela. | 2A | B-034, B-036, B-037, B-043, B-046 | — |
| 4B — Produtividade e detalhes | Menos passos repetidos. | 4A | B-038, B-041, B-042 | B-007, B-039, B-040, B-044, B-045 |
| 4C — Visões opcionais | Inventário, árvore e métricas quando a fonte oferecer. | 2A; 4B para métricas no detalhe | — | B-035, B-061, B-090 |
| 5A — Eventos, persistência e timeline | Guardar o que foi observado, com identidade e cobertura. | 1A; 2A | B-048, B-049, B-050, B-051 | — |
| 5B — Recorrência | Mostrar o que mais reincide. | 5A | B-055 | — |
| 5C — Prioridade, SLA, tempos e relatórios | Medir a resposta e fechar o turno com dados. | 5A | B-052, B-053, B-054, B-057 | B-058, B-059 |
| 5D — Agregações e dashboard | Visão resumida e opcional. | 5B; 5C | B-060 | B-056 |
| 5E — Sala de controle e demonstração | Mostrar o quadro na parede e demonstrar sem risco. | 5D; 6F; B-151 | — | B-152, B-153 |
| 6A — Conectores principais | Zabbix e Dynatrace com contrato claro. | 1A; 1D; 2B; 2E | B-012, B-063, B-064, B-065 | — |
| 6B — Eventos, webhooks e entregas | Entregar e receber eventos sem perda nem duplicação. | 1B; 1C; 2B; 5A; 5C só para B-067 | B-009, B-010, B-066, B-067, B-068 | B-069, B-070, B-071 |
| 6C — ITSM e canais | Chamado e aviso no lugar onde a equipe trabalha. | 2D; 6B; conta e licença autorizadas | B-072, B-075 | B-073, B-074, B-076, B-077, B-156 |
| 6D — Autenticação corporativa | SSO e certificado de cliente por conector. | 1B; 1C; demanda confirmada | — | B-078, B-079 |
| 6E — Conectores experimentais | Decidir por evidência se vale adotar. | contrato por conector (B-132); demanda | — | B-080, B-081, B-082 |
| 6F — Contrato ITSM e GLPI | Ligar alerta e chamado com segurança, começando pela leitura. | 2D; 6B; versão e instância de teste do GLPI | B-140, B-141, B-142, B-157 | — |
| 6G — Ciclo automático do chamado | Abrir, atualizar, resolver e reabrir por política. | 6F com o gate do B-142; B-074 (parte do GLPI); B-146 | — | B-143, B-144 |
| 6H — Nagios XI | Ler o Nagios XI pela API dele. | 2B; instância de teste do XI | — | B-147 (só leitura) |
| 6I — Catálogo de sistemas de chamados | Um adaptador por sistema, cada um no seu tempo. | B-140, B-142 e B-157; conta e instância de teste por sistema | — | B-158, B-159, B-160, B-161, B-162, B-163, B-164 |
| 7A — Normalização, catálogo e tags | Dar nome comum aos mesmos sistemas. | 5A | B-091, B-093 | B-088 |
| 7B — Deduplicação e correlação | Agrupar por regra explicável e reversível. | 6B; 7A | B-083, B-084, B-086 | — |
| 7C — Contexto, topologia e impacto | Relacionar mudanças, dependências e processos. | 7B; fonte autorizada | B-095 | B-087, B-092, B-094, B-096, B-097, B-098 |
| 7D — Causa provável e semelhantes | Sugerir hipóteses com evidência. | 7C; histórico suficiente de 5A | — | B-085, B-089 |
| 7E — Mapas importados e dependências nativas | Aproveitar mapas e relações que já existem. | 7C; B-151 | — | B-148, B-149, B-150 |
| 8A — Runbooks, simulação e aprovação | Preparar a ação com segurança, sem executar. | 1C; 2D | B-011, B-106, B-108, B-115 | B-107 |
| 8B — Execução governada e validação | Executar com limites e provar a recuperação. | 1B; 5A; 8A | B-110, B-111, B-112, B-113 | B-062, B-109, B-114 |
| 8C — Gestão local do incidente | Acompanhar, passar o turno e documentar. | 5A; 5C; 6B para comunicados | B-102, B-103, B-174, B-175 | B-099, B-104, B-105 |
| 8D — Plantão e escalonamento | Avisar a pessoa certa no prazo. | 6B; 7C | — | B-100, B-101 |
| 8E — Triagem operacional e clientes | Mostrar em que etapa está cada problema, por cliente. | 5D; 7A; 8C | B-145, B-151 | B-146, B-165, B-166 |
| 9A — Governança, modelo e conhecimento locais | IA local com evidência e controle. | 1B; 1C; 8A | B-121 | B-117, B-120 |
| 9B — Assistente e sugestões | Ajudar no alerta, sem agir. | 4B; 8A; 9A | — | B-116, B-118 |
| 9C — Provedores externos e agentes | Opções externas e agentes sob o núcleo. | 9A; 8B; autorização corporativa | — | B-120 (provedores externos), B-121 (agentes com escrita) |
| 9D — Análise preventiva | Indicar padrões para investigação. | 5B; histórico suficiente | — | B-119 |
| 10A — Núcleo headless e API | Coletar e servir dados sem interface. | 2C; 5A; 6B | — | B-122, B-123 |
| 10B — Grafana, serviço e contêiner | Formas opcionais de execução. | 2D; 10A | — | B-124, B-125, B-154 |
| 10C — Centralização e multiusuário | Estado compartilhado com autoridade central. | 8C; 10A; demanda confirmada | — | B-126, B-127, B-155 |
| 11A — Diagnóstico e decisão visual | Escolher o caminho visual e a tecnologia com evidência. | B-166 | — | B-167 |
| 11B — Base do frontend e Design System | Ter a base visual pronta, sem trocar nenhuma página. | 11A; D48 aceita | — | B-168 |
| 11C — Página piloto de Alertas | Triagem no visual novo, ao lado da página atual. | 11B | — | B-169, B-170 |
| 11D — Homologação do visual novo | Provar que o visual novo serve ao plantão. | 11C | — | B-171 |
| 11E — Expansão e janela | Uma aparência só em toda a central e, por opção, na janela. | 11D aprovado | — | B-172, B-173 |
| 3B — Build, instalador e distribuição | Pacote Windows verificável e reversível. **Último passo, adiado pelo dono (D23).** | 3A; demais fases escolhidas testadas pelo código-fonte | B-008, B-029, B-030, B-031 | — |
| BR-A — Liberação do nome | Saber se o nome pode ser adotado. | autorização para a pesquisa e especialista | — | B-014 |
| BR-B — Diretrizes e plano de migração | Planejar a troca sem executá-la. | BR-A; 3B para o plano de migração | — | B-128, B-129 |
| BR-C — Migração técnica e publicação | Trocar o nome sem quebrar perfis. | BR-A com parecer favorável; BR-B; 3B; autorização expressa | — | B-130, B-129 (execução) |
| Transversal | Preservar o que existe e documentar conectores. | 0A | B-047, B-132 | — |

**Estado:** 0A concluído em 2026-12-14 ([baseline](BASELINE.md)). 1A, 1B, 1C, 1D, 2A, 2B, 2C e 2D implementados em 2026-12-14 (no 1C, falta testar o canal do B-004); até o 2C estão no commit `8f4df1e4`, e o 2D, no `3a0c0563`. O 2E foi autorizado em 2026-12-14 e está em andamento: verificação do B-006 e correções B-134 a B-139 feitas; o restante está em [Pendências](#pendências). O dono testou o aplicativo pelo código-fonte com um Nagios real em 2026-12-14; Zabbix, Dynatrace, Telegram e o executável ainda não foram testados. O 3A foi autorizado e iniciado em 2026-12-15. O 3B foi adiado para o fim (D23). O 4A foi autorizado em 2026-12-15 e implementado em 2026-12-16 (commit `e0b743eb`). O 4B foi autorizado e implementado em 2026-12-16 (commit `9256a2c0`). O 5A foi autorizado e implementado em 2026-12-16 (commit `0c1c3bcd`); na timeline faltam tratativas e chamados, que dependem de pacotes futuros. O 5B e o 5C foram autorizados e implementados em 2026-12-16 (commit `f0038261`). O 5D foi autorizado e implementado em 2026-12-16 (commit `cbb44f63`). Em 2026-12-16 o dono pediu de 4 a 6 atividades em sequência, sem depender dele: foram feitos B-063, B-064 e B-065 (6A), B-009 (6B), B-011 (8A) e B-132; o restante do 6A, do 6B e do 8A não está autorizado. No mesmo dia ele pediu mais 5 ou 6 nas mesmas condições: foram feitos B-110 a B-113 e B-062 (8B) e B-088 (7A); o restante do 7A e do 8B não está autorizado (commit `2b9f0589`, com o grupo anterior). Em seguida pediu as próximas: foram feitos B-010 e B-066 a B-068 (6B) e B-099 e B-102 (8C); o restante do 6B não está autorizado (commit `2376d967`). Em 2026-12-17 pediu o máximo de demandas que não dependessem dele: 7A, 7B e 8C concluídos; do 7C, B-087, B-095, B-097, B-098 e parte do B-094; do 7D, B-089 (commit `2fcdc6bc`). No mesmo dia o dono informou que os testes manuais feitos até ali estavam corretos, e autorizou o lote com o restante do 6B (B-069 a B-071) e do 8A (B-106 a B-108 e B-115), o que conclui os dois (commit `6a9c5cf4`). Em seguida autorizou outro lote: foram feitos B-094 e B-096 (7C), B-109 (8B) e B-100 e B-101 (8D), o que conclui o 8D (commit `da9ff359`). Em 2026-12-20 foram feitos o B-092 do 7C, com o GLPI, e o B-114 do 8B, como passo de runbook, o que conclui os dois. Por fim autorizou o 10A (B-122 e B-123), concluído. De 2026-12-17 a 2026-12-19 autorizou ainda: no 6F, B-140, B-142 e B-157; no 8E, B-151, B-146 e parte do B-145; no 7E, B-148 e B-150 em parte (B-149 adiado); no 7D, B-085; o 4C inteiro (B-035, B-061 e B-090, concluído); e, em 2026-12-20, o 5E e o 10B inteiros (B-152 e B-153; B-124, B-125 e B-154), concluídos. No mesmo dia o B-012 concluiu o 6A, e foram autorizados e feitos o B-072 (Jira) e o B-075 (Teams) do 6C. A lista atual fica em [PACOTES.md](PACOTES.md). Nenhum outro pacote está autorizado ou iniciado, e a BR está BLOQUEADA. O estado de cada item fica no [backlog](BACKLOG.md).

### Pendências
Registradas em 2026-12-15. Nenhuma é executada sem o dono.

Em 2027-01-01 o dono relatou cerca de uma semana de uso, por ele e pelo time, sem falhas apontadas. Os testes abaixo ficam até ele dizer quais foram cobertos por esse uso.

| Pendência | Item | Depende de |
|---|---|---|
| Testar o Telegram com bot e perfil de teste | B-013 | dono executar o roteiro |
| Testar pesquisa, filtros e comentários na janela, com o Nagios em uso | B-046 | teste manual do dono |
| Testar detalhes, snooze, fixação, favoritos, workspaces e atalhos na janela | 4B | teste manual do dono |
| Testar histórico, timeline e marca de mensagem alterada com monitores reais | 5A | teste manual do dono |
| Testar relatórios, prioridade e SLA na janela, com as regras e os prazos reais | 5B e 5C | teste manual do dono |
| Testar o dashboard ao lado da janela principal, com monitores reais | 5D | teste manual do dono |
| Decidir se problema "não classificado" do Zabbix deve aparecer; hoje é tratado como OK, como no oficial | B-064 | decisão do dono, por mudar os alertas exibidos |
| Testar token, vários problemas da mesma trigger e os arquivos `status.json` e `events.jsonl` com monitores reais | B-063, B-064, B-009 | teste manual do dono |
| Testar a janela *Automation runs*, uma regra com `verify_seconds` e `breaker_failures` e a marca de alerta instável | B-110 a B-113, B-062, B-088 | teste manual do dono |
| Testar webhook com um destino real, lembretes, agrupamento, coluna *Responsible* e passagem de turno | B-010, B-066 a B-068, B-099, B-102 | teste manual do dono |
| Cadastrar os sistemas reais e testar incidentes, tempestade, espera pela causa, checklist, revisão e comunicado | B-083 a B-105 | teste manual do dono |
| Conferir a coluna *Tags* com Zabbix real | B-093 | teste manual do dono |
| Escrever um runbook real, liberar e aprovar um passo; editar as regras de automação pela janela | B-106 a B-108, B-115 | teste manual do dono |
| Enviar alertas de um programa real e um evento que antecipe a coleta | B-069 a B-071 | dono escolher o programa |
| Cadastrar a escala real, conferir o calendário e deixar o escalonamento em simulação por alguns dias antes de ligar | B-100, B-101 | teste manual do dono; bot do Telegram |
| Aprovar dois passos seguidos em um alerta real; navegar no mapa com os sistemas reais | B-094, B-109 | teste manual do dono |
| Enviar um deploy pelo CI/CD real, que precisa rodar neste computador | B-096 | dono escolher o programa |
| Rodar sem janela por um dia com os monitores reais e ler a API com outro programa | B-122, B-123 | teste manual do dono |
| Revisar o contrato dos conectores | B-132 | dono |
| Informar a versão do GLPI e autorizar uma instância de teste | B-141 | dono |
| Comentários do Dynatrace | B-034 | ambiente de teste |
| Nagios XI | B-006, B-147 | acesso a uma instância de teste |
| Zabbix anterior ao 7.0 em servidor real | B-006 | saber se essas versões serão suportadas |
| Ações clicadas na janela, com Zabbix | B-006 | teste manual do dono |
| Dynatrace, GLPI, Rundeck, AWX, Jira e Teams reais | B-012, B-092, B-114, B-072, B-075 | ambiente de teste |
| Testar o envio pelo relato privado de falhas no GitHub, ativo desde a conferência de 2027-01-01 | B-004 | teste manual do dono |
| Contratar a pesquisa e o parecer da marca, com o [roteiro](MARCA.md#roteiro-da-liberação-b-014), e aprovar as diretrizes visuais | B-014, B-128 | dono e especialista |
| Proteger a branch padrão no GitHub: exigir PR e os jobs `test` e `audit` | B-033 | dono ativar no repositório |
| Fazer o roteiro da homologação em [DASHMANAGE-UI.md](DASHMANAGE-UI.md) e dizer o que ajustar | B-171 | uso real do dono |
| Remover o laboratório local de contêineres | B-006 | fim do 2E |

**Equivalência:** os IDs `B-nnn` não mudaram. 1A a 1D e 6A a 6E mantêm o tema; B-022 passou de 1D para 2D. As fases 0, 2, 3, 4, 5, 7, 8 e 9 foram divididas em pacotes. 10A a 10C não mudaram. BR virou BR-A (liberação), BR-B (plano) e BR-C (execução).

### Ordem
P0 comprovado → P1 de valor e suas dependências → P2 → P3. Na mesma prioridade, contam as dependências, depois o risco, o valor e o esforço.

- **Início:** 0A, depois 1A e 1B. Em seguida, 2A e 1C.
- **Correção crítica de conector:** vai para 2E quando houver risco comprovado. B-063 pode ser antecipado de 6A, sem novo item.
- **Fase 4 sem banco:** filtros, pesquisa e comentários usam os dados já carregados.
- **Histórico:** identidade e atualidade (2A e B-048) antes da persistência; persistência antes do dashboard; modelo de eventos antes da correlação.
- **IA e automação:** incidentes e autorização antes de remediação e de agentes.
- **Núcleo:** a separação da interface é gradual. Nenhuma refatoração completa é antecipada para atender a fase 10.

### Sequência do benchmark complementar
Sugestão de 2026-12-17 para os pacotes 5E, 6F, 6G, 6H, 7E e 8E ([D36](DECISOES.md#d36--benchmark-complementar-2026-12-17)). Desde então o dono autorizou 5E e 10B inteiros e partes de 6F, 7E e 8E, indicadas abaixo; o que não está indicado continua sem autorização (situação completa em [PACOTES.md](PACOTES.md)).

| Passo | Tema | Pacote ou itens |
|---|---|---|
| 1 | Contrato ITSM e escrita confirmada (feito, sem adaptador real) | 6F: B-140, B-142 |
| 2 | GLPI: leitura e vínculo, depois criação manual; saúde das integrações (feita) | 6F: B-141, B-157 |
| 3 | Clientes, triagem e acompanhamento (B-151 e B-146 feitos, B-145 em parte) | 8E |
| 4 | Reconciliação e ciclo automático de chamados | B-074 (parte do GLPI) e 6G |
| 5 | Nagios XI | 6H, quando houver instância de teste |
| 6 | Integrações corporativas | 6C (B-072, B-073, B-075, B-076, B-077, B-156) e 6D |
| 6a | Catálogo de sistemas de chamados, um por vez, na ordem em que houver conta de teste | 6I ([catálogo](ITSM-CATALOGO.md)) |
| 7 | Mapas importados e dependências (B-148 e B-150 em parte; B-149 adiado) | 7E |
| 8 | Sala de controle e demonstração (feito) | 5E |
| 9 | Grafana, serviço e distribuição de eventos (feito; serviço como tarefa agendada, sem contêiner) | 10B |
| 10 | Operação centralizada e multiusuário | 10C |

**Adaptações:** o B-142 veio do passo 4 para o 1, porque até a criação manual pode duplicar um chamado se a resposta se perder. O B-151 abre o passo 3, porque contadores e regras dependem do cliente. O 6H não depende dos passos 1 a 4 e pode ser antecipado.

### Ciclos evitados
| Relação | Solução |
|---|---|
| 8D ↔ 10C | 8D entrega simulação e avisos locais. Escalonamento compartilhado só depois de 10C. |
| 5D ↔ histórico de automações | 5D usa só o histórico de alertas. Os indicadores de automação (B-062) ficam em 8B. |
| 7D ↔ catálogo e histórico | 7D vem depois de 7C e de histórico suficiente de 5A. |
| 4C ↔ 7A | A árvore começa por monitor e host. O nível de sistema entra com o catálogo. |
| 6F ↔ 8E | O GLPI começa com uma entidade padrão; a entidade por cliente entra com o B-151. |
| 6G ↔ 8E | 8E mostra o chamado sem depender do ciclo automático; 6G usa as regras do B-146. |
| 4B ↔ 5A | Snooze e notas usam armazenamento local próprio, sem esperar o histórico. |

### Gates
Regras gerais de entrada e saída: [PACOTES.md](PACOTES.md#regras-de-todo-pacote). A validação segue [SEGURANCA.md](SEGURANCA.md#validação-de-cada-entrega). Terminar um pacote não autoriza o seguinte.

| Fase | Gate próprio |
|---|---|
| 0 | Inventário, testes e falhas preexistentes ligados a um commit |
| 1 | Segurança crítica verificável, sem regressão |
| 2 | Fonte fora do ar não causa falso OK nem crash; dado velho é sinalizado |
| 3 | Artefatos e testes rastreáveis |
| 4 | Uso atual preservado e melhoria verificável |
| 5 | Dados rastreáveis, com cobertura, retenção e migração |
| 6 | Contratos e mocks aprovados, autorização e transporte seguros. Escrita automática em ITSM só com o B-142 demonstrado |
| 7 | Originais preservados, agrupamento explicado, sem encerramento falso nem inibição indevida |
| 8 | Nenhuma escrita fora da política; resultado desconhecido não vira sucesso |
| 9 | Dados protegidos, resposta com evidência, núcleo no controle das ações |
| 10 | Desktop local compatível; concorrência e isolamento demonstrados |
| 11 | Nenhuma função, proteção ou informação perdida; a página atual fica disponível até o dono aprovar a nova |
| BR | Liberação jurídica e autorização do dono |

### Interface
Em 2026-12-21, o B-044 do 4B recebeu uma otimização para mensagens longas nos temas NOC e Classic. Medições no [histórico](HISTORICO.md#2026-12-21).

Primeiro a função e o contrato, depois a menor tela necessária, reaproveitando o que existe. Sem páginas vazias para módulos futuros e sem framework web (B-046), exceto no DashManage (D48). A central web DashManage (B-166) cobre todas as opções do menu; programas, arquivos e a importação de mapas ainda abrem a janela.

**Visual novo (fase 11; 11A, 11B e 11C feitos em 2026-12-22, 11D à espera do roteiro do dono, 11E com todas as páginas migradas, a anterior retirada e a janela sem autorização):** interface operacional calma para plantões longos, a partir do [pedido do dono](DASHMANAGE-UI.md). Ordem: diagnóstico e escolha (11A), base (11B), piloto só com Alertas (11C), homologação (11D) e, depois da aprovação, as demais páginas e a janela (11E). Com a [D48](DECISOES.md#d48--framework-web-no-dashmanage-2026-12-22) aceita, a regra "sem framework web" deixou de valer para o DashManage.

### Prioridades
**P0** bloqueio de segurança ou confiabilidade · **P1** alto valor ou pré-requisito · **P2** expansão · **P3** opcional ou futuro.

### Estados
A VERIFICAR, PROPOSTO, APROVADO, EM IMPLEMENTAÇÃO, IMPLEMENTADO, VALIDADO, PARCIAL, JÁ EXISTENTE, BLOQUEADO, DESCARTADO.

Os estados antigos, usados nas seções abaixo, correspondem a: *feito* → IMPLEMENTADO (VALIDADO só com evidência registrada); *em andamento* → EM IMPLEMENTAÇÃO; *proposto* → PROPOSTO; *ideia* → PROPOSTO ou A VERIFICAR.

---

As seções seguintes são o roadmap anterior, preservado. O que está pendente nelas tem o item correspondente indicado.

## Feito
- Enxugamento para Nagios e Zabbix, mais o conector Dynatrace experimental.
- Automação por scripts com regras YAML/JSON e `automation.log`.
- Variáveis `$STATUS$`/`$DURATION$` nas ações.
- Correção do downtime limitado a 2 h.
- Tema escuro NOC (ISA-101) com seletor em *Settings → Display*.
- Build Windows com PyInstaller como módulo.
- Aba *Integrations* para configurar MCP e Telegram.
- Downtime automático noturno por serviço e por GMUD com palavras-chave.
- Contagem de ocorrências com janela configurável e inclusão no texto copiado.
- Correção do foco dos diálogos ao reabrir a janela de alertas.

## Aguardando o oficial
- PR #1273 (downtime), #1274 (variáveis), #1275 (tema). Quando entrarem, remover a cópia própria do fork no próximo merge.

## Integração com agentes de IA (Claude Code, Codex, Antigravity)
Objetivo: qualquer pessoa que use o fork poder ligar o Nagstamon ao seu agente, sem depender de uma conta específica. Guia: `docs/fork/AGENTES-IA.md`.
1. **Feito:** servidor MCP (`nagstamon_mcp.py`) e API local (`agent_api.py`), com leitura e ações (acknowledge, downtime, recheck). A versão empacotada oferece `nagstamon.exe --mcp`.
2. **Feito:** arquivo `status.json` atualizado a cada coleta, mais `events.jsonl` com cada transição, desligados por padrão. (B-009)
3. **Feito:** webhook com POST JSON nas transições, com assinatura HMAC opcional. (B-010)

## Pendências conhecidas
- Aviso de QtMultimedia ao rodar pelo código-fonte: verificar se o som funciona no exe. (B-008)

## Ideias
- Issues do oficial que podiam afetar o fork (#1230, #1213, #1174, #1127 e #1103): conferidas em laboratório em 2026-12-15; só a #1230 se confirmou, e foi corrigida. (B-006, B-134)
