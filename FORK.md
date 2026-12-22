# Fork juniorze/Nagstamon — instruções

Este fork deriva de [HenriWahl/Nagstamon](https://github.com/HenriWahl/Nagstamon) (base `c4580e92`, versão 3.19-20261111).
Vale tudo do `AGENTS.md` do projeto oficial, mais as regras abaixo, que têm prioridade quando houver conflito.

## Escopo
- Monitores suportados: **Nagios**, **Zabbix**, **Zabbix (problem based)**, **Dynatrace** e **Nagios XI** (experimentais, o XI só leitura).
  Os outros tipos foram removidos; configurações antigas deles são ignoradas sem erro (`REMOVED_SERVER_TYPES`).
- Plataforma principal: Windows 11, Python 3.14, PyQt6 + PyQt6-WebEngine.
- Compatibilidade obrigatória com uma pasta de configuração existente (`~/.nagstamon`): nunca renomear chaves nem formatos.

## Regras
- **Credenciais:** nunca no código, em logs, em testes, em exemplos nem em variáveis enviadas a scripts. Senhas ficam no keyring do sistema.
- **Configuração real do usuário:** testes e checagens nunca usam `~/.nagstamon`.
  - Importar qualquer módulo de `Nagstamon.qui` inicia a GUI inteira, que consulta os servidores e regrava a configuração.
  - Em testes, carregue módulos de `qui` pelo caminho do arquivo (`importlib.util.spec_from_file_location`) ou passe uma pasta descartável em `argv[1]`.
  - Importar `Nagstamon.cookies` (comportamento do oficial) chama `conf.save_config()`.
- **Decisões:** pergunte antes de qualquer decisão que o dono não pediu explicitamente (novo recurso, mudança de padrão visual, dependência nova).
- **Atribuição:** sem coautoria ou crédito de ferramentas de IA em commits, PRs ou arquivos.
- **Contribuições ao oficial:** uma branch por correção, criada a partir de `upstream/master`, só com a mudança necessária. O fork não vai junto.

## Governança
- **Planejar não é autorizar.** Roadmap, backlog e documentos de visão não autorizam implementação. Cada execução exige aprovação expressa do dono, com escopo. Os pacotes autorizados e concluídos constam do roadmap (decisão D14).
- Implementações são pequenas, uma fase por vez. Commit, push, merge e release só com autorização.
- Não publicar detalhes exploráveis de falhas pendentes: o repositório é público. Relatar ao dono fora dele.
- O nome planejado do produto é MEERONANCE; o nome em uso não muda até a liberação da marca. A licença GPL e a condição de fork não dão direito sobre nomes ou marcas.

### Continuidade
Para toda implementação futura:
1. Citar o pacote e os IDs autorizados pelo dono. Sem pedido explícito, não começar nem avançar de pacote.
2. Ler só os arquivos pertinentes e manter o escopo. Achado fora dele vira registro, não mudança.
3. Seguir as [regras de pacote](docs/fork/PACOTES.md#regras-de-todo-pacote), sem acesso a produção em testes.
4. Depois de validar, registrar o resultado no backlog, no roadmap e no histórico, com testes pulados e não executados.
5. Usar até três subagentes, só se necessário e sem trabalho duplicado.
6. Não alterar instruções do dono por conta própria nem criar instruções de execução automática.

| Assunto | Fonte canônica |
|---|---|
| Visão, públicos e posicionamento | `docs/fork/VISAO.md` |
| Nome, mensagens e liberação da marca | `docs/fork/MARCA.md` |
| Inventário, diretrizes e modelo planejado | `docs/fork/ARQUITETURA.md` |
| Requisitos de segurança e de validação | `docs/fork/SEGURANCA.md` |
| Fases, ordem, gates, prioridades e estados | `docs/fork/ROADMAP.md` |
| Recorte, exclusões, riscos e prova de cada pacote | `docs/fork/PACOTES.md` |
| Requisitos e critérios de aceite por item | `docs/fork/BACKLOG.md` |
| Cobertura dos IDs de origem e referências de estudo | `docs/fork/RASTREABILIDADE.md` |
| O que cada conector lê, escreve e exige | `docs/fork/CONECTORES.md` |
| Visual novo do DashManage (11A e 11B feitos) | `docs/fork/DASHMANAGE-UI.md`; código e regras em `web/README.md` |
| Como funciona cada sistema de chamados | `docs/fork/ITSM-CATALOGO.md` |
| Resultado de referência dos testes | `docs/fork/BASELINE.md` |
| Decisões | `docs/fork/DECISOES.md` |
| Entregas | `docs/fork/HISTORICO.md` |
| Uso do aplicativo | `docs/fork-user-guide.md` |

## Padrões
- Código, comentários e nomes seguem o inglês do projeto. O `README.md`, o `llms.txt`, `docs/use-cases/` e o [guia público](docs/fork-user-guide.md) também seguem em inglês; o `README.pt-BR.md` acompanha o `README.md`. `FORK.md`, `CLAUDE.md` e `docs/fork/` são documentos internos em pt-BR.
- Commits: assunto curto no imperativo e corpo explicando o porquê.
- Mudança de comportamento leva teste em `tests/`.
- O `.gitignore` do fork deixa os arquivos novos de `Nagstamon/` visíveis ao Git no Windows. O histórico de ocorrências e os demais arquivos de execução ficam no perfil local.
- Toda mudança relevante entra em `docs/fork/HISTORICO.md`; toda decisão de arquitetura, em `docs/fork/DECISOES.md`.

## Comandos (a partir desta pasta, com o venv em `..\.venv`)
```powershell
..\.venv\Scripts\python.exe -m pytest -q tests
..\.venv\Scripts\ruff.exe check .    # instalar: pip install ruff==0.17.8
..\.venv\Scripts\python.exe nagstamon.py C:\Users\<usuario>\.nagstamon-teste
```
- O fork roda só pelo código-fonte. Os scripts de build e instalador foram removidos; a compilação é o último passo (decisão D23).
- Rodando pelo código-fonte, o aviso `No QtMultimedia backends found` é esperado (o som pode não tocar).

## Mapa do que é do fork
| Área | Arquivos |
|---|---|
| Servidores | `Nagstamon/servers/__init__.py`, `Dynatrace.py`, `NagiosXI.py` |
| Automação por scripts | `Nagstamon/automation.py`, `automation_runs.py` (execuções e pausas), `qui/dialogs/automation_runs.py`, `resources/automation_rules.example.yaml`, hook no fim de `GenericServer.get_status()` |
| Estado da fonte | `source_state`, `collect_status()` e `get_status()` em `Nagstamon/servers/Generic.py` |
| Conexões e coleta | `Nagstamon/http_session.py` (tempo, tamanho, redirecionamento); `schedule_poll()` e `keep_failure()` em `Nagstamon/servers/Generic.py`. Toda conexão com monitor usa `MonitorSession` |
| Abrir, reconfigurar e sair | `Nagstamon/shutdown.py`, `stop_worker_threads()` em `qui/widgets/treeview.py`, `shutdown_workers()` e `remove_server_vbox()` em `qui/widgets/statuswindow.py`, `quit_process()` em `helpers.py` |
| Zabbix | `Nagstamon/zabbix_api.py` (token, erros e lotes), comum aos dois conectores |
| Arquivos para outros programas | `Nagstamon/status_files.py`, `update_files()` em `Nagstamon/servers/Generic.py` |
| Saúde do processo | `Nagstamon/health.py` (heartbeat e watchdog), `watchdog_tick()` em `qui/widgets/statuswindow.py`; comandos sem resposta em `run_action()` e `reconcile()` de `Nagstamon/agent_api.py` |
| Política de TLS | `tls_verify()` em `Nagstamon/servers/Generic.py`; nenhuma requisição define `verify` por conta própria |
| Sanitização de logs | `Nagstamon/log_sanitizer.py`; todo log novo passa por `debug_queue`, `sanitize()`, `SanitizingFilter` ou `print_exc()` dele |
| Downtime | `helpers.py` (`detect_monitor_date_format`, `downtime_end_time`), `qui/dialogs/downtime.py` |
| Ações e notificações personalizadas | `Nagstamon/custom_actions.py`; todo comando com texto de alerta é montado por ele |
| Senhas no keyring | `store_password_in_keyring()` e `remove_unused_keyring_accounts()` em `Nagstamon/config.py` |
| Downtime automático e GMUD | `Nagstamon/automatic_downtime.py`, `Nagstamon/agent_api.py`, `Nagstamon/servers/Generic.py`, abas *Automation* e *GMUD* |
| Ocorrências e cópia de alertas | `Nagstamon/alert_occurrences.py`, `Nagstamon/qui/widgets/model.py`, `Nagstamon/qui/widgets/treeview.py` |
| Tema NOC | `qui/theme.py` (paleta + `stylesheet()` global), `resources/noc_*.svg`, `qui/widgets/noc_painter.py`, `app.py`, `statusbar.py`, `labels.py`, delegate em `treeview.py` |
| Agentes de IA (MCP) | `Nagstamon/agent_api.py`, `nagstamon_mcp.py`, chamada e `--mcp` em `nagstamon.py`, guia em `docs/fork/AGENTES-IA.md` |
| Chamados (ITSM) | `Nagstamon/itsm.py` (contrato), `itsm_writes.py` (toda escrita passa por `Writes.write()`), adaptador simulado e suíte de contrato em `tests/itsm_fake.py` |
| Saúde das integrações | `Nagstamon/integration_health.py`; integração nova chama `tracker` e entra em `watch_services()` |
| Sem janela | `nagstamon_headless.py`, `Nagstamon/headless.py`; serviços novos entram em `start_services()` e `stop_services()` de `shutdown.py` |
| Contrato da API | `Nagstamon/api_contract.py`; depois de mudar, `python -m Nagstamon.api_contract` regrava `docs/openapi.json` |
| Telegram | `Nagstamon/telegram_bot.py`, chaves `telegram_*`; token e demais segredos avulsos em `SECRETS` de `config.py` |
| Entregas, webhook e lembretes | `Nagstamon/deliveries.py` (fila), `webhook.py`, `notifier.py` (o que é contado), `qui/dialogs/deliveries.py`. Todo aviso externo novo passa pela fila; comando para monitor, nunca |
| Runbooks, aprovação e diagnóstico | `Nagstamon/runbooks.py`, `approvals.py`, `diagnostics.py`, `qui/dialogs/runbooks.py`, `qui/widgets/background.py`; todo passo que age passa por `Runner.execute()` |
| Passos encadeados | `Nagstamon/chains.py`; um passo de cada vez, sempre por `Runner.execute()` |
| Plantão e escalonamento | `Nagstamon/oncall.py`, `qui/dialogs/oncall.py`; quem avisa é `notifier.py`, pela fila |
| Deploys e mapa | `Nagstamon/deploys.py`, `system_map.py`, `qui/widgets/system_map.py` |
| Editor das regras de automação | `Nagstamon/rules_file.py`, `qui/dialogs/rules.py` |
| Entrada de alertas e eventos | `Nagstamon/inbound.py`, `Nagstamon/servers/External.py`, chaves `inbound_*` |
| Sistemas, clientes e incidentes | `Nagstamon/catalog.py` (clientes em `customers`), `incidents.py` (grupos, tempestade, espera pela causa), `incident_documents.py`, `qui/dialogs/systems.py`, `qui/dialogs/incidents.py`, `qui/widgets/edit_table.py` |
| Relações dos monitores | `Nagstamon/monitor_relations.py`, `read_relations()` em `servers/Nagios.py`, `Zabbix.py` e `ZabbixProblemBased.py`, `inhibit_by_relations()` em `incidents.py` |
| Demonstração | `nagstamon_demo.py`, `Nagstamon/demo.py` (todo bloqueio novo entra em `guard()`), `servers/Demo.py`, marca em `qui/widgets/toparea.py` |
| Chamados e canais | `Nagstamon/itsm_jira.py`, `itsm_glpi.py`, `itsm_servicenow.py`, `itsm_desks.py` com `desk_options.py` (adaptadores do contrato `itsm.py`), `graph_names.py`, `client_cert.py`, `tickets.py`, `ticket_links.py`, `ticket_sync.py`, `auto_tickets.py`, `qui/dialogs/ticket_window.py`; `teams.py`, `slack.py`, `mail.py` (remetentes da fila de entregas) |
| CMDB e jobs externos | `Nagstamon/cmdb.py` (GLPI, só leitura), `Nagstamon/job_runners.py` (Rundeck e AWX, passo `job` em `runbooks.py`) |
| Grafana e tarefa do Windows | `grafana_table()` e token de painel em `agent_api.py`, `docs/grafana/`, `tools/windows/headless-task.ps1` |
| Métricas, sala de controle e eventos | `Nagstamon/metric_series.py`, `read_series()` nos conectores do Zabbix, `qui/widgets/metric_chart.py`; `control_room.py`, `qui/dialogs/control_room.py`; `event_stream.py` e `/v1/events` em `agent_api.py` |
| Árvore e itens saudáveis | `Nagstamon/service_tree.py`, `monitor_inventory.py`, `read_inventory()` nos conectores, `qui/dialogs/tree.py` |
| DashManage (central web) | `Nagstamon/web_panel.py` (servidor, sem Qt), `web_events.py` (mudanças em tempo real, sem Qt), `web_view.py` (preferências da página, sem Qt), `web_pages.py` (páginas e o que pode ser feito, sem Qt), `web_forms.py` (cadastros, sem Qt), `qui/web_panel.py` (liga à janela), `qui/web_settings.py` (configurações), `qui/web_monitors.py` (monitores e ações), `web/` (código da página), `resources/web/` (arquivos gerados, nunca editados à mão); texto de monitor só como texto, nunca como HTML |
| Painel de turno | `Nagstamon/shift_panel.py`, `qui/dialogs/shift_panel.py` |
| Mapas do NagVis | `Nagstamon/nagvis_maps.py` (todo arquivo importado passa por `import_map()`), `qui/dialogs/maps.py` |
| Regras globais de triagem | `Nagstamon/triage.py`, `qui/dialogs/triage.py`; todo efeito novo consulta `triage.suppresses()` |
| Colunas e ordenação da tabela | `Nagstamon/table_columns.py`, `apply_columns()` e `get_default_sorting()` em `qui/widgets/treeview.py` |
| Pesquisa, filtros numéricos e comentários | `Nagstamon/alert_search.py`, `numeric_filters.py`, `comments.py`, `qui/dialogs/comments.py` |
| Detalhes e mensagens longas | `qui/widgets/details.py`, `Nagstamon/alert_text.py`; ações do menu, do painel e dos atalhos saem de `get_actions()` em `qui/widgets/treeview.py` |
| Alertas instáveis | `Nagstamon/flapping.py`, chaves `flapping_*`, `UNSTABLE_TEXT` em `qui/widgets/treeview.py` |
| Snooze, fixação, responsável e etapa | `Nagstamon/alert_marks.py`, `qui/dialogs/snooze.py`, `qui/dialogs/responsible.py`, `qui/dialogs/stage.py`, `is_snoozed()` e `update_marks()` em `Nagstamon/servers/Generic.py` |
| Histórico e timeline | `Nagstamon/history.py`, `qui/dialogs/history.py`, `qui/widgets/history_reader.py`, `update_history()` em `Nagstamon/servers/Generic.py`, `perform()` em `qui/widgets/treeview.py` |
| Relatórios | `Nagstamon/alert_cases.py` (casos), `reports.py`, `report_files.py`, `qui/dialogs/reports.py`; passagem de turno em `handover.py` e `qui/dialogs/handover.py` |
| Dashboard | `Nagstamon/dashboard.py`, `qui/dialogs/dashboard.py`; números do histórico saem de `reports.py` |
| Prioridade e SLA | `Nagstamon/priority.py`, `sla.py`, `alert_ranking.py`, `qui/dialogs/priority.py`, `qui/widgets/settings_priority.py` |
| Favoritos e workspaces | `Nagstamon/saved_views.py`, `qui/widgets/saved_views.py`; filtro novo em `config.py` entra também em `FILTERS` |
| Atalhos | `Nagstamon/shortcuts.py`, `run_shortcut()` em `qui/widgets/statuswindow.py` |
| Aba Integrações + tema | `qui/dialogs/settings_integrations.py`, ligação em `qui/dialogs/settings.py`, widgets em `qui/qt.py` |
| Dependências e CI | `build/requirements/*`, `.github/workflows/fork-ci.yml`, `.github/dependabot.yml` |
| Documentos | `FORK.md`, `CLAUDE.md`, `docs/fork/` |
