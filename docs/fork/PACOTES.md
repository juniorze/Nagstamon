# Pacotes de entrega

Cada pacote é a menor unidade que o dono pode autorizar. **Autorizados até 2026-12-20:** 0A, 1A a 1D, 2A a 2D, 4A, 4B, 4C, 5A a 5E, 6A, 6B, 7A, 7B, 7C, 8A, 8B, 8C, 8D, 10A e 10B, concluídos ou implementados; 2E, 3A, 6C, 6D (B-079; B-078 adiado), 6F, 6G, 6H, 6I, 7E e 8E, 7D (B-085 feito), 7E (B-148 e B-150 em parte; B-149 adiado), 8E (B-151, B-146 e parte do B-145) em parte. **Nenhum outro foi autorizado.** A ordem e os gates ficam no [ROADMAP.md](ROADMAP.md); os requisitos e critérios de aceite, no [BACKLOG.md](BACKLOG.md). Aqui ficam só o recorte, os riscos e a prova esperada.

## Regras de todo pacote
**Entrada**
- Autorização expressa do dono, citando o pacote e os IDs. Pode autorizar só parte dos itens.
- Pré-requisitos cumpridos com evidência, e [baseline](#0a--baseline-verificável) do commit de partida.
- Para pacotes com escrita em monitor: destino de teste definido. Produção é proibida em testes.

**Entrega vertical:** núcleo, menor exposição possível na interface atual, testes, documentação e migração quando houver.

**Saída**
- Critérios de aceite dos IDs demonstrados e registrados, sem falha nova na regressão.
- Perfil existente continua abrindo; rollback testado ou descrito.
- Backlog, histórico e, se couber, decisões atualizados. O próximo pacote não começa sozinho.

**Exigências por tipo**
| Tipo | Exigência |
|---|---|
| Escrita em monitor ou ITSM | autorização, escopo, idempotência, resultado desconhecido e dados velhos |
| Integração | simulação do serviço e contrato de capacidades |
| Interface | temas, tabela, bandeja, barra compacta e desempenho preservados |
| Histórico | cobertura, retenção e migração |
| Marca | cópia, migração, compatibilidade e retorno |

**Resultado de teste:** separar teste específico, regressão, pulado, falha preexistente, falha nova e não executado.

**Comandos de validação previstos** (não executados nesta etapa)
| Comando | Situação no projeto |
|---|---|
| `..\.venv\Scripts\python.exe -m pytest -q tests` | comando oficial do fork |
| `..\.venv\Scripts\python.exe -m pip check` | disponível com o pip |
| `pylint` | há `.pylintrc`; uso atual A VERIFICAR |
| `..\.venv\Scripts\ruff.exe check .` | regras em `ruff.toml`; obrigatório no CI (decisão D49) |
| `pip-audit` | só no CI (decisão D22) |
| smoke no Windows e revisão visual | manual, em perfil descartável |

Complexidade relativa do pacote: S, M ou L. Não é prazo.

## Primeiros pacotes recomendados
1. **0A** — concluído em 2026-12-14; resultado em [BASELINE.md](BASELINE.md).
2. **1A** — implementado em 2026-12-14; detalhes em B-015.
3. **1B** — implementado em 2026-12-14; detalhes em B-016.

Em seguida: 2A (falso OK) e 1C (acesso, segredos e scripts), implementados em 2026-12-14; no 1C falta ativar e testar o canal de segurança (B-004). **1D** foi implementado em 2026-12-14, com a decisão D17 sobre a escalada para `CRITICAL`. **2B** também, com a decisão D18 sobre redirecionamentos e espera, **2C**, com a D19 sobre o fim do processo, e **2D**, com a D20 sobre comandos sem resposta, heartbeat e watchdog.

## Fase 0

### 0A — Baseline verificável
- **Objetivo:** Ligar o estado atual a um commit, com testes e falhas conhecidas.
- **Itens:** B-131
- **Complexidade:** S
- **Exclusões:** corrigir falhas; criar testes; tocar em produção.
- **Pré-requisitos:** autorização para executar a suíte.
- **Risco e rollback:** nenhum; não altera arquivos do aplicativo.
- **Cenários de teste:** suíte `pytest` completa em perfil descartável, com contagem, pulos e falhas repetidas para separar instabilidade.
- **Resultado demonstrável:** relatório por commit: passou, falhou, pulou e não executado.

## Fase 1

### 1A — Sanitização de logs
- **Objetivo:** Nenhum segredo em registro.
- **Itens:** B-015
- **Complexidade:** M
- **Exclusões:** mudar formato ou destino dos logs; enviar logs.
- **Pré-requisitos:** 0A.
- **Risco e rollback:** log pobre demais; reverter o ponto único de mascaramento.
- **Cenários de teste:** segredos fictícios em dados aninhados, JSON inválido, URL, cabeçalho e exceção.
- **Resultado demonstrável:** log de diagnóstico com as fixtures, sem nenhum segredo.

### 1B — TLS
- **Objetivo:** Mesma política de conexão em todos os caminhos.
- **Itens:** B-016
- **Complexidade:** M
- **Exclusões:** mTLS; SSO; mudar a exceção já escolhida pelo usuário.
- **Pré-requisitos:** 0A.
- **Risco e rollback:** servidor com certificado inválido deixa de conectar; a exceção explícita permanece.
- **Cenários de teste:** servidor local com certificado válido, inválido e CA própria, em todos os métodos.
- **Resultado demonstrável:** matriz de caminhos por tipo de certificado.

### 1C — Acesso, segredos e scripts
- **Objetivo:** Autorizar por capacidade e proteger credenciais e execução.
- **Itens:** B-001, B-017, B-018, B-019, B-020, B-004
- **Complexidade:** L
- **Exclusões:** novos canais; novos conectores; editor de regras.
- **Pré-requisitos:** 0A; 1A.
- **Risco e rollback:** perda de senhas ou de automações; cópia do perfil e leitura do formato antigo.
- **Cenários de teste:** matriz de escopos, keyring simulado, replay, entradas hostis inofensivas e auditoria de dependências.
- **Resultado demonstrável:** operação sem permissão negada e auditada; perfil antigo abre.

### 1D — Downtime, GMUD e resultado das ações
- **Objetivo:** Ação com alvo, prazo e resultado corretos.
- **Itens:** B-002, B-005, B-021
- **Complexidade:** L
- **Exclusões:** ampliar regras; novos monitores; fila de escrita.
- **Pré-requisitos:** 0A; decisão do dono sobre a escalada para `CRITICAL`.
- **Risco e rollback:** downtime indevido; desligar a regra e voltar ao comportamento anterior.
- **Cenários de teste:** agravamento, virada de horário, sobreposição, escopo, resposta de erro e dados velhos.
- **Resultado demonstrável:** ação não suportada é recusada; janela e alvo conferem.

## Fase 2

### 2A — Estado da fonte e snapshots
- **Objetivo:** Falha nunca parece ausência de problema.
- **Itens:** B-024
- **Complexidade:** L
- **Exclusões:** histórico; modelo canônico completo.
- **Pré-requisitos:** 0A.
- **Risco e rollback:** contadores e cores mudam; voltar ao cálculo anterior.
- **Cenários de teste:** coleta boa, falha, vazio válido, filtro e recuperação, por conector.
- **Resultado demonstrável:** monitor simulado cai e os alertas permanecem, marcados como desatualizados.

### 2B — Polling e isolamento
- **Objetivo:** Um conector com defeito não afeta os outros.
- **Itens:** B-023, B-133
- **Complexidade:** L
- **Exclusões:** WebSocket; repetição de escrita.
- **Pré-requisitos:** 2A.
- **Risco e rollback:** muda o ciclo de coleta; voltar ao intervalo fixo.
- **Cenários de teste:** DNS, TLS, 401, 403, 429, 5xx, JSON inválido e resposta lenta.
- **Resultado demonstrável:** um servidor travado e os demais atualizando.

### 2C — Inicialização e encerramento
- **Objetivo:** Abrir e sair sem crash nem espera acumulada.
- **Itens:** B-025, B-026
- **Complexidade:** M
- **Exclusões:** headless; redesenho da janela.
- **Pré-requisitos:** 2B.
- **Risco e rollback:** perder gravação ao sair; manter o prazo anterior como reserva.
- **Cenários de teste:** 0, 1 e 20 servidores, acessíveis e sem resposta.
- **Resultado demonstrável:** tempo de saída estável com 20 servidores presos.

### 2D — Saúde do processo e idempotência
- **Objetivo:** Detectar parada e nunca repetir escrita às cegas.
- **Itens:** B-022, B-027, B-028
- **Complexidade:** L
- **Exclusões:** supervisor externo; reinício automático sem limite.
- **Pré-requisitos:** 1D; 2A; 2B.
- **Risco e rollback:** recuperação indevida; watchdog desligável.
- **Cenários de teste:** worker travado, resposta perdida, replay e dado velho.
- **Resultado demonstrável:** resposta perdida vira "desconhecido", sem segunda escrita.

### 2E — Compatibilidade crítica
- **Objetivo:** Confirmar ou descartar falhas conhecidas em versões atuais.
- **Itens:** B-006, B-013; correções descobertas: B-134 a B-139
- **Complexidade:** L
- **Exclusões:** recursos novos de conector.
- **Pré-requisitos:** 0A; ambiente de laboratório ou respostas gravadas.
- **Risco e rollback:** correção por versão afeta outra; isolar por versão.
- **Cenários de teste:** fixtures por versão; Telegram com bot e perfil de teste.
- **Resultado demonstrável:** matriz de versões com evidência.

## Fase 3

### 3A — Testes, CI e cadeia de suprimentos
- **Objetivo:** A mesma suíte local e no CI, com dependências auditadas.
- **Itens:** B-003, B-032, B-033
- **Complexidade:** M
- **Exclusões:** publicar release; atualização automática sem revisão.
- **Pré-requisitos:** 0A.
- **Risco e rollback:** CI vermelho por falha antiga; registrar, não esconder.
- **Cenários de teste:** contagem local contra CI, vulnerabilidade simulada e permissões.
- **Resultado demonstrável:** execução do CI no fork, ligada ao commit.

### 3B — Build, instalador e distribuição
- **Situação:** adiado pelo dono para o fim do roadmap (decisão D23).
- **Objetivo:** Pacote Windows verificável e reversível.
- **Itens:** B-008, B-029, B-030, B-031
- **Complexidade:** L
- **Exclusões:** assinatura sem certificado; publicação automática; nova marca.
- **Pré-requisitos:** 3A.
- **Risco e rollback:** atualização danifica perfil; instalador anterior e cópia do perfil.
- **Cenários de teste:** instalar, atualizar, voltar e remover em VM; áudio, temas e módulos Qt.
- **Resultado demonstrável:** portátil e instalador com SHA-256 e SBOM.

## Fase 4

### 4A — Pesquisa, filtros, comentários e tabela
- **Objetivo:** Achar e entender o alerta sem sair da tela.
- **Itens:** B-034, B-036, B-037, B-043, B-046
- **Complexidade:** L
- **Exclusões:** histórico; banco novo; workspaces.
- **Pré-requisitos:** 2A.
- **Risco e rollback:** filtro esconde alerta; limpar filtros e indicador sempre visível.
- **Cenários de teste:** 5 mil linhas, filtros combinados, seleção durante atualização, dois temas.
- **Resultado demonstrável:** busca com contagem de ocultos e comentário do monitor.

### 4B — Produtividade e detalhes
- **Objetivo:** Menos passos repetidos.
- **Itens:** B-038, B-041, B-042, B-007, B-039, B-040, B-044, B-045
- **Complexidade:** L
- **Exclusões:** estado compartilhado; ACK ou downtime pelo snooze.
- **Pré-requisitos:** 4A.
- **Risco e rollback:** preferências incompatíveis; manter chaves atuais e padrão.
- **Cenários de teste:** persistência, agravamento em snooze, conflito de atalhos e foco.
- **Resultado demonstrável:** filtro salvo reaplicado e detalhe aberto sem perder a seleção.

### 4C — Visões opcionais
- **Objetivo:** Inventário, árvore e métricas quando a fonte oferecer.
- **Itens:** B-035, B-061, B-090
- **Complexidade:** L
- **Exclusões:** coleta própria de métricas; catálogo de sistemas.
- **Pré-requisitos:** 2A; 4B para métricas no detalhe.
- **Risco e rollback:** carga no monitor; visões desligadas por padrão.
- **Cenários de teste:** fonte sem suporte, inventário grande e séries com lacunas.
- **Resultado demonstrável:** árvore por monitor e host, com desconhecido visível.

## Fase 5

### 5A — Eventos, persistência e timeline
- **Objetivo:** Guardar o que foi observado, com identidade e cobertura.
- **Itens:** B-048, B-049, B-050, B-051
- **Complexidade:** L
- **Exclusões:** dashboard; correlação; uso compartilhado.
- **Pré-requisitos:** 1A; 2A.
- **Risco e rollback:** banco corrompido ou coleta lenta; desligar o histórico e restaurar cópia.
- **Cenários de teste:** replay, reinício, migração, disco cheio e fonte fora do ar.
- **Resultado demonstrável:** timeline de um alerta após reiniciar, sem duplicar.

### 5B — Recorrência
- **Objetivo:** Mostrar o que mais reincide.
- **Itens:** B-055
- **Complexidade:** S
- **Exclusões:** previsão; causa raiz.
- **Pré-requisitos:** 5A.
- **Risco e rollback:** contagem enganosa; cobertura sempre visível.
- **Cenários de teste:** reaparições, revisões e período parcial.
- **Resultado demonstrável:** ranking que confere com os eventos.

### 5C — Prioridade, SLA, tempos e relatórios
- **Objetivo:** Medir a resposta e fechar o turno com dados.
- **Itens:** B-052, B-053, B-054, B-057, B-058, B-059
- **Complexidade:** L
- **Exclusões:** SLA contratual oficial; envio automático.
- **Pré-requisitos:** 5A.
- **Risco e rollback:** número mal interpretado; fórmula e cobertura junto do valor.
- **Cenários de teste:** calendário, fuso, casos abertos, lacunas e exportação segura.
- **Resultado demonstrável:** relatório de turno com totais conferidos.

### 5D — Agregações e dashboard
- **Objetivo:** Visão resumida e opcional.
- **Itens:** B-060, B-056
- **Complexidade:** L
- **Exclusões:** gráfico decorativo; substituir a tabela.
- **Pré-requisitos:** 5B; 5C.
- **Risco e rollback:** lentidão; janela separada e desligável.
- **Cenários de teste:** histórico grande, filtros e lacunas.
- **Resultado demonstrável:** dashboard que confere com as fixtures.

### 5E — Sala de controle e demonstração
- **Objetivo:** Mostrar o quadro na parede e demonstrar sem risco.
- **Itens:** B-152, B-153
- **Complexidade:** M
- **Exclusões:** ações na sala de controle; página web; dados reais.
- **Pré-requisitos:** 5D; 6F para chamados e integrações; B-151 para clientes.
- **Risco e rollback:** ação real na demonstração; caminho bloqueado por teste.
- **Cenários de teste:** rede e processos bloqueados, fonte parada e vários monitores.
- **Resultado demonstrável:** demonstração completa sem nenhuma conexão externa.

## Fase 6

### 6A — Conectores principais
- **Objetivo:** Zabbix e Dynatrace com contrato claro.
- **Itens:** B-012, B-063, B-064, B-065
- **Complexidade:** L
- **Exclusões:** conectores novos.
- **Pré-requisitos:** 1A; 1D; 2B; 2E.
- **Risco e rollback:** nomes ou severidade mudam; manter semântica anterior por opção.
- **Cenários de teste:** fixtures por versão, paginação, token inválido e permissão mínima.
- **Resultado demonstrável:** contrato de capacidades preenchido por conector.
- **Autorização:** em 2026-12-16 o dono pediu de 4 a 6 atividades que não dependessem dele; B-063, B-064 e B-065 foram implementados. B-012 aguardava ambiente; em 2026-12-20, com o endpoint conferido na documentação oficial, foi implementado com confirmação, o que conclui o 6A.

### 6B — Eventos, webhooks e entregas
- **Objetivo:** Entregar e receber eventos sem perda nem duplicação.
- **Itens:** B-009, B-010, B-066, B-067, B-068, B-069, B-070, B-071
- **Complexidade:** L
- **Exclusões:** porta externa automática; comando por webhook.
- **Pré-requisitos:** 1B; 1C; 2B; 5A; 5C só para B-067.
- **Risco e rollback:** rajada ou atraso; canal desligável e fila inspecionável.
- **Cenários de teste:** destino fora, replay, assinatura inválida, 429 e reinício.
- **Resultado demonstrável:** evento entregue uma vez após queda do destino.
- **Autorização:** em 2026-12-16 o dono pediu de 4 a 6 atividades que não dependessem dele; só o B-009 foi implementado. No mesmo dia pediu as próximas, nas mesmas condições: implementados B-010, B-066, B-067 e B-068. Em 2026-12-17 o dono autorizou o lote "Runbooks e entrada de alertas": implementados B-069, B-070 e B-071, o que conclui o pacote.

### 6C — ITSM e canais
- **Objetivo:** Chamado e aviso no lugar onde a equipe trabalha.
- **Itens:** B-072, B-075, B-073, B-074, B-076, B-077, B-156
- **Complexidade:** L
- **Exclusões:** fechar alerta por ticket; criação sem confirmação.
- **Pré-requisitos:** 2D; 6B; conta e licença autorizadas.
- **Risco e rollback:** chamado duplicado; desligar a integração mantém os vínculos.
- **Cenários de teste:** API simulada, permissão negada, 429 e resposta perdida.
- **Resultado demonstrável:** chamado criado uma vez, com vínculo preservado.
- **Autorização:** em 2026-12-20 o dono autorizou B-072 e B-075. Escolheu o Jira Cloud com token de API e o Teams por fluxo do Workflows. Os dois foram implementados. Depois autorizou B-073, B-074, B-076 e B-077: Slack por app com token de bot, e-mail por SMTP ou Microsoft Graph à escolha do usuário. Implementados. Em seguida autorizou o resto do 6C: B-074 completo e B-156, com o nome do operador lido do Graph.

### 6D — Autenticação corporativa
- **Objetivo:** SSO e certificado de cliente por conector.
- **Itens:** B-078, B-079
- **Complexidade:** L
- **Exclusões:** autenticação multiusuário do produto.
- **Pré-requisitos:** 1B; 1C; demanda confirmada.
- **Risco e rollback:** perda de acesso; método anterior preservado.
- **Cenários de teste:** provedor simulado, expiração, cancelamento e certificados.
- **Resultado demonstrável:** login e renovação com falhas legíveis.
- **Autorização:** 6D autorizado em 2026-12-20. B-079 implementado em PEM com chave sem senha, por decisão do dono. O B-078 (OIDC) foi adiado pelo dono, sem provedor de identidade para testar.

### 6E — Conectores experimentais
- **Objetivo:** Decidir por evidência se vale adotar.
- **Itens:** B-080, B-081, B-082
- **Complexidade:** L
- **Exclusões:** implementar conector; copiar código antigo.
- **Pré-requisitos:** contrato por conector (B-132); demanda.
- **Risco e rollback:** nenhum no estudo.
- **Cenários de teste:** fixture pública ou cedida.
- **Resultado demonstrável:** parecer: adotar, adiar ou descartar.

### 6F — Contrato ITSM e GLPI
- **Objetivo:** Ligar alerta e chamado com segurança, começando pela leitura.
- **Itens:** B-140, B-142, B-141, B-157
- **Complexidade:** L
- **Exclusões:** abertura, resolução e fechamento automáticos.
- **Pré-requisitos:** 2D; 6B; versão do GLPI confirmada e instância de teste autorizada.
- **Risco e rollback:** chamado duplicado; desligar mantém os vínculos.
- **Cenários de teste:** resposta perdida, sessão expirada, permissão negada e estado desconhecido.
- **Resultado demonstrável:** contrato aprovado, depois leitura e vínculo e, por fim, um chamado manual criado uma só vez.
- **Autorização:** B-140, B-142 e B-157 autorizados e feitos antes; B-141 autorizado e implementado em 2026-12-20. Sem GLPI real.

### 6G — Ciclo automático do chamado
- **Objetivo:** Abrir, atualizar, resolver e reabrir por política.
- **Itens:** B-143, B-144; parte do GLPI do B-074
- **Complexidade:** L
- **Exclusões:** ligar por padrão; fechar por falha do monitor ou recurso ausente.
- **Pré-requisitos:** 6F com o gate do B-142 demonstrado; B-146 para as regras.
- **Risco e rollback:** chamados em massa ou fechamento falso; simulação, teto e desligamento geral.
- **Cenários de teste:** tempestade, fonte velha, reinício, reabertura recusada e alteração externa.
- **Resultado demonstrável:** ciclo completo em laboratório, sem duplicata nem fechamento indevido.
- **Autorização:** B-143 e B-144 autorizados em 2026-12-20; para o B-144, o dono escolheu *propõe e alguém confirma*. Implementados: abertura com simulação, teto e prioridade; comentário quando piora; resolver, fechar, reabrir e chamado novo só propostos e confirmados. O B-143 foi completado depois, com cliente, incidente e fatos nos comentários.

### 6H — Nagios XI
- **Objetivo:** Ler o Nagios XI pela API dele.
- **Itens:** B-147
- **Complexidade:** L
- **Exclusões:** mudar o conector do Nagios Core.
- **Pré-requisitos:** 2B; instância de teste do XI.
- **Risco e rollback:** regressão no Core; tipo de servidor separado.
- **Cenários de teste:** respostas gravadas por versão, página parcial e chave inválida.
- **Resultado demonstrável:** problemas do XI iguais aos da interface dele, só leitura primeiro.
- **Autorização:** B-147 autorizado em 2026-12-20, só leitura. Implementado em parte, testado com respostas simuladas; comandos depois de validar com um XI real.

## Fase 7

### 6I — Catálogo de sistemas de chamados
- **Objetivo:** Ligar o alerta ao sistema de chamados de cada equipe, um adaptador de cada vez.
- **Itens:** B-158, B-159, B-160, B-161, B-162, B-163, B-164 (Jira, ServiceNow e GLPI seguem em 6C e 6F)
- **Complexidade:** L no total; cada adaptador é autorizado e entregue sozinho, como um pacote próprio.
- **Exclusões:** abertura automática, anexos, chat e base de conhecimento; MCP do fabricante como caminho de escrita.
- **Pré-requisitos:** B-140, B-142 e B-157 (feitos); conta e instância de teste autorizadas para o sistema escolhido; documentação oficial conferida na data.
- **Risco e rollback:** chamado duplicado ou credencial exposta; desligar mantém os vínculos e o registro de escritas.
- **Cenários de teste:** suíte de contrato, resposta perdida, 401, 403, 429, estado não mapeado e texto hostil.
- **Resultado demonstrável:** chamado lido, vinculado e, depois, criado uma só vez na instância de teste.
- **Autorização:** o dono autorizou os sete juntos em 2026-12-20. Implementados como experimentais, testados só contra simulações; cada um ainda precisa de uma instância de teste.

### 7A — Normalização, catálogo e tags
- **Objetivo:** Dar nome comum aos mesmos sistemas.
- **Itens:** B-091, B-093, B-088
- **Complexidade:** L
- **Exclusões:** CMDB obrigatória; correlação automática.
- **Pré-requisitos:** 5A.
- **Risco e rollback:** cadastro errado; tags e catálogo não alteram o monitor.
- **Cenários de teste:** apelido repetido, colisão de tag e ambientes distintos.
- **Resultado demonstrável:** um sistema ligado a dois monitores.
- **Autorização:** em 2026-12-16 o dono pediu mais 5 ou 6 atividades já definidas que não dependessem dele; só o B-088 foi implementado. Em 2026-12-17 pediu o máximo possível, nas mesmas condições: implementados B-091 e B-093, o que conclui o pacote.

### 7B — Deduplicação e correlação
- **Objetivo:** Agrupar por regra explicável e reversível.
- **Itens:** B-083, B-084, B-086
- **Complexidade:** L
- **Exclusões:** IA; causa raiz; encerrar alerta na fonte.
- **Pré-requisitos:** 6B; 7A.
- **Risco e rollback:** associação errada; desfazer ou desligar o agrupamento.
- **Cenários de teste:** replay, ordem trocada, rajada e produção contra homologação.
- **Resultado demonstrável:** incidente com motivo e originais.
- **Autorização:** em 2026-12-17 o dono pediu o máximo de demandas que não dependessem dele; implementados B-083, B-084 e B-086.

### 7C — Contexto, topologia e impacto
- **Objetivo:** Relacionar mudanças, dependências e processos.
- **Itens:** B-095, B-087, B-092, B-094, B-096, B-097, B-098
- **Complexidade:** L
- **Exclusões:** declarar causa; alterar a CMDB.
- **Pré-requisitos:** 7B; fonte autorizada.
- **Risco e rollback:** inibição indevida; regra com prazo e anulação.
- **Cenários de teste:** ciclo, nó ausente, janela no limite e fonte velha.
- **Resultado demonstrável:** GMUD ou deploy indicado como coincidência, com evidência.
- **Autorização:** em 2026-12-17 o dono pediu o máximo de demandas que não dependessem dele; implementados B-087, B-095, B-097 e B-098; B-094 parcial. Em 2026-12-17 o dono autorizou o lote "Plantão, mapa, deploys e encadeamento": implementados B-094 e B-096. Em 2026-12-20 o dono escolheu o GLPI como fonte, e o B-092 foi implementado, o que conclui o 7C.

### 7D — Causa provável e semelhantes
- **Objetivo:** Sugerir hipóteses com evidência.
- **Itens:** B-085, B-089
- **Complexidade:** L
- **Exclusões:** ação automática; certeza.
- **Pré-requisitos:** 7C; histórico suficiente de 5A.
- **Risco e rollback:** confiança indevida; hipótese rotulada e corrigível.
- **Cenários de teste:** causa conhecida, ambígua e ausente.
- **Resultado demonstrável:** hipótese com sinais e alternativas.
- **Autorização:** em 2026-12-17 o dono pediu o máximo de demandas que não dependessem dele; implementado só o B-089. O B-085 espera histórico real suficiente.

### 7E — Mapas importados e dependências nativas
- **Objetivo:** Aproveitar mapas e relações que já existem.
- **Itens:** B-148, B-150, B-149
- **Complexidade:** L
- **Exclusões:** executar conteúdo do arquivo; confirmar causa; OCR sem revisão.
- **Pré-requisitos:** 7C; B-151; auditoria da dependência para o OCR.
- **Risco e rollback:** arquivo hostil ou relação errada; remover a importação restaura o mapa.
- **Cenários de teste:** SVG hostil, ciclo, relação velha e nomes repetidos.
- **Resultado demonstrável:** mapa NagVis importado com estados atuais e pendências listadas.

## Fase 8

### 8A — Runbooks, simulação e aprovação
- **Objetivo:** Preparar a ação com segurança, sem executar.
- **Itens:** B-011, B-106, B-108, B-115, B-107
- **Complexidade:** L
- **Exclusões:** encadeamento; plataforma externa.
- **Pré-requisitos:** 1C; 2D.
- **Risco e rollback:** regras antigas rejeitadas; formato atual continua válido.
- **Cenários de teste:** `dry_run`, parâmetro alterado, aprovação vencida e replay.
- **Resultado demonstrável:** plano aprovado e simulado, sem nenhum efeito externo.
- **Autorização:** em 2026-12-16 o dono pediu de 4 a 6 atividades que não dependessem dele; só o B-011 foi implementado. Em 2026-12-17 o dono autorizou o lote "Runbooks e entrada de alertas": implementados B-106, B-107, B-108 e B-115, o que conclui o pacote.

### 8B — Execução governada e validação
- **Objetivo:** Executar com limites e provar a recuperação.
- **Itens:** B-110, B-111, B-112, B-113, B-062, B-109, B-114
- **Complexidade:** L
- **Exclusões:** autonomia por IA; repetir ação às cegas.
- **Pré-requisitos:** 1B; 5A; 8A.
- **Risco e rollback:** ação em cascata; desligamento geral e circuit breaker.
- **Autorização:** em 2026-12-16 o dono pediu mais 5 ou 6 atividades já definidas que não dependessem dele; implementados B-110, B-111, B-112, B-113 e B-062. O pré-requisito 8A foi concluído depois, em 2026-12-17. Em 2026-12-17 o dono autorizou o lote "Plantão, mapa, deploys e encadeamento": implementado o B-109. Em 2026-12-20 o B-114 foi implementado como passo de runbook, o que conclui o 8B.
- **Cenários de teste:** passo falho, disputa pelo alvo, crash e recuperação ausente.
- **Resultado demonstrável:** execução com etapas, resultado e recuperação verificada.

### 8C — Gestão local do incidente
- **Objetivo:** Acompanhar, passar o turno e documentar.
- **Itens:** B-102, B-103, B-099, B-104, B-105, B-174, B-175
- **Complexidade:** L
- **Exclusões:** estado compartilhado.
- **Pré-requisitos:** 5A; 5C; 6B para comunicados.
- **Risco e rollback:** parecer compartilhado; aviso de modo local.
- **Cenários de teste:** reinício, versão do checklist e conteúdo sensível.
- **Resultado demonstrável:** passagem de turno exportada com as pendências.
- **Autorização:** em 2026-12-16 o dono pediu as próximas atividades já definidas que não dependessem dele; implementados B-099 e B-102. Em 2026-12-17, nas mesmas condições, B-103, B-104 e B-105, o que conclui o pacote. Em 2026-12-22, B-174 e B-175, a partir de um comentário no LinkedIn.

### 8D — Plantão e escalonamento
- **Objetivo:** Avisar a pessoa certa no prazo.
- **Itens:** B-100, B-101
- **Complexidade:** L
- **Exclusões:** prometer colaboração confiável sem 10C.
- **Pré-requisitos:** 6B; 7C.
- **Risco e rollback:** aviso errado; destino reserva.
- **Cenários de teste:** feriado, lacuna, fuso e destinatário fora.
- **Resultado demonstrável:** simulação local; uso compartilhado só depois de 10C.
- **Autorização:** em 2026-12-17 o dono autorizou o lote "Plantão, mapa, deploys e encadeamento": implementados B-100 e B-101, só locais, o que conclui o pacote.

### 8E — Triagem operacional e clientes
- **Objetivo:** Mostrar em que etapa está cada problema, por cliente.
- **Itens:** B-151, B-145, B-146, B-165, B-166; extensões de B-054, B-060 e B-099
- **Complexidade:** L
- **Exclusões:** mudar o monitor por mudança de etapa; prometer uso compartilhado.
- **Pré-requisitos:** 5D; 7A; 8C.
- **Risco e rollback:** confundir atendimento com estado técnico; tudo desligável, sem tocar no monitor.
- **Cenários de teste:** nova ocorrência, reinício, colisão de clientes e conflito de regras.
- **Resultado demonstrável:** fila por etapa e cliente, com tempos sem atendimento conferidos.

## Fase 9

### 9A — Governança, modelo e conhecimento locais
- **Objetivo:** IA local com evidência e controle.
- **Itens:** B-121, B-117, B-120
- **Complexidade:** L
- **Exclusões:** nuvem; agentes com escrita; ajuste de pesos.
- **Pré-requisitos:** 1B; 1C; 8A.
- **Risco e rollback:** vazamento ou conteúdo velho; desligar e apagar o índice.
- **Cenários de teste:** acesso negado, documento removido, conflito e conteúdo hostil.
- **Resultado demonstrável:** resposta com documento e versão, ou insuficiência declarada.

### 9B — Assistente e sugestões
- **Objetivo:** Ajudar no alerta, sem agir.
- **Itens:** B-116, B-118
- **Complexidade:** L
- **Exclusões:** execução direta; envio externo.
- **Pré-requisitos:** 4B; 8A; 9A.
- **Risco e rollback:** confiança indevida; desligado por padrão.
- **Cenários de teste:** modelo fora do ar, falta de evidência e injeção.
- **Resultado demonstrável:** sugestão com fonte, risco e aprovação humana.

### 9C — Provedores externos e agentes
- **Objetivo:** Opções externas e agentes sob o núcleo.
- **Itens:** B-120 (provedores externos), B-121 (agentes com escrita)
- **Complexidade:** L
- **Exclusões:** troca automática de local para nuvem; escrita sem aprovação.
- **Pré-requisitos:** 9A; 8B; autorização corporativa.
- **Risco e rollback:** envio de dados; opt-in revogável.
- **Cenários de teste:** opt-in ausente, limite de consumo, laço e ferramenta negada.
- **Resultado demonstrável:** nenhum dado sai sem opt-in; ação negada é auditada.

### 9D — Análise preventiva
- **Objetivo:** Indicar padrões para investigação.
- **Itens:** B-119
- **Complexidade:** L
- **Exclusões:** previsão garantida; ação autônoma.
- **Pré-requisitos:** 5B; histórico suficiente.
- **Risco e rollback:** alarme falso; desligável.
- **Cenários de teste:** avaliação em período separado.
- **Resultado demonstrável:** sugestões com falsos positivos medidos.

## Fase 10

### 10A — Núcleo headless e API
- **Objetivo:** Coletar e servir dados sem interface.
- **Itens:** B-122, B-123
- **Complexidade:** L
- **Exclusões:** reescrever a interface; serviço em rede.
- **Pré-requisitos:** 2C; 5A; 6B.
- **Risco e rollback:** regressão no desktop; entrega gradual.
- **Cenários de teste:** ambiente sem Qt gráfico e contrato da API.
- **Resultado demonstrável:** coleta e API ativas sem interface; desktop igual.
- **Autorização:** em 2026-12-17 o dono autorizou o lote "Núcleo headless e API"; implementados B-122 e B-123, o que conclui o pacote.

### 10B — Grafana, serviço e contêiner
- **Objetivo:** Formas opcionais de execução.
- **Itens:** B-124, B-125, B-154
- **Complexidade:** L
- **Exclusões:** tornar servidor obrigatório.
- **Pré-requisitos:** 2D; 10A.
- **Risco e rollback:** keyring em outra conta; voltar ao desktop.
- **Cenários de teste:** reinício forçado, atualização e dado velho.
- **Resultado demonstrável:** serviço reinicia sem repetir comando.

### 10C — Centralização e multiusuário
- **Objetivo:** Estado compartilhado com autoridade central.
- **Itens:** B-126, B-155, B-127
- **Complexidade:** L
- **Exclusões:** SQLite em rede; publicação sem aprovação.
- **Pré-requisitos:** 8C; 10A; demanda confirmada.
- **Risco e rollback:** perda ou mistura de dados; cópia, restauração e modo local.
- **Cenários de teste:** concorrência, isolamento, acesso negado e queda.
- **Resultado demonstrável:** dois usuários no mesmo incidente, sem conflito perdido.

## Fase 11

Visual novo do DashManage. Pedido completo, análise e divergências: [DASHMANAGE-UI.md](DASHMANAGE-UI.md).

### 11A — Diagnóstico e decisão visual
- **Objetivo:** Escolher o caminho visual e a tecnologia com evidência.
- **Itens:** B-167
- **Complexidade:** M
- **Exclusões:** qualquer mudança no produto; instalar dependências.
- **Pré-requisitos:** B-166 aprovado pelo dono.
- **Risco e rollback:** decidir por estética; a matriz dá 10% à identidade visual.
- **Cenários de teste:** medições da página atual, com dados fictícios.
- **Resultado demonstrável:** três propostas, matriz e D48 para o dono decidir.
- **Autorização:** dada pelo dono em 2026-12-22. Concluído no mesmo dia.

### 11B — Base do frontend e Design System
- **Objetivo:** Ter a base visual pronta, sem trocar nenhuma página.
- **Itens:** B-168
- **Complexidade:** L
- **Exclusões:** trocar a página padrão; afrouxar a política de conteúdo; exigir Node.js de quem usa.
- **Pré-requisitos:** 11A; D48 aceita.
- **Risco e rollback:** dependências vulneráveis ou incompatíveis; apagar a pasta do frontend e seguir com a página atual.
- **Cenários de teste:** sem internet, política de conteúdo, contraste e auditoria.
- **Resultado demonstrável:** amostra dos componentes aberta pelo Nagstamon real.
- **Autorização:** dada pelo dono em 2026-12-22, com a D48. Implementado no mesmo dia.

### 11C — Página piloto de Alertas
- **Objetivo:** Triagem no visual novo, ao lado da página atual.
- **Itens:** B-169, B-170
- **Complexidade:** L
- **Exclusões:** demais páginas; ações novas; mudar estado de monitor.
- **Pré-requisitos:** 11B.
- **Risco e rollback:** ação no alerta errado durante a atualização; voltar à página atual.
- **Cenários de teste:** 10 mil alertas, rajadas, queda de conexão, teclado e texto malicioso.
- **Resultado demonstrável:** as duas páginas abertas com os mesmos alertas.
- **Autorização:** B-169 pedido pelo dono em 2026-12-22 e implementado no mesmo dia. B-170 autorizado pelo dono no mesmo dia, depois de usar o piloto, e implementado.

### 11D — Homologação do visual novo
- **Objetivo:** Provar que o visual novo serve ao plantão.
- **Itens:** B-171
- **Complexidade:** M
- **Exclusões:** expandir antes da aprovação.
- **Pré-requisitos:** 11C.
- **Risco e rollback:** aprovar sem uso real; manter as duas páginas até o dono decidir.
- **Cenários de teste:** comparação nas mesmas condições e operação prolongada.
- **Resultado demonstrável:** relatório com medições e o que não foi testado.
- **Autorização:** dada pelo dono em 2026-12-22. Parte automática feita no mesmo dia; falta o roteiro do dono.

### 11E — Expansão e janela
- **Objetivo:** Uma aparência só em toda a central e, por opção, na janela.
- **Itens:** B-172, B-173
- **Complexidade:** L
- **Exclusões:** retirar a janela atual.
- **Pré-requisitos:** 11D aprovado.
- **Risco e rollback:** perder função em formulário; cada página volta sozinha.
- **Cenários de teste:** os testes atuais das páginas, falha do WebEngine e memória.
- **Resultado demonstrável:** cada página aprovada pelo dono.
- **Autorização:** B-172 pedido pelo dono em 2026-12-22, com todas as páginas de uma vez e, depois, sem a página anterior. B-173 sem autorização.

## BR — Identidade e marca

### BR-A — Liberação do nome
- **Objetivo:** Saber se o nome pode ser adotado.
- **Itens:** B-014
- **Complexidade:** L
- **Exclusões:** registro ou compra; adoção pública.
- **Pré-requisitos:** autorização para a pesquisa e especialista.
- **Risco e rollback:** nenhum no aplicativo.
- **Cenários de teste:** não se aplica.
- **Resultado demonstrável:** parecer e decisão do dono.

### BR-B — Diretrizes e plano de migração
- **Objetivo:** Planejar a troca sem executá-la.
- **Itens:** B-128, B-129
- **Complexidade:** L
- **Exclusões:** logotipo em produção; trocar nomes.
- **Pré-requisitos:** BR-A; 3B para o plano de migração.
- **Risco e rollback:** nenhum, pois é só plano.
- **Cenários de teste:** revisão do inventário e da acessibilidade.
- **Resultado demonstrável:** inventário, apelidos, migração e retorno descritos.

### BR-C — Migração técnica e publicação
- **Objetivo:** Trocar o nome sem quebrar perfis.
- **Itens:** B-130; B-129 (execução)
- **Complexidade:** M
- **Exclusões:** sugerir endosso do oficial; apagar créditos.
- **Pré-requisitos:** BR-A com parecer favorável; BR-B; 3B; autorização expressa.
- **Risco e rollback:** perda de perfil ou links; cópia e versão anterior.
- **Cenários de teste:** perfil antigo, retorno, keyring, MCP e links.
- **Resultado demonstrável:** perfil abre nas duas versões.

## Itens transversais
- **B-047** (preservar os recursos atuais) entra na regressão de todo pacote.
- **B-132** (contrato por conector) é preenchido conforme cada conector é tocado e é exigido antes de 6E.
