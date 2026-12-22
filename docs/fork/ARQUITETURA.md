# Arquitetura

Inspeção de leitura em 2026-12-13, branch `feature/nagios-zabbix-automation`, HEAD `417bd3e1`. Nenhum teste foi executado nessa inspeção. A tabela foi atualizada nas entregas seguintes; última revisão em 2026-12-17. A estrutura geral do código está no [`AGENTS.md`](../../AGENTS.md), e o mapa de arquivos do fork, no [`FORK.md`](../../FORK.md).

## Stack
Python 3.14 e PyQt6 6.12 no Windows 11, que é a plataforma principal. Roda pelo código-fonte; o pacote Windows fica para o fim (decisão D23). A compatibilidade herdada com Linux, macOS e Qt5 deve ser preservada onde existe; o fork ainda não a verificou (A VERIFICAR).

## Capacidades confirmadas
"IMPLEMENTADO" significa presente no código deste HEAD. "PARCIAL" indica limite relevante.

| Capacidade | Estado | Evidência | Limites conhecidos |
|---|---|---|---|
| Nagios | IMPLEMENTADO | `servers/Nagios.py` | Conferido no 4.5.11 e no 4.5.15 (B-134); Nagios XI não conferido |
| Zabbix | IMPLEMENTADO | `servers/Zabbix.py` | Sem recheck; 7.0 e 7.4 conferidos em laboratório (B-006); Zabbix real ainda não |
| Zabbix ProblemBased | PARCIAL | `servers/ZabbixProblemBased.py` | Só leitura: não oferece ações no menu |
| Dynatrace | PARCIAL (experimental) | `servers/Dynatrace.py`, `test_dynatrace.py` | Reconhecer publica um comentário; sem recheck, downtime ou fechamento |
| Temas NOC e clássico | IMPLEMENTADO | `qui/theme.py`, `test_theme.py` | A troca completa exige reiniciar |
| Colunas e ordenação | IMPLEMENTADO | `table_columns.py`, `test_table_columns.py` | — |
| Ocorrências | IMPLEMENTADO | `alert_occurrences.py`, `test_alert_occurrences.py` | Conta só o que foi observado com o aplicativo aberto; janela de 1 a 720 h |
| Duração do downtime | IMPLEMENTADO | `helpers.py`, `test_downtime.py` | Depende de reconhecer o formato de data do monitor |
| Downtime noturno | IMPLEMENTADO | `automatic_downtime.py`, `test_automatic_downtime.py` | Só Nagios, só serviços em `WARNING`, uma regra por perfil |
| Downtime por GMUD | IMPLEMENTADO | idem | Só Nagios, três cadastros, `WARNING` e `CRITICAL` |
| Ações com `$STATUS$` e `$DURATION$` | IMPLEMENTADO | `qui/widgets/treeview.py` | — |
| Automação por scripts | IMPLEMENTADO | `automation.py`, `automation_runs.py`, `test_automation.py`, `test_automation_runs.py` | Sem aprovação antes de executar; a simulação e as pausas são opcionais |
| Telegram | IMPLEMENTADO | `telegram_bot.py`, `test_telegram_bot.py` | Testado só com transporte simulado; bot real A VERIFICAR |
| Runbooks, aprovação e diagnóstico | IMPLEMENTADO | `runbooks.py`, `approvals.py`, `diagnostics.py`, `test_runbooks.py` | Execução desligada por padrão; só testado com monitor simulado |
| Entrada de alertas e eventos | IMPLEMENTADO | `inbound.py`, `servers/External.py`, `test_inbound.py` | Só 127.0.0.1; só testado com emissor simulado |
| Entregas e webhook | IMPLEMENTADO | `deliveries.py`, `webhook.py`, `notifier.py`, `test_deliveries.py` | Entrega ao menos uma vez; testado só com servidor local simulado |
| Plantão e escalonamento | IMPLEMENTADO | `oncall.py`, `notifier.py`, `test_oncall.py` | Só local; avisos só testados com fila simulada |
| Passos encadeados | IMPLEMENTADO | `chains.py`, `test_chains.py` | Só testado com monitor simulado |
| Origem do alerta e hipóteses descartadas | IMPLEMENTADO | `alert_evidence.py`, `history.py`, `test_alert_evidence.py` | Só coincidência no tempo, nunca causa |
| Deploys e mapa de sistemas | IMPLEMENTADO | `deploys.py`, `system_map.py`, `test_inbound.py`, `test_system_map.py` | Só o que está no catálogo |
| Sistemas e incidentes | IMPLEMENTADO | `catalog.py`, `incidents.py`, `incident_documents.py`, `incident_context.py`, `catalog_check.py`, `test_catalog.py`, `test_incidents.py`, `test_incident_documents.py` | Só local; agrupa apenas o que está no catálogo |
| Execução sem janela | IMPLEMENTADO | `headless.py`, `nagstamon_headless.py`, `test_headless.py` | Só testado no Windows e com monitores simulados; a configuração é feita no desktop |
| DashManage, central web | PARCIAL | `web_panel.py`, `web_events.py`, `web_view.py`, `test_web_events.py`, `web_pages.py`, `web_forms.py`, `qui/web_panel.py`, `qui/web_settings.py`, `qui/web_monitors.py`, `web/` (código), `resources/web/` (gerado), `test_web_page.py`, `test_web_panel.py`, `test_web_pages.py`, `test_web_forms.py`, `test_web_settings.py` | Programas, arquivos e a importação de mapas ficam nas janelas; exige o aplicativo aberto com janela; não testado com monitor real |
| API local e MCP | IMPLEMENTADO | `agent_api.py`, `api_contract.py`, `nagstamon_mcp.py`, `test_agent_api.py`, `test_api_contract.py` | Exige o aplicativo aberto, com ou sem janela; o resultado das ações manuais não é confirmado no monitor |

