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

## Compatibilidade com versões dos monitores
Resultado do B-006 em 2026-12-15, com as correções B-134 a B-138. No commit `3a0c0563`, antes delas, falhavam as células marcadas com o item. Monitores em contêineres locais, com dados inventados e perfil descartável; nenhum acesso à produção.

| Monitor | Coleta | Reconhecer | Downtime | Recheck |
|---|---|---|---|---|
| Nagios 4.5.11 | sim | sim | sim | sim |
| Nagios 4.5.15 | sim | sim (B-134) | sim (B-134) | sim (B-134) |
| Zabbix 7.0.32 | sim | sim (por agentes: B-137) | sim, por problema (B-135, B-139) | não se aplica |
| Zabbix 7.4.16 | sim | sim (por agentes: B-137) | sim, por problema (B-135, B-139) | não se aplica |
| Zabbix (problem based), 7.0.32 | sim | não se aplica | não se aplica | não se aplica |
| Zabbix (problem based), 7.4.16 | sim (B-136) | não se aplica | não se aplica | não se aplica |

- **Downtime no Zabbix:** suprime só o problema escolhido, a partir do 6.2 (conferido no 7.0 e no 7.4). Funciona com o papel *User*. O do host inteiro, possível só por agentes, cria uma manutenção e exige permissão para isso.
- **Suíte completa:** 748 aprovados e 1 pulado, em uma execução em 2026-12-15. Referência mais recente: 1698 aprovados e 1 pulado em 2026-12-19 (commit 833248e0), sem os 3 testes de tempo que falham na bateria; o CI passou nos pushes até esse commit.
- **Papéis no Zabbix:** coleta e reconhecimento funcionam com os papéis *User* e *Admin*. O papel *User* não pode criar manutenção, por regra do Zabbix.
- **Monitor fora do ar ao abrir:** Nagios e os dois conectores Zabbix mostram erro, e o aplicativo continua aberto.
- **Não testados:** Nagios XI, Dynatrace, Zabbix anterior ao 7.0 e a janela clicada à mão; as ações foram chamadas pelos mesmos métodos que ela usa.

## Uso real
- **2027-01-01, relato do dono:** ele e o time usam a versão atual há cerca de uma semana, sem falhas apontadas. Não há lista das funções usadas, então o relato não substitui os testes manuais pendentes no [roadmap](ROADMAP.md#pendências).

## Não executado
- Build, instalador e smoke do executável.
- Revisão visual, som e temas na tela.
- Conexão com Nagios, Zabbix, Dynatrace e Telegram reais.
- `pylint`, `ruff` e auditoria de vulnerabilidades (`pip-audit` não está instalado).
- Linux, macOS e CI no GitHub.
