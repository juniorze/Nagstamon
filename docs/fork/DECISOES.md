# Decisões do fork

Formato: contexto, decisão, consequência. Novas decisões no fim.

## D1 — Manter Nagios e Zabbix, Dynatrace experimental (2026-12-11)
- **Contexto:** o uso real é Nagios; Zabbix foi pedido; Dynatrace era só para avaliar.
- **Decisão:** remover os demais tipos e implementar o Dynatrace como experimental. O pedido era só avaliar; implementar foi decisão sem consulta e virou a regra "perguntar antes" no `FORK.md`.
- **Consequência:** menos código e dependências; configurações de tipos removidos são ignoradas.

## D2 — Manter PyQt6-WebEngine (2026-12-11)
- **Contexto:** é o maior peso do build (cerca de 567 MB), mas é usado no login web.
- **Decisão:** manter, a pedido do dono.

## D3 — Regras de automação em YAML, com JSON aceito (2026-12-11)
- **Contexto:** o dono deixou a escolha aberta.
- **Decisão:** YAML aceita comentários e é mais legível para editar à mão; JSON fica como alternativa sem dependência extra.

## D4 — Contexto do alerta via argumentos e variáveis `NAGSTAMON_*`, nunca credenciais (2026-12-11)
- Scripts recebem servidor, host, serviço, status, status anterior, status_info, duração, tentativa e regra. Nenhum segredo.

## D5 — Tema NOC padrão no fork, opcional no oficial (2026-12-11)
- **Contexto:** o dono escolheu a variação C2 (ISA-101) entre várias propostas.
- **Decisão:** padrão `noc` no fork; no PR oficial o padrão continua `classic`.
- **Consequência:** `ui_theme` é chave nova e inofensiva para versões que não a conhecem.

## D6 — Documentos do fork separados do `AGENTS.md` oficial (2026-12-11)
- **Decisão:** as regras ficam em `FORK.md`, e o `AGENTS.md` ganha só uma linha apontando para ele. Assim os merges do oficial quase nunca dão conflito.

## D8 — Configurações do fork montadas em código, não no `settings_main.ui` (2026-12-11)
- **Decisão:** a aba *Integrations* e o combo de tema são criados em `qui/dialogs/settings_integrations.py`.
- **Consequência:** o `.ui` oficial fica intocado e os merges não conflitam. Os widgets não usam o prefixo `input_`, porque tema e token precisam de tradução e não mapeiam 1:1 para o `conf`.

## D9 — Telegram por long polling, ações por número da lista e com confirmação (2026-12-11)
- **Contexto:** o dono quer comandos e alertas pelo Telegram, para qualquer usuário do fork.
- **Decisão:** `getUpdates` com a biblioteca padrão, sem porta aberta nem IP público. Só chats da lista são atendidos. Ações usam o número da última `/problemas` (nomes de serviço têm espaços) e exigem botão Confirmar. A primeira leitura de cada servidor não gera alerta.
- **Consequência:** nenhuma dependência nova; ações auditadas igual ao MCP. A spec original previa `/ack host serviço`; o número evita ambiguidade.

## D7 — Agentes de IA via MCP, conversando com o app em execução (2026-12-11)
- **Contexto:** o dono quer integração nativa com Claude Code, Codex e Antigravity, para qualquer usuário, com leitura e ações ligadas. O MCP foi escolhido como primeiro canal.
- **Decisão:** o MCP (`nagstamon_mcp.py`, só biblioteca padrão) não acessa o monitor. Ele repassa as chamadas à API local do Nagstamon aberto (127.0.0.1, token por execução em `agent_api.json`).
- **Consequência:** nenhuma credencial é duplicada ou exposta ao agente, e as ações usam a sessão autenticada do app. Em troca, o Nagstamon precisa estar aberto. Cada ação fica auditada em `agent_actions.log`.

## D10 — Downtime automático definido no perfil (2026-12-12)

- A regra noturna usa nomes exatos e horários locais recorrentes. Cada uma das três GMUDs usa termos no nome do serviço, um número para o comentário e um término absoluto.
- Uma GMUD ativa tem prioridade sobre a janela noturna. Em caso de sobreposição, vale o término mais distante. Um downtime ativo é preservado.
- O envio usa o modo fixo do Nagios. A tentativa entra no `agent_actions.log` antes do comando para evitar repetição após reinício.

## D11 — Histórico local das ocorrências (2026-12-13)

- O SQLite do perfil guarda a última coleta válida e as entradas em estado de alerta. Isso permite contar reaparições por monitor, host, serviço e estado sem contar de novo após um reinício.
- A retenção de até 720 horas permite ampliar a janela de visualização sem perder as ocorrências recentes. O histórico começa com as coletas da versão que inclui a funcionalidade.
