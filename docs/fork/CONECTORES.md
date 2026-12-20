# Contrato dos conectores

O que cada conector lê, escreve e exige. Conferido contra o código em 2026-12-16; `tests/test_connector_contracts.py` falha se as ações, os métodos da API ou os endereços usados mudarem sem este documento.

Este texto descreve o comportamento do programa. Não é alegação de conformidade com norma, lei ou política.

## Comum a todos
- **Onde roda:** só no computador do usuário. Não há central nem serviço de terceiros no caminho da coleta, e não há telemetria. Canais opcionais, como Telegram, webhook e agentes de IA, têm contrato próprio e vêm desligados ou restritos à máquina local.
- **Conexão:** `MonitorSession`, com tempo limite por monitor, limite de tamanho da resposta e sem seguir redirecionamento para outro endereço. A política de TLS sai de `tls_verify()`.
- **Credenciais:** no keyring do sistema, quando disponível. Nunca vão para logs, scripts, arquivos exportados nem agentes.
- **Certificado de cliente (mTLS):** opcional por monitor, em PEM com chave sem senha; um certificado ausente, vencido ou errado não é enviado, e o diálogo do servidor avisa antes. Vencimento em menos de 30 dias é aviso.
- **Falha de coleta:** mantém o último estado válido, marcado como desatualizado. Nunca resolve alertas.
- **Escrita:** só por ação do usuário ou por regra que ele configurou. Comando sem resposta não é reenviado; a próxima coleta confere.
- **Dados guardados localmente:**

| Arquivo | Conteúdo | Retenção |
|---|---|---|
| `alert_history.sqlite3` | host, serviço, estado, mensagem mascarada, autor e resultado de ações | 90 dias e 200 MB por padrão, configurável; pode ser desligado ou apagado |
| `status.json` e `events.jsonl` | o mesmo, sem autor | opcional, desligado por padrão; eventos em até 5 arquivos de 10 MB |
| `automation.log` | scripts iniciados ou simulados | arquivos de 5 MB, em rodízio |
| `automation_runs.sqlite3` | execuções de scripts, com saída mascarada, e regras em pausa | 90 dias ou 10 mil execuções |
| `deliveries.sqlite3` | mensagens para Telegram e webhook, mascaradas, e o que já foi contado de cada alerta | só se um deles estiver ligado; 7 dias após o envio |
| `alert_marks.json` | snooze, fixação, prioridade e responsável | até o alerta acabar; fixação por 30 dias |
| `catalog.json` | sistemas, dependências, mudanças, checklists e contatos, cadastrados pelo usuário | até ser apagado |
| `incidents.json` | alertas agrupados, com mensagem mascarada, checklist, revisão e comunicados | 500 últimos; só se ligado |
| `runbooks.json` | procedimentos, versões e quem liberou | até ser apagado; 20 versões anteriores de cada |
| `inbound_alerts.json` | alertas recebidos de outros programas, com a mensagem | abertos; encerrados por 24 horas; some quando o monitor é removido |
| `deploys.json` | versões informadas por outros programas | 90 dias ou 1000 |
| `oncall.json` | escalas e políticas; dados pessoais: nomes, chats do Telegram e ausências | até ser apagado; chats e ausências não são exportados |
| `escalations.json` | quem foi ou seria avisado, de qual alerta e quando | 500 últimos |
| `handovers.json` | passagens de turno, com nomes e próximos passos | 200 últimas |
| `agent_actions.log` | ações enviadas e resultado | sem limite |

- **Minimização:** só os campos listados em cada conector são pedidos ou aproveitados. Filtros do usuário ocultam, mas não reduzem o que é coletado.
- **Rollback:** desativar o monitor em *Settings → Servers* interrompe a coleta na hora. Nada é instalado no servidor. Reconhecimentos e downtimes já enviados ficam no monitor e são desfeitos nele.
- **Compatibilidade:** chaves e formatos da pasta de configuração não mudam.

