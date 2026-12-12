# Roadmap do fork

Estados: **feito**, **em andamento**, **proposto** (aguarda aprovação do dono), **ideia**.

## Feito
- Enxugamento para Nagios e Zabbix, mais o conector Dynatrace experimental.
- Automação por scripts com regras YAML/JSON e `automation.log`.
- Variáveis `$STATUS$`/`$DURATION$` nas ações.
- Correção do downtime limitado a 2 h.
- Tema escuro NOC (ISA-101).
- Build Windows com PyInstaller como módulo.

## Aguardando o oficial
- PR #1273 (downtime), #1274 (variáveis), #1275 (tema). Quando entrarem, remover a cópia própria do fork no próximo merge.

## Integração com agentes de IA (Claude Code, Codex, Antigravity)
Objetivo: qualquer pessoa que use o fork poder ligar o Nagstamon ao seu agente, sem depender de uma conta específica. Guia: `docs/fork/AGENTES-IA.md`.
1. **Feito:** servidor MCP (`nagstamon_mcp.py`) e API local (`agent_api.py`), com leitura e ações (acknowledge, downtime, recheck).
2. **Proposto:** arquivo `status.json` atualizado a cada poll, mais `events.jsonl` com cada transição.
3. **Proposto:** webhook com POST JSON nas transições, com assinatura HMAC opcional.
4. **Ideia:** `Nagstamon.exe --mcp`, para quem usa o exe sem Python instalado (exige um build com console).

## Pendências conhecidas
- Opção de tema na tela de Settings (hoje só pelo `nagstamon.conf`).
- `$STATUS$`/`$DURATION$` fora do tooltip de ações no fork (o PR oficial já inclui).
- `dry_run` nas regras de automação (ideia).
- Fechamento de problema no Dynatrace (endpoint não verificado).
- Aviso de QtMultimedia ao rodar pelo código-fonte: verificar se o som funciona no exe.

## Ideias
- Issues do oficial que afetam o fork: Nagios 4.5.12 com CSRF (#1230), Zabbix 7.4 (#1213), Zabbix sem Super Admin (#1174), crash com servidor inacessível na inicialização (#1127/#1103).