### Divergências encontradas em 2026-12-13
- **Resultado das ações:** API, MCP e Telegram respondem sucesso quando a chamada ao conector termina sem erro, mesmo que o conector não ofereça aquela ação (por exemplo, recheck no Zabbix). **Resolvido:** B-002 e B-022 no [backlog](BACKLOG.md).
- **CI:** o workflow usa `unittest`, que não coleta as funções de teste no estilo `pytest`, maioria nos arquivos do fork. **Resolvido:** `fork-ci.yml` roda a suíte com `pytest` no Windows (B-003).
- **Contribuições ao oficial:** os PRs #1273, #1274 e #1275 continuavam abertos em 2026-12-17.

## Componentes atuais
```
Nagios / Zabbix / Dynatrace
   │ polling
servers/*  (GenericServer: coleta, filtros, ações)
   ├─▶ alert_occurrences.py   ─▶ SQLite do perfil
   ├─▶ automatic_downtime.py  ─┐
   ├─▶ automation.py ─▶ scripts │
   ▼                            ▼
estado em memória ◀── agent_api.run_action ◀── API local ◀── MCP
   │                            ▲
   ▼                            └── telegram_bot.py
qui/*  (bandeja, barra, janela de alertas, diálogos)
```
Registros locais: `agent_actions.log` (ações), `automation.log` (scripts), `automation_runs.sqlite3` (execuções e regras em pausa) e `alert_history.sqlite3` (histórico de alertas e tempo observado, `history.py`). Opcionais, para outros programas: `status.json` e `events.jsonl` (`status_files.py`). Runbooks ficam em `runbooks.json` e alertas recebidos, em `inbound_alerts.json`. Deploys ficam em `deploys.json`, a escala em `oncall.json` e o que foi escalonado em `escalations.json`. As mensagens de Telegram e webhook passam pela fila `deliveries.sqlite3` (`deliveries.py`). O que cada conector lê e escreve está em [CONECTORES.md](CONECTORES.md). Relatórios, tempos e SLA saem só dele, pelos casos de `alert_cases.py`.

