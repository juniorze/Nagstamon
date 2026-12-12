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

## Proposto — integração com agentes de IA (Claude Code, Codex, Antigravity)
Objetivo: qualquer pessoa que use o fork poder ligar o Nagstamon ao seu agente, sem depender de uma conta específica.
Fases (detalhes na proposta em discussão):
1. **Arquivo de status:** `status.json` atualizado a cada poll, mais `events.jsonl` com cada transição.
2. **Webhook:** POST JSON nas transições para URLs configuradas, com assinatura HMAC opcional.
3. **Servidor MCP:** `nagstamon-mcp` (stdio), que os três agentes suportam; ferramentas de consulta e ações opcionais.
4. **Documentação de instalação** para cada agente, com teste ponta a ponta.

## Pendências conhecidas
- Opção de tema na tela de Settings (hoje só pelo `nagstamon.conf`).
- `$STATUS$`/`$DURATION$` fora do tooltip de ações no fork (o PR oficial já inclui).
- `dry_run` nas regras de automação (ideia).
- Fechamento de problema no Dynatrace (endpoint não verificado).
- Aviso de QtMultimedia ao rodar pelo código-fonte: verificar se o som funciona no exe.

## Ideias
- Issues do oficial que afetam o fork: Nagios 4.5.12 com CSRF (#1230), Zabbix 7.4 (#1213), Zabbix sem Super Admin (#1174), crash com servidor inacessível na inicialização (#1127/#1103).