## Nagios
- **Estado:** suportado.
- **Ações:** Monitor, Recheck, Acknowledge, Submit check result, Downtime.
- **Leitura:** páginas `status.cgi` (hosts e serviços), `extinfo.cgi` (comentários e endereço do host) o formulário de `cmd.cgi` (horário do downtime) e, com a leitura de relações ligada, `objectjson.cgi` (pais dos hosts, Nagios 4, no máximo uma vez por hora) e, com a leitura do que está bem ligada, `statusjson.cgi` (contagem de hosts e serviços por estado, Nagios 4, no máximo a cada 15 minutos; e, só quando o botão *List what is fine...* é clicado, a lista de hosts UP e serviços OK).
- **Escrita:** `cmd.cgi`, com o cookie exigido pelas versões atuais.
- **Dados coletados:** nome, estado, duração, tentativas, última checagem, mensagem, marcas de reconhecimento, downtime, flapping e notificação; comentários só com a coluna ou a janela aberta.
- **Permissões:** usuário do CGI com acesso aos hosts e serviços. Para ações, `authorized_for_all_service_commands` e `authorized_for_all_host_commands`, ou ser contato do objeto.
- **Versões conferidas:** 4.5.11 e 4.5.15, em laboratório. Nagios XI não foi conferido.
- **Limites:** lê HTML, então um tema que mude a tabela pode quebrar a leitura.

## Zabbix
- **Estado:** suportado.
- **Ações:** Monitor, Acknowledge, Downtime.
- **Leitura:** `apiinfo.version`, `user.login`, `user.checkAuthentication`, `trigger.get`, `problem.get` e `event.get` (comentários). Com a coluna *Tags* visível, `trigger.get` traz também as tags. Com a leitura de relações ligada, `trigger.get` traz também as dependências, no máximo uma vez por hora. Com a leitura do que está bem ligada, duas contagens de `trigger.get` (OK e todas), no máximo a cada 15 minutos. Só quando o botão *List what is fine...* é clicado, `trigger.get` traz as triggers OK com seus hosts. Só quando *Metrics...* é pedido para um alerta, `host.get`, `trigger.get` (itens da trigger) e `history.get` (no máximo 5000 valores por item).
- **Escrita:** `event.acknowledge` (reconhecer, comentar, fechar e suprimir um problema) e `maintenance.create` (downtime de host).
- **Dados coletados:** trigger, problema, severidade, host, estado de manutenção e nome, valor e horário dos itens da trigger.
- **Linha da tabela:** uma por trigger. Com vários problemas abertos na mesma trigger, aparece o mais novo ainda não reconhecido, e o texto diz quantos outros há. As ações valem para o problema mostrado.
- **Autenticação:** usuário e senha ou token de API (*Authentication: Bearer*), a partir do 5.4. O token é conferido pela própria consulta; vencido, inválido e sem permissão têm mensagens distintas.
- **Permissões:** leitura nos grupos de hosts. Para ações, escrita nos grupos e, no papel do usuário, permissão de reconhecer, suprimir e fechar problemas. Downtime de host exige criar manutenção.
- **Versões conferidas:** 7.0.32 e 7.4.16, em laboratório. De 5.4 a 6.4, só com respostas simuladas.
- **Volume:** detalhes em lotes de 200 triggers e 1000 problemas (`CHUNKS` em `zabbix_api.py`). Falha em qualquer lote descarta a coleta inteira e mantém a anterior.
- **Limites:** problema "não classificado" é tratado como OK e não aparece. Sem permissão para `problem.get`, vale só o último evento da trigger.

## ZabbixProblemBased
- **Estado:** suportado, só leitura.
- **Ações:** nenhuma.
- **Leitura:** `apiinfo.version`, `user.login`, `user.checkAuthentication`, `problem.get`, `trigger.get`, `hostinterface.get` e `event.get` (comentários). Com a coluna *Tags* visível, `trigger.get` traz também as tags. Com a leitura de relações ligada, `trigger.get` traz também as dependências, no máximo uma vez por hora. Com a leitura do que está bem ligada, duas contagens de `trigger.get` (OK e todas), no máximo a cada 15 minutos. Só quando o botão *List what is fine...* é clicado, `trigger.get` traz as triggers OK com seus hosts. Só quando *Metrics...* é pedido para um alerta, `host.get`, `trigger.get` (itens da trigger) e `history.get` (no máximo 5000 valores por item).
- **Escrita:** nenhuma.
- **Dados coletados:** problema, severidade, dados operacionais, host, disponibilidade das interfaces, chave e horário do item.
- **Linha da tabela:** uma por problema. O nome do serviço é a chave do primeiro item.
- **Autenticação:** igual à do conector Zabbix.
- **Permissões:** leitura nos grupos de hosts.
- **Versões conferidas:** 7.0.32 e 7.4.16, em laboratório. De 5.4 a 6.4, só com respostas simuladas.
- **Volume:** problemas em páginas de 1000; triggers e interfaces em lotes de 200.
- **Limites:** problema "não classificado" é tratado como OK e não aparece.