## Diretrizes permanentes
Valem para toda evolução futura. Não autorizam implementação.

### Interface
- Manter desktop local, barra compacta, bandeja, janela de status e configurações. Evoluir aos poucos; telas e colunas novas só para expor capacidade real.
- Preservar temas, acessibilidade (texto além da cor), responsividade e o fluxo de trabalho do analista.

### Estrutura
- Domínio antes da apresentação, orientado a eventos e pronto para webhooks.
- Separar aos poucos: adaptadores de monitores, contrato de capacidades, ingestão e snapshots, normalização, identidade de eventos, persistência, regras e correlação, notificações, execução de ações, API/MCP e apresentação. Só separar onde houver benefício mensurável, sem refatoração integral.
- Cada adaptador declara o que lê, o que escreve e suas limitações. Não presumir que todos suportam as mesmas ações.
- Rede, microsserviços, broker, Docker e plataformas externas nunca são pré-requisito do desktop. Integrações como n8n, Power Automate, AWX e Rundeck são adaptadores opcionais, avaliados por demanda e licença.
- Preservar contratos e configurações existentes.

### Modelo canônico de evento (planejado)
- **Campos:** origem e ID nativo; ambiente, instância e site; host e serviço; estado técnico; prioridade de negócio, separada do estado; horário da fonte e da observação; atualidade do dado; mensagem, flags e labels; vínculo com incidente ou chamado; qualidade.
- Identidade estável, ciclo de vida e revisão do conteúdo são conceitos separados.
- Deduplicação, idempotência e replay controlado.
- Consulta que falhou, veio vazia ou foi filtrada nunca vira OK sem evidência. O último snapshot válido é preservado, e a lacuna de observação fica explícita.

### Atendimento e ITSM (contrato pronto, adaptadores planejados)
- Três estados independentes por incidente: técnico (do monitor), atendimento (da equipe) e chamado (do ITSM, normalizado e nativo). Nenhum é deduzido dos outros sem política. (B-140, B-145)
- Adaptadores de ITSM ficam separados dos de monitor e declaram capacidades (`itsm.py`). A escrita tem registro próprio em `itsm_writes.sqlite3`, separado da fila de avisos, porque não pode ser repetida às cegas: identidade, marca, releitura e reconciliação (`itsm_writes.py`). (B-140, B-142)
- No modo central, avaliar restrição única, *transactional outbox* e coordenação de workers antes de ter mais de um processo escrevendo. (B-126)

### Persistência
- SQLite é o candidato para histórico local: transações, índices, migração reversível ou com backup, limite de tamanho e retenção configurável.
- Uso compartilhado exige autoridade central, concorrência, autorização e segregação. Um SQLite em pasta de rede não atende.

### Automação e escrita
- Fluxo: detectar → diagnosticar (só leitura) → planejar → autorizar conforme o risco → executar com limites → recheck → validar a recuperação → auditar.
- A confirmação obrigatória é verificada no núcleo, não só na interface ou no agente.
- Resultados possíveis: confirmado, falhou, desconhecido e cancelado. Ação que altera estado não é repetida às cegas.

### IA
- Opcional, sem enviar dados a provedores externos por padrão. Causa sugerida é hipótese, não certeza.
- RAG local com curadoria, proveniência, versão, controle de acesso e evidências. Sem treinamento automático de pesos.
- Logs, documentos, alertas e respostas de ferramentas são dados não confiáveis, nunca instruções.

### Privacidade
- Alertas e configurações podem conter dados corporativos: coletar o mínimo, sanitizar logs e exportações e definir retenção e acesso.
- Exemplos não usam credenciais nem identificadores reais. Telemetria, se um dia proposta, só com opt-in.
