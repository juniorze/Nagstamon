# Fork juniorze/Nagstamon — instruções

Este fork deriva de [HenriWahl/Nagstamon](https://github.com/HenriWahl/Nagstamon) (base `c4580e92`, versão 3.19-20261111).
Vale tudo do `AGENTS.md` do projeto oficial, mais as regras abaixo, que têm prioridade quando houver conflito.

## Escopo
- Monitores suportados: **Nagios**, **Zabbix**, **Zabbix (problem based)** e **Dynatrace** (experimental).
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

## Padrões
- Código, comentários e nomes seguem o inglês do projeto. O `README.md` e o [guia público](docs/fork-user-guide.md) também seguem em inglês. `FORK.md`, `CLAUDE.md` e `docs/fork/` são documentos internos em pt-BR.
- Commits: assunto curto no imperativo e corpo explicando o porquê.
- Mudança de comportamento leva teste em `tests/`.
- O `.gitignore` do fork deixa os arquivos novos de `Nagstamon/` visíveis ao Git no Windows. O histórico de ocorrências e os demais arquivos de execução ficam no perfil local.
- Toda mudança relevante entra em `docs/fork/HISTORICO.md`; toda decisão de arquitetura, em `docs/fork/DECISOES.md`.

## Comandos (a partir desta pasta, com o venv em `..\.venv`)
```powershell
..\.venv\Scripts\python.exe -m pytest -q tests
..\.venv\Scripts\python.exe nagstamon.py C:\Users\<usuario>\.nagstamon-teste
Push-Location .\build
try { ..\..\.venv\Scripts\python.exe .\build.py } finally { Pop-Location }
```
- O build roda o PyInstaller como módulo (`python -m PyInstaller`), porque o Device Guard bloqueia `pyinstaller.exe`.
- Teste o exe gerado num caminho curto: caminhos longos estouram o MAX_PATH ao carregar `python314.dll`.
- Rodando pelo código-fonte, o aviso `No QtMultimedia backends found` é esperado (o som pode não tocar).

## Mapa do que é do fork
| Área | Arquivos |
|---|---|
| Servidores | `Nagstamon/servers/__init__.py`, `Dynatrace.py` |
| Automação por scripts | `Nagstamon/automation.py`, `resources/automation_rules.example.yaml`, hook no fim de `GenericServer.get_status()` |
| Downtime | `helpers.py` (`detect_monitor_date_format`, `downtime_end_time`), `qui/dialogs/downtime.py` |
| Downtime automático e GMUD | `Nagstamon/automatic_downtime.py`, `Nagstamon/agent_api.py`, `Nagstamon/servers/Generic.py`, abas *Automation* e *GMUD* |
| Ocorrências e cópia de alertas | `Nagstamon/alert_occurrences.py`, `Nagstamon/qui/widgets/model.py`, `Nagstamon/qui/widgets/treeview.py` |
| Tema NOC | `qui/theme.py` (paleta + `stylesheet()` global), `resources/noc_*.svg`, `qui/widgets/noc_painter.py`, `app.py`, `statusbar.py`, `labels.py`, delegate em `treeview.py` |
| Agentes de IA (MCP) | `Nagstamon/agent_api.py`, `nagstamon_mcp.py`, chamada e `--mcp` em `nagstamon.py`, guia em `docs/fork/AGENTES-IA.md` |
| Telegram | `Nagstamon/telegram_bot.py`, chaves `telegram_*` e token no keyring em `config.py` |
| Colunas e ordenação da tabela | `Nagstamon/table_columns.py`, `apply_columns()` e `get_default_sorting()` em `qui/widgets/treeview.py` |
| Aba Integrações + tema | `qui/dialogs/settings_integrations.py`, ligação em `qui/dialogs/settings.py`, widgets em `qui/qt.py` |
| Build | `build/build.py`, `build/requirements/*` |
| Documentos | `FORK.md`, `CLAUDE.md`, `docs/fork/` |