## Dynatrace
- **Estado:** experimental, nunca conferido num ambiente real.
- **Ações:** Monitor, Acknowledge.
- **Leitura:** `GET /api/v2/problems`, só problemas abertos.
- **Escrita:** `POST /api/v2/problems/{id}/comments`. Reconhecer só acrescenta um comentário: o Dynatrace não tem esse estado. `POST /api/v2/problems/{id}/close`, com `message`, por *Close in Dynatrace...* no menu do alerta, só depois de duas confirmações; 204 quer dizer já fechado.
- **Dados coletados:** título, código, severidade, impacto, início, zonas de gerenciamento e entidades afetadas.
- **Autenticação:** token de acesso no campo de senha, como `Api-Token`, ou como `Bearer` quando essa opção é escolhida.
- **Permissões:** `problems.read`; para comentar e fechar, `problems.write`.
- **Versões conferidas:** nenhuma; testes com respostas simuladas da API v2.
- **Volume:** páginas de 500, até 20 páginas.
- **Limites:** problemas iniciados há mais de 30 dias e além de 10 mil não são lidos, sem aviso. Dois problemas com o mesmo título na mesma entidade viram uma linha. Downtime e recheck não existem.

## External
- **Estado:** testado só com emissor local simulado.
- **Ações:** Monitor.
- **Leitura:** nenhuma consulta. Recebe `POST /v1/alerts` em `127.0.0.1`, quando ligado em *Integrations*. O contrato está no [guia](../fork-user-guide.md#receive-alerts-from-another-program).
- **Escrita:** nenhuma. A origem só recebe a resposta da própria mensagem.
- **Dados coletados:** os campos enviados: ID, host, serviço, estado, mensagem, horários, reconhecimento, tags e endereço.
- **Autenticação:** HMAC-SHA256 com o segredo no campo de senha, horário com tolerância de 5 minutos e ID único.
- **Permissões:** nenhuma no Nagstamon além de entregar alertas da própria origem.
- **Versões conferidas:** contrato 1.
- **Volume:** 500 alertas e 256 KB por mensagem, 2 mil alertas abertos por origem, 120 mensagens por minuto.
- **Limites:** só programas do mesmo computador. Downtime, recheck e reconhecimento pelo Nagstamon não existem. Enquanto o Nagstamon está fechado, nada é recebido: a origem precisa reenviar ou mandar a lista completa.

## Nagios XI
- **Estado:** experimental, testado só com respostas simuladas da documentação da API.
- **Ações:** Monitor.
- **Leitura:** `GET /api/v1/objects/hoststatus` e `GET /api/v1/objects/servicestatus`, com a chave no parâmetro `apikey`.
- **Escrita:** nenhuma; comandos só depois de validar a leitura com um Nagios XI real.
- **Dados coletados:** host, serviço, estado, saída, última checagem, mudança de estado, tentativa, tipo do estado, reconhecimento, downtime, flapping, notificações e checagem ativa.
- **Autenticação:** chave de API no campo de senha, de um usuário que só lê; nunca aparece em mensagem, log ou exportação.
- **Permissões:** leitura dos objetos.
- **Versões conferidas:** nenhuma.
- **Volume:** todos os hosts e serviços numa leitura cada.
- **Limites:** lista com menos linhas que o `recordcount` é tratada como resposta incompleta, nunca como menos problemas. Recheck, downtime e reconhecimento não existem.

## GLPI (CMDB, só leitura)
- **Estado:** testado só com respostas simuladas.
- **Leitura:** `GET apirest.php/initSession/`, `GET apirest.php/Computer/?range=...&expand_dropdowns=true&is_deleted=0` página a página e `GET apirest.php/killSession/`.
- **Escrita:** nenhuma.
- **Dados coletados:** nome, serial, inventário, estado, local, técnico, grupo técnico, comentário (200 caracteres) e data de mudança.
- **Autenticação:** `user_token` e `App-Token` opcional, no keyring.
- **Volume:** páginas de 500, até 50 mil computadores, de hora em hora.
- **Limites:** só o tipo Computer; o host é achado pelo nome, sem diferença de maiúsculas.

## Rundeck e AWX (jobs de runbooks)
- **Estado:** testado só com respostas simuladas.
- **Rundeck:** `POST /api/41/job/{id}/run` com `options`, `GET /api/41/execution/{id}` e `GET /api/41/execution/{id}/abort`, com `X-Rundeck-Auth-Token`.
- **AWX:** `POST /api/v2/job_templates/{id}/launch/` com `extra_vars`, `GET /api/v2/jobs/{id}/` e `POST /api/v2/jobs/{id}/cancel/`, com `Authorization: Bearer`. A resposta do lançamento e os estados não foram confirmados na documentação oficial.
- **Escrita:** só iniciar e cancelar jobs da lista permitida, depois de uma aprovação.
- **Limites:** um início é enviado uma vez; sem resposta, o estado fica desconhecido e precisa ser visto no Rundeck ou no AWX.

## Jira Cloud (chamados)
- **Estado:** testado só com respostas simuladas; passa na suíte de contrato de ITSM.
- **Leitura:** `GET /rest/api/3/issue/{key}?fields=...`, `GET /rest/api/3/search/jql` (procura a marca por `labels`) e `GET /rest/api/3/myself` no botão de teste.
- **Escrita:** `POST /rest/api/3/issue` e `POST /rest/api/3/issue/{key}/comment`, só depois de confirmar, pelas escritas confirmadas.
- **Autenticação:** Basic com o e-mail da conta e um token de API, no keyring.
- **Limites:** sem transições; o atraso do índice de busca pode deixar uma escrita *unknown* até a próxima verificação.

## GLPI (chamados)
- **Estado:** testado só com respostas simuladas; passa na suíte de contrato de ITSM.
- **Leitura:** `initSession`, `GET /Ticket/{id}`, acompanhamentos do chamado, `search/Ticket` pela marca no conteúdo e `getMyProfiles` no botão de teste; `killSession` sempre ao fim.
- **Escrita:** `POST /Ticket/`, `POST /ITILFollowup/` (privado) e `PUT /Ticket/{id}` com estado 5 para resolver, só depois de confirmar, pelas escritas confirmadas.
- **Autenticação:** *App-Token* e *user token*, no keyring, separados dos da CMDB.
- **Limites:** campos, estados e a opção de busca 21 não confirmados na documentação oficial.

## ServiceNow (incidentes)
- **Estado:** testado só com respostas simuladas; passa na suíte de contrato de ITSM.
- **Leitura:** `GET /api/now/table/incident` por `number` e por `correlation_id`.
- **Escrita:** `POST` do incidente e `PATCH` de `work_notes`, só depois de confirmar.
- **Autenticação:** Basic de um usuário de integração, senha no keyring.
- **Limites:** não resolve; a Table API não foi conferida na documentação oficial.

## Slack (canal)
- **Estado:** testado só com respostas simuladas.
- **Escrita:** `chat.postMessage` e `chat.update` nos canais permitidos.
- **Autenticação:** token de bot de um app com `chat:write`, no keyring.
- **Limites:** `chat.update` não conferido na documentação oficial.

## E-mail (canal)
- **Estado:** testado com SMTP e Graph simulados.
- **Escrita:** SMTP com STARTTLS ou TLS; ou `POST /users/{caixa}/sendMail` do Microsoft Graph, com token de *client credentials*.
- **Autenticação:** senha do SMTP ou segredo do app no keyring; o app precisa da permissão de aplicação Mail.Send.
- **Limites:** só destinatários da lista; sem texto aberto.

## Zendesk, Freshdesk, Freshservice, HubSpot, Zoho Desk, Movidesk e OTRS/Znuny/OTOBO (chamados)
- **Estado:** experimentais, testados só contra simulações da API; passam na suíte de contrato de ITSM.
- **Leitura e escrita:** ler, procurar a marca, criar e comentar, conforme o [catálogo](ITSM-CATALOGO.md); comentários internos. Sem resolver, fechar ou reabrir.
- **Autenticação:** tokens, chaves e senhas no keyring; o Zoho renova o token pelo *refresh token*; o OTRS abre uma sessão por operação.
- **Limites:** campos, busca da marca e formato das respostas não confirmados numa instância real. No Movidesk o token vai no endereço, que nunca aparece em mensagem nem log.

## Microsoft Teams (canal)
- **Estado:** testado só com receptor simulado.
- **Escrita:** `POST` no endereço do fluxo do Workflows com um cartão adaptável 1.2, até 28 KB.
- **Autenticação:** a chave está no endereço, guardado no keyring.
- **Limites:** sem resposta de comando; throttling tratado pelo código e pelo texto da resposta.

## Revisão
Ao mudar um conector: atualizar a seção dele, rodar `tests/test_connector_contracts.py` e registrar versões só depois de conferidas.
