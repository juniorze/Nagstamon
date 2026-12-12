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
