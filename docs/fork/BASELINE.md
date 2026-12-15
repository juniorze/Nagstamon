# Baseline

Ponto de comparação para os próximos [pacotes](PACOTES.md). Resultado do pacote 0A (item B-131), executado em 2026-12-14.

## Ambiente
- **Commit:** `417bd3e15eefc9533e0888032d6507cc8fe20948`, branch `feature/nagios-zabbix-automation`. Só havia documentação pendente; o código era igual ao commit.
- **Sistema:** Windows 11, Python 3.14.6 de 64 bits.
- **Principais pacotes:** PyQt6 6.11.0, PyQt6-WebEngine 6.11.0, requests 2.34.2, urllib3 2.8.0, keyring 25.7.0, lxml 6.2.1, beautifulsoup4 4.15.0, PyYAML 6.0.4, psutil 7.2.2, pytest 9.2.0, PyInstaller 6.22.3.
- **`pip check`:** nenhum conflito.

## Suíte de testes
Comando: `..\.venv\Scripts\python.exe -m pytest -q tests`, com a pasta do usuário redirecionada para um perfil descartável e keyring nulo. O perfil real ficou inalterado e nenhum monitor real foi usado.

| Resultado | Quantidade |
|---|---|
| Testes coletados | 222 |
| Passam em toda execução | 219 |
| Instáveis | 3 |
| Pulados | 0 |
| Falhas constantes | 0 |

Uma execução normal leva de 20 a 37 segundos.

## Falha preexistente: testes de janela instáveis
`test_modal_dialogs.py::test_dialog_is_not_locked_by_status_window` (`icon_in_systray`, `statusbar_floating`, `windowed`).

- **Frequência:** 4 de 11 execuções da suíte completa tiveram de 2 a 3 dessas falhas. Nas 25 execuções só deste arquivo, nenhuma.
- **Sintoma:** o teste estoura o limite de 60 segundos, e a suíte passa de 2 minutos.
- **Confirmado:** na execução com captura, as verificações passaram e o processo imprimiu `PASSED`. Ele travou depois, no `os._exit(0)`, com uma única thread restante.
- **Comparação no pacote 1A (2026-12-14):** em execuções alternadas, travou em 3 de 12 com o código deste commit e em 5 de 12 com o 1A, sempre depois do `PASSED`. A amostra é pequena e não mostra diferença conclusiva.
- **Causa:** A VERIFICAR. Hipótese: no Windows, encerrar o processo com threads ativas deixa presa uma trava interna do sistema.
- **Relevância:** `nagstamon.py` encerra o aplicativo do mesmo modo. Não foi observado no aplicativo real, mas deve ser investigado em B-025.

**Como comparar:** esse estouro de tempo, sozinho, não indica regressão. Qualquer outra falha é nova.

**Resolvido no pacote 2C (2026-12-14):** no Windows, `os._exit` executa a finalização das DLLs, que pode travar com threads ativas. Os testes e o aplicativo passaram a usar `quit_process()`; em três rodadas completas não houve mais trava.

## Não executado
- Build, instalador e smoke do executável.
- Revisão visual, som e temas na tela.
- Conexão com Nagios, Zabbix, Dynatrace e Telegram reais.
- `pylint`, `ruff` e auditoria de vulnerabilidades (`pip-audit` não está instalado).
- Linux, macOS e CI no GitHub.
