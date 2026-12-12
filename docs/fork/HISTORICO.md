# Histórico do fork

Mais recente primeiro. Commits em `feature/nagios-zabbix-automation`, salvo indicação.

## 2026-12-11

### Fork
- **Integração MCP com agentes de IA:**
  - `agent_api.py`: API local em 127.0.0.1 com token, que usa as sessões já autenticadas; ações registradas em `agent_actions.log`.
  - `nagstamon_mcp.py`: servidor MCP stdio só com a biblioteca padrão, com 5 ferramentas.
  - 13 testes ponta a ponta.
- **Documentação do fork:** `FORK.md`, `CLAUDE.md`, roadmap, histórico e decisões.
- `ed05baab` **Tema escuro NOC (padrão)**, no estilo ISA-101:
  - linhas críticas com fundo vermelho escuro, faixa de 6 px, selo vermelho e negrito; os outros estados ficam apagados;
  - ícone com forma própria por severidade; crítico novo pisca até ser visto;
  - contraste WCAG AA verificado em teste; altura da linha mantida;
  - `ui_theme = classic` volta ao visual oficial.
- `7de7e66c` **Downtime respeita a duração.**
  - Causa: no modo fixo, o diálogo enviava o fim sugerido pelo Nagios (início + 2 h).
  - Correção: fim = início + duração, com o formato de data detectado; horas até 8760.
- `8e061e8b` **Build Windows:** PyInstaller como módulo, `yaml` embutido, instalador opcional quando o Inno Setup não existe.
- `c416290a` **Automação por scripts** (`automation.py`):
  - regras em YAML/JSON com regex em servidor, host, serviço, status e status_info;
  - dispara na transição ou com cooldown; roda .py, .ps1, .bat/.cmd e .exe em threads, com timeout;
  - grava `automation.log` em JSON Lines.
  - Também adiciona as variáveis `$STATUS$` e `$DURATION$` às ações.
- `d95c3af6` **Enxugamento:** ficam Nagios, Zabbix e Zabbix problem based; entra o conector Dynatrace (Problems API v2, experimental). Saem `arrow` e `tzlocal`; entra `pyyaml`.

### Contribuições ao oficial (HenriWahl/Nagstamon)
- Issue #1272: downtime sempre termina 2 h após o início.
- PR #1273 (`fix/downtime-duration`): corrige a #1272.
- PR #1274 (`feature/status-duration-variables`): `$STATUS$`/`$DURATION$`, fecha a #937.
- PR #1275 (`feature/dark-noc-theme`): tema escuro opcional, fecha a #591.

### Ambiente
- Projeto movido para `C:\SWSetup\Projetos\Fork_Nagstamon`, com o venv recriado em `..\.venv`. 156 testes passando.

## 2026-11-22
- Base: upstream `c4580e92` (Alertmanager: mostrar alertas com severidade não mapeada).
