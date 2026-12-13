# Histórico do fork

Mais recente primeiro. Commits em `feature/nagios-zabbix-automation`, salvo indicação.

## 2026-12-13

- **Identidade do fork:** janelas, bandeja e menu identificam o aplicativo como *Nagstamon Fork*. A tela *About* credita Henri Wahl e os colaboradores e oferece links para o fork, o repositório oficial e o site oficial. A consulta de versões identifica os lançamentos como oficiais.
- **Ordenação padrão:** status do pior para o melhor e, dentro de cada status, do alerta mais novo para o mais antigo. O desempate (antes por host) é ajustável em *Display → Then sort by*. Ao clicar num cabeçalho, a ordenação anterior vira o desempate.
- **Colunas da tabela:** a aba *Columns* escolhe quais aparecem e em que ordem (`table_columns.py`, chave `table_columns`). *All information* e `Ctrl+C` copiam tudo, inclusive o que está oculto. Ordenação e colunas valem ao clicar em OK, sem reiniciar.
- **Seta do cabeçalho:** a direção inicial aparecia invertida, e o primeiro clique não tinha efeito (herdado do oficial).
- **Diálogo aberto não trava mais com a janela de alertas** (bug herdado do oficial).
  - Causa: os diálogos são modais, mas bandeja, notificação e barra de tarefas abriam a janela de alertas, bloqueada, por cima deles.
  - Correção: a janela de alertas abre atrás do diálogo, que continua utilizável. Na bandeja e na barra flutuante, o diálogo fica sempre no topo só enquanto os alertas estão visíveis.
  - *Change defaults* fecha o diálogo de reconhecimento ou downtime antes de abrir as configurações.
- **Cópia de alertas:** a opção *All information* e `Ctrl+C` incluem a contagem da coluna *Occurrences*.
- **Ocorrências de alertas:** a tabela contabiliza reaparições por monitor, host, serviço e estado. A janela padrão é de 5 horas e pode ser ajustada em *Display → Appearance*. O histórico fica no perfil local.

## 2026-12-12

- **Downtime por GMUD:** três cadastros locais selecionam `WARNING` e `CRITICAL` por palavras no nome do serviço, usam o número da GMUD como comentário e encerram o downtime na data e hora configuradas.
- **Avisos reconhecidos:** um serviço cadastrado em `WARNING` pode receber downtime automático mesmo com ACK. A regra preserva o reconhecimento e ignora serviços que já estão em downtime.
- **Modo de downtime no Nagios:** o formulário CGI recebe `1` para downtime fixo e `0` para flexível. O valor booleano enviado pela automação era interpretado como flexível.
- **Downtime automático no Nagios:** regra local opcional na aba *Automation*, com monitor, nomes exatos de serviços e horários de início e fim. Avalia avisos em `WARNING` já abertos no primeiro poll da janela ou após salvar a regra e aplica downtime até o fim configurado. A tentativa é registrada em `agent_actions.log` antes do envio para evitar repetição após reinício.
- **Documentação pública em inglês:** README atualizado para o escopo do fork e [guia de uso](../fork-user-guide.md) com instalação, monitores, recursos e integrações.
- **Arquivos locais no `.gitignore`:** perfis, regras reais, cookies, tokens de execução e artefatos descartáveis do Windows ficam fora do Git. A regra do executável deixou de ocultar arquivos novos do pacote Python no Windows.
- **MCP em perfil separado:** o cliente pode apontar para a mesma pasta da instância ativa com `--config-dir`. A consulta foi validada depois de reabrir a instância correspondente.

## 2026-12-11

### Fork
- **Aba "Integrações" e tema na interface:**
  - Configurações → *Display*: combo **Theme** (NOC escuro / Clássico).
  - Configurações → *Integrations*: liga/desliga a API MCP sem reiniciar e mostra o texto pronto para conectar Claude Code, Codex, Antigravity ou outro cliente, montado com o caminho da instalação de quem usa.
  - `nagstamon.exe --mcp`: o exe serve MCP sozinho, sem Python instalado.
- **Bordas do tema NOC centralizadas** (`theme.stylesheet()`, aplicado no app inteiro): inputs, combos, spinboxes, group boxes, abas, botões, checkboxes, radios e painéis com borda cinza média `#6B7078` (contraste ≥ 3:1, WCAG 1.4.11), foco em azul. Vale para todos os diálogos (servidor, ação, ack, downtime), não só para Settings. Setas e check em SVG (`resources/noc_*.svg`).
- **Segunda instância avisa:** no Windows, abrir o Nagstamon com uma pasta de configuração já em uso mostra um aviso em vez de fechar sem dizer nada (o exe não tem console).
- **Build:** `build.py` acha o Inno Setup 7 (`Program Files`) além do 6 (`Program Files (x86)`).
- **Telegram** (`telegram_bot.py`): alertas com os filtros das notificações e comandos `/status`, `/problemas`, `/ack N`, `/recheck N`, `/downtime N minutos`; ações com botão de confirmação e registro em `agent_actions.log`. Token no keyring.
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
