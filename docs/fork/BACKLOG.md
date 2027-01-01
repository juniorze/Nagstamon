# Backlog

Requisitos detalhados, um item canônico por capacidade. Ordem, dependências entre fases e gates ficam no [ROADMAP.md](ROADMAP.md), que também define prioridades e estados. **Estar aqui não autoriza implementar** (ver [governança](../../FORK.md#governança)).

**Escopo:** 175 itens: 132 consolidados e auditados em 2026-12-14, mais o B-133, B-134 a B-139 (laboratório do B-006) B-140 a B-157 ([benchmark complementar](RASTREABILIDADE.md#nv--benchmark-complementar), 2026-12-17) e B-158 a B-164 ([catálogo de chamados](ITSM-CATALOGO.md), 2026-12-18), e o B-165 e o B-166 (interfaces pedidas pelo dono, 2026-12-21), além de B-167 a B-173 ([visual novo do DashManage](DASHMANAGE-UI.md), 2026-12-21) e do B-174 e B-175 (comentário no LinkedIn, 2026-12-22). Os 132 vieram do roadmap anterior, da inspeção do código e do catálogo do dono. A correspondência com cada ID de origem está em [RASTREABILIDADE.md](RASTREABILIDADE.md).

## Regras
- O ID `B-nnn` é permanente e não muda com fase, prioridade ou estado. Não reutilizar IDs.
- `B-012` (com hífen) é item deste backlog. `B12` (sem hífen) é ID de origem do benchmark e só aparece em *Origem* e na matriz.
- Um item novo usa o modelo abaixo. Complexidade é preliminar e relativa: S, M ou L.
- As dependências são **hipóteses** de planejamento, a confirmar ao detalhar cada fase. Dependência não satisfeita impede o item, não o pacote inteiro.
- A fase indicada em cada item é o pacote de entrega descrito em [PACOTES.md](PACOTES.md).
- A evidência vem de leitura do código em `417bd3e1`. Nenhum teste foi executado para a consolidação; o resultado posterior está em [BASELINE.md](BASELINE.md).
- Referências de estudo não autorizam copiar código nem garantem API, licença ou compatibilidade.
- *Extensão proposta* registra uma ampliação ainda PROPOSTA; não muda o estado do item.
- IMPLEMENTADO exige evidência no código; VALIDADO exige também registro de validação.

```
### B-nnn — Título
Fase · Prioridade · Complexidade · Estado
- **Problema:**
- **Comportamento esperado:**
- **Limites:**
- **UX mínima:**
- **Valor:**
- **Dependências:** (IDs)
- **Risco de regressão:**
- **Aceite:**
- **Testes futuros:**
- **Evidência:**
- **Origem:**
```

## Fase 0A — Baseline verificável

### B-131 — Baseline verificável
Fase 0A · P0 · S · VALIDADO
- **Problema:** o inventário atual foi feito só por leitura.
- **Comportamento esperado:** registrar versões, suíte de testes, falhas preexistentes e comandos oficiais.
- **Limites:** sem corrigir nada; exige autorização própria.
- **UX mínima:** nenhuma.
- **Valor:** separa regressão de falha antiga.
- **Dependências:** nenhuma.
- **Risco de regressão:** nenhum.
- **Aceite:** resultado ligado a um commit, com contagem, falhas e pulos.
- **Testes futuros:** comandos do `FORK.md`, em perfil descartável.
- **Evidência:** [inventário](ARQUITETURA.md#capacidades-confirmadas) de 2026-12-13 e [baseline](BASELINE.md) de 2026-12-14.
- **Origem:** T01

## Fase 1A — Sanitização de logs

### B-015 — Sanitização central de logs
Fase 1A · P0 · M · IMPLEMENTADO
- **Problema:** logs de diagnóstico podem conter dados de autenticação se o mascaramento não cobrir todos os formatos.
- **Comportamento esperado:** um único ponto mascara credenciais em estruturas aninhadas, JSON, URLs, cabeçalhos, cookies, proxies, exceções e respostas de login; conteúdo que não puder ser sanitizado é omitido.
- **Limites:** age só no registro; os dados enviados ao monitor não mudam.
- **UX mínima:** nenhuma.
- **Valor:** permite compartilhar logs para suporte.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio; log pobre demais atrapalha o diagnóstico.
- **Aceite:** nenhum segredo fictício aparece no log, inclusive com JSON inválido; o payload original permanece idêntico.
- **Testes futuros:** fixtures por formato e por conector, com segredos fictícios.
- **Evidência:** `Nagstamon/log_sanitizer.py`, ligado à `debug_queue`, aos rastros de exceção, ao `automation.log`, ao `agent_actions.log` e ao log do *Zabbix (problem based)*. Testes em `tests/test_log_sanitizer.py` e prova com o aplicativo em modo debug, servidor local e segredos fictícios. Falta o uso com monitores reais.
- **Limites conhecidos:** segredo em texto livre, sem nome ou formato reconhecível, não é detectado; valor sem aspas é mascarado até o primeiro espaço. Erros do Qt e de threads não tratadas vão só ao console. Arquivos de log antigos não são limpos.
- **Auditoria de cobertura:** revisar caminhos genéricos, Zabbix, API local, MCP, Telegram e automação.
- **Origem:** F01 · Estudo: RF01

## Fase 1B — TLS

### B-016 — TLS consistente em todos os caminhos
Fase 1B · P0 · M · IMPLEMENTADO
- **Problema:** a política TLS configurada precisa valer para toda requisição, autenticada ou não.
- **Comportamento esperado:** validação ligada por padrão, CA personalizada respeitada e exceção só por escolha explícita, com aviso.
- **Limites:** sem recuo automático para conexão não verificada; a opção atual de ignorar certificado continua existindo.
- **UX mínima:** aviso junto da opção existente no diálogo do servidor.
- **Valor:** protege credenciais e dados em trânsito.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio; ambientes com certificado inválido passam a ver o erro.
- **Aceite:** todos os métodos e tipos de sessão seguem a mesma política; certificado inválido é recusado sem a exceção explícita.
- **Testes futuros:** servidor local com certificado válido, inválido e CA própria, em GET, POST, método explícito e multipart.
- **Evidência:** `GenericServer.tls_verify()` é a única política, usada por Nagios, Zabbix, Zabbix (problem based) e Dynatrace. Testes em `tests/test_tls.py`, com CA e servidores HTTPS locais: certificado válido, desconhecido, expirado, de outro endereço e exceção explícita. Falta o uso com monitores reais.
- **Limites conhecidos:** o login web (Qt WebEngine) não aceita CA personalizada e recusa o certificado. Zabbix (problem based) continua sem proxy próprio.
- **Origem:** F02 · Estudo: RF27

## Fase 1C — Acesso, segredos e scripts

### B-001 — Conferir o código contra os requisitos de segurança
Fase 1C · P0 · M · IMPLEMENTADO
- **Problema:** os requisitos estavam escritos, mas o código não tinha sido conferido item a item.
- **Comportamento esperado:** cada requisito classificado como atendido, parcial ou não atendido, com evidência; cada lacuna vira um item próprio.
- **Limites:** fora do escopo: corrigir durante a conferência; publicar detalhes exploráveis.
- **UX mínima:** nenhuma.
- **Valor:** define o que bloqueia as fases seguintes.
- **Dependências:** nenhuma.
- **Risco de regressão:** nenhum, pois é só leitura.
- **Aceite:** todos os requisitos de [SEGURANCA.md](SEGURANCA.md) classificados; detalhes sensíveis entregues ao dono fora do repositório.
- **Testes futuros:** não se aplica.
- **Evidência:** classificação em [SEGURANCA.md](SEGURANCA.md#conferência-do-código-2026-12-14), com as lacunas ligadas aos seus itens. A lacuna sem item virou B-133.
- **Complemento do catálogo:** inclui auditoria de CVEs (pip-audit ou OSV), licenças e varredura de segredos, com versão, fonte, mitigação e risco residual. Nenhum segredo é impresso no relatório.
- **Origem:** T06 · Estudo: RM26

### B-017 — Segredos em repouso e gravação no keyring
Fase 1C · P0 · M · IMPLEMENTADO
- **Problema:** senhas são regravadas a cada salvamento, e falta uma política única para arquivos locais, rotação e remoção.
- **Comportamento esperado:** grava só o que mudou; migra uma vez; permissões restritas nos arquivos locais; remoção e rotação refletidas no keyring.
- **Limites:** sem cache persistente de segredos; não ignorar revogação feita fora do aplicativo. F23 é P1 e vira P0 se houver exposição.
- **UX mínima:** aviso quando o keyring não está disponível e há recuo para ofuscação.
- **Valor:** menos exposição e salvamento mais rápido.
- **Dependências:** nenhuma.
- **Risco de regressão:** alto; erro pode fazer o usuário perder senhas salvas.
- **Aceite:** salvar sem mudança não grava no keyring; nenhum segredo em claro no perfil; perfil antigo continua abrindo.
- **Testes futuros:** keyring simulado com gravação, falha, rotação, remoção e migração.
- **Evidência:** `config.py` consulta o keyring e só grava o que mudou; remove as entradas de monitores apagados ou alterados; se o keyring recusa uma senha, só ela vai ofuscada para o perfil, e a interface avisa. Testes em `tests/test_keyring.py`, com keyring simulado. Falta o uso com o cofre real do Windows.
- **Limites conhecidos:** as entradas são por usuário e endereço, então dois perfis com o mesmo monitor compartilham a senha. Permissões restritas nos arquivos são aplicadas no Linux e no macOS (teste não executado no Windows); no Windows valem as da pasta do usuário. Desligar o keyring não apaga o que já está nele.
- **Auditoria de cobertura:** inclui segredos em exportações e no arquivo de acesso da API local, sem ler nem exibir valores durante a revisão.
- **Origem:** T02, F23 · Estudo: RF16

### B-018 — Autorização por capacidade na API local e no MCP
Fase 1C · P0 · M · IMPLEMENTADO
- **Problema:** um único token concede leitura e escrita.
- **Comportamento esperado:** escopos separados, com autorização no núcleo, limites de frequência e de entrada, validação de origem e proteção contra replay.
- **Limites:** escuta só em loopback; cliente MCP por stdio não é confiável por definição.
- **UX mínima:** escolher "somente leitura" ou "leitura e ações" em *Integrations*.
- **Valor:** um agente pode consultar sem poder alterar o monitor.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio; clientes já configurados precisam continuar funcionando.
- **Aceite:** operação sem escopo é negada e auditada; token inválido, replay e excesso são recusados.
- **Testes futuros:** matriz de escopo por operação, com servidor simulado.
- **Evidência:** `agent_api_access` (`read` ou `actions`) é verificado em `agent_api.py` a cada ação; valor desconhecido só permite leitura. Cada ação exige um `X-Request-Id` novo. `Origin`, `Host` e `Content-Type` são conferidos, e há limite por minuto (300 leituras, 60 ações). Testes em `tests/test_access.py`.
- **Compatibilidade:** o padrão é leitura e ações, como antes. Um cliente MCP aberto antes da atualização precisa ser reiniciado para enviar ações. O escopo vale para todos os clientes, porque o token é único.
- **Auditoria de cobertura:** inclui CSRF quando aplicável e negação por estado incerto da fonte.
- **Origem:** T03 · Estudo: RM23, RM26

### B-019 — Segurança das ações pelo Telegram
Fase 1C · P0 · M · IMPLEMENTADO
- **Problema:** a autorização é por chat; num grupo, o autor da ação não fica identificado.
- **Comportamento esperado:** registrar o autor quando disponível, vincular a confirmação à ação e ao prazo, e limitar a frequência.
- **Limites:** não substitui a política de escopos do núcleo.
- **UX mínima:** opção de usuários permitidos em *Integrations*.
- **Valor:** ação rastreável a uma pessoa.
- **Dependências:** B-018.
- **Risco de regressão:** baixo.
- **Aceite:** chat, usuário ou código inválido não executa; clique repetido não duplica o comando.
- **Testes futuros:** transporte simulado com repetição, expiração e autor não permitido.
- **Evidência:** `telegram_user_ids` limita quem envia comandos; só quem pediu confirma; o registro leva chat e usuário; há limite de 20 comandos por minuto e por chat. Testes em `tests/test_access.py`, com transporte simulado. Falta o uso com um bot real (B-013).
- **Compatibilidade:** sem usuários cadastrados, todos dos chats permitidos continuam podendo comandar.
- **Origem:** T04 · Estudo: RM26

### B-020 — Execução segura de scripts e ações
Fase 1C · P0 · L · IMPLEMENTADO
- **Problema:** dados vindos de alertas são entradas não confiáveis e podem chegar a comandos locais.
- **Comportamento esperado:** esquema validado, argumentos estruturados, executáveis permitidos, ambiente mínimo, limites de tempo e saída, e auditoria.
- **Limites:** preservar as automações e ações já aprovadas pelo usuário, com migração assistida.
- **UX mínima:** aviso ao salvar uma ação que não atende à política.
- **Valor:** alertas não viram vetor de execução.
- **Dependências:** nenhuma.
- **Risco de regressão:** alto; ações personalizadas existentes podem depender do comportamento atual.
- **Aceite:** entrada malformada é recusada sem efeito colateral; regras válidas continuam rodando.
- **Testes futuros:** conjunto de entradas hostis fictícias em scripts inofensivos.
- **Evidência:** `custom_actions.py` limpa o texto do alerta antes de colocá-lo num comando. `automation.py` valida os tipos das regras, limita saída e fila, encerra também os programas abertos pelo script e aceita `allowed_paths` e `minimal_environment`. Testes em `tests/test_custom_actions.py`, `tests/test_automation.py` e `tests/test_access_gui.py`.
- **Compatibilidade:** ações existentes continuam rodando no shell, com o modelo escrito pelo usuário. Nos valores vindos do alerta, os caracteres especiais do shell viram `_`. `allowed_paths` e `minimal_environment` são opcionais e vêm desligados. Campo desconhecido numa regra só gera aviso em `automation.log`; valor inválido desativa a regra.
- **Auditoria de cobertura:** inclui lista de caminhos autorizados e aprovação prévia.
- **Origem:** T05 · Estudo: RM26

### B-004 — Canal de segurança do fork
Fase 1C · P1 · S · PARCIAL
- **Situação:** o dono escolheu o relato privado do GitHub (D16), e o `SECURITY.md` foi escrito. O arquivo já está publicado. O recurso está ativo no repositório (conferido em 2027-01-01). Falta testar o envio.
- **Problema:** o `SECURITY.md` herdado indica o contato e as versões do projeto oficial, que não responde pelo código do fork.
- **Comportamento esperado:** canal privado próprio, versões suportadas e orientação de quando avisar o oficial.
- **Limites:** fora do escopo: prometer prazo de resposta.
- **UX mínima:** nenhuma.
- **Valor:** falhas do fork chegam a quem pode corrigi-las, sem exposição pública.
- **Dependências:** o dono escolher o canal.
- **Risco de regressão:** nenhum.
- **Aceite:** `SECURITY.md` com canal testado e crédito ao contato oficial.
- **Testes futuros:** envio de mensagem de teste pelo canal.
- **Evidência:** [`SECURITY.md`](../../SECURITY.md).
- **Origem:** roadmap anterior ou inspeção de 2026-12-13

## Fase 1D — Downtime, GMUD e resultado das ações

### B-002 — Resultado confiável das ações
Fase 1D · P0 · M · IMPLEMENTADO
- **Problema:** API, MCP e Telegram podem informar sucesso para ação que o conector não oferece ou que o monitor não confirmou.
- **Comportamento esperado:** conectores declaram as ações suportadas; ação não suportada é recusada; o resultado é confirmado, falhou, desconhecido ou cancelado.
- **Limites:** fora do escopo: dar a todos os conectores as mesmas ações; repetir ações automaticamente.
- **UX mínima:** a mensagem de retorno diferencia os quatro resultados.
- **Valor:** o analista não presume um downtime ou reconhecimento que não existe.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio; altera a resposta usada por API, MCP e Telegram.
- **Aceite:** recheck no Zabbix e qualquer ação no Zabbix ProblemBased são recusados com mensagem clara; resposta de erro do monitor nunca vira sucesso; a auditoria registra o resultado real.
- **Testes futuros:** conectores simulados com ação suportada, não suportada, erro HTTP e resposta sem confirmação.
- **Evidência:** `run_action()` recusa o que não está em `MENU_ACTIONS` e devolve `outcome`; cada conector diz como reconhece confirmação e recusa (`action_confirmed`, `action_refused`). A auditoria registra `outcome` (confirmed, failed, unknown ou cancelled), e `ok` só é verdadeiro com confirmação. Testes em `tests/test_action_results.py`, com monitores simulados.
- **Na janela (2026-12-22):** ação recusada, não enviada ou sem confirmação aparece em uma faixa acima das tabelas, que fica até ser fechada, com o motivo (`action_notice.py`, `qui/widgets/action_notice.py`, `tests/test_action_notice.py`). No reconhecimento de vários serviços, a primeira resposta sem confirmação é a que vale. *Recheck all* avisa uma vez, com a contagem, e não conta checks passivos.
- **Limites conhecidos:** a faixa só é vista com a janela aberta. Reconhecimento no Zabbix com fechamento de eventos que não podem ser fechados usa dois pedidos, e só o resultado do segundo é avaliado.
- **Complemento do catálogo:** a repetição segura e a reconciliação de resposta perdida ficam em B-022.
- **Origem:** roadmap anterior ou inspeção de 2026-12-13

### B-005 — Downtime automático e escalada para CRITICAL
Fase 1D · P0 · M · IMPLEMENTADO
- **Problema:** o downtime iniciado por `WARNING` continua valendo se o serviço passar a `CRITICAL`, e o Nagios suprime a notificação. O comportamento está no guia do usuário, mas o risco não foi avaliado.
- **Comportamento esperado:** decisão registrada sobre como tratar a escalada.
- **Limites:** fora do escopo: mudar o comportamento antes da decisão do dono.
- **UX mínima:** se aprovado, sinalizar na tabela o crítico que está em downtime automático.
- **Valor:** evita que um incidente real passe despercebido à noite.
- **Dependências:** nenhuma.
- **Risco de regressão:** alto; envolve comandos enviados ao monitor.
- **Aceite:** decisão em [DECISOES.md](DECISOES.md), com fuso, horário de verão e falha de envio considerados.
- **Testes futuros:** transição `WARNING` → `CRITICAL` simulada dentro da janela.
- **Evidência:** decisão D17. `AutomaticDowntime.is_escalation()` reconhece o crítico coberto pela regra noturna; ele ignora o filtro de manutenção, aparece marcado na tabela e gera notificação e alerta no Telegram. Nenhum comando novo vai ao monitor. Testes em `tests/test_action_results.py`.
- **Limites conhecidos:** só funciona com o aplicativo aberto. Os demais filtros e os estados escolhidos em *Notifications* continuam valendo.
- **Complemento do catálogo:** distinguir supressão na fonte de snooze local (B-041); simular manutenção legítima, falha de comunicação e fim da janela. Nada muda no monitor sem decisão auditada.
- **Origem:** T07

### B-021 — Segurança do downtime por GMUD
Fase 1D · P0 · M · IMPLEMENTADO
- **Problema:** fuso, horário de verão, sobreposição e falha parcial podem ampliar ou perder a janela.
- **Comportamento esperado:** janela, escopo e término previsíveis, com falha parcial reconciliada.
- **Limites:** manter os três cadastros, as palavras-chave e os estados atuais.
- **UX mínima:** prévia dos serviços atingidos antes de ativar.
- **Valor:** mudança coberta sem silenciar o que está fora dela.
- **Dependências:** B-002.
- **Risco de regressão:** alto; envia comandos ao monitor.
- **Aceite:** nada fora do escopo é atingido; término respeitado na virada de horário; tempo esgotado não gera segunda escrita.
- **Testes futuros:** relógio simulado, sobreposição, duplicata e resposta perdida.
- **Evidência:** falha antes do envio é repetida nas coletas seguintes, até 3 tentativas por janela, mesmo após reiniciar; comando enviado nunca é repetido. O término segue o relógio local na virada de horário de verão. A aba *GMUD* lista os alertas atuais atingidos e pede confirmação acima de 7 dias. Testes em `tests/test_action_results.py` e `tests/test_access_gui.py`.
- **Limites conhecidos:** a prévia só conhece os alertas abertos, não todos os serviços do monitor. Se o Nagios estiver em outro fuso, a virada de horário dele não é conhecida.
- **Auditoria de cobertura:** inclui autorização e limites de duração por cadastro.
- **Origem:** T08 · Estudo: RF33

## Fase 2A — Estado da fonte e snapshots

### B-024 — Saúde da fonte e proteção contra falso OK
Fase 2A · P0 · L · IMPLEMENTADO
- **Problema:** falha, filtro ou resposta vazia podem parecer ausência de problemas.
- **Comportamento esperado:** separar saúde da fonte, autenticação, atualidade e estado técnico; manter o último snapshot válido; distinguir vazio válido de erro.
- **Limites:** não inventar saúde do backend quando a API não a fornece.
- **UX mínima:** horário da última coleta válida e indicação ERROR, STALE, AUTH ERROR ou UNKNOWN.
- **Valor:** o analista confia no verde.
- **Dependências:** nenhuma.
- **Risco de regressão:** alto; afeta contadores, cores e notificações.
- **Aceite:** falha não remove incidente nem gera resolução; ações ficam bloqueadas em estado incerto, conforme a política.
- **Testes futuros:** sequências de coleta boa, falha, vazio válido, filtro e recuperação.
- **Evidência:** `GenericServer.source_state` informa OK, STALE, AUTH ERROR, ERROR ou UNKNOWN, e `last_success` guarda o horário da última coleta válida. Uma coleta com falha não altera alertas, contadores, eventos nem automação. Testes em `tests/test_source_state.py`: falha, recuperação e vazio válido nos quatro conectores, com servidor HTTP local. Falta o uso com monitores reais.
- **Política de ações:** API local, MCP, Telegram e downtime automático recusam ações enquanto o estado não for OK. Ações manuais na janela continuam liberadas, com o aviso visível.
- **Limites conhecidos:** vazio causado por falta de permissão no monitor não é detectável. Atraso do próprio monitor não é medido. Coleta que nunca termina depende de B-023. Linha ilegível na página do Nagios é ignorada, como antes.
- **Auditoria de cobertura:** T11 tem prioridade P1 na origem; a saúde do backend pode ser entregue depois da proteção contra falso OK.
- **Origem:** F04, T11 · Estudo: RF29, RF12, RM02

## Fase 2B — Polling e isolamento

### B-133 — Limites de resposta e redirecionamentos
Fase 2B · P1 · S · IMPLEMENTADO
- **Problema:** as conexões com os monitores têm tempo limite, mas não limite de tamanho da resposta nem política própria de redirecionamento.
- **Comportamento esperado:** limite de tamanho com erro claro; redirecionamento para outro servidor tratado de forma explícita.
- **Limites:** preservar logins que dependem de redirecionamento.
- **UX mínima:** erro identificável na linha de status do monitor.
- **Valor:** uma resposta anormal não afeta os outros monitores.
- **Dependências:** B-023.
- **Risco de regressão:** médio; login único costuma redirecionar.
- **Aceite:** resposta acima do limite e redirecionamento recusado aparecem como erro, sem perder os alertas já conhecidos.
- **Testes futuros:** servidor local com resposta grande e redirecionamento.
- **Evidência:** `Nagstamon/http_session.py`: resposta limitada a 64 MB (já descompactada) e a 120 s no total. Redirecionamento para outro servidor ou para conexão sem criptografia é recusado, conforme a D18. Testes em `tests/test_polling.py`.
- **Origem:** B-001 (2026-12-14)

### B-023 — Contrato de polling e isolamento de conectores
Fase 2B · P0 · L · IMPLEMENTADO
- **Problema:** falhas de rede, autenticação ou formato num conector não podem travar os demais.
- **Comportamento esperado:** tempo limite explícito em toda requisição, cancelamento, backoff com jitter e teto, respeito a `Retry-After` e liberação de travas em qualquer falha.
- **Limites:** repetição automática só para leitura.
- **UX mínima:** erro por servidor, sem diálogo bloqueante.
- **Valor:** um monitor fora do ar não derruba a visão dos outros.
- **Dependências:** B-024.
- **Risco de regressão:** alto; altera o ciclo central de coleta.
- **Aceite:** os outros monitores seguem atualizando durante a falha, e a coleta volta sozinha.
- **Testes futuros:** falhas de DNS, TLS e HTTP, 401, 403, 429, 5xx, JSON inválido, vazio válido e resposta parcial.
- **Evidência:** uma thread por servidor; todo conector usa `MonitorSession`, com tempo limite. `schedule_poll()` espaça as coletas em falha, com variação aleatória e teto de 5 minutos. `Retry-After` é respeitado até 15 minutos. Erro inesperado não encerra mais a coleta, e falha ao processar preserva o último estado válido. Testes com servidores HTTP locais em `tests/test_polling.py`.
- **Limites conhecidos:** uma coleta interrompida só para entre blocos ou requisições, não no meio de uma espera de rede (B-025). Página do Nagios cortada sem que o servidor web indique o tamanho não é detectada. DNS não foi simulado à parte: segue o caminho de falha de conexão.
- **Auditoria de cobertura:** testes cobrem também resposta vazia válida e resposta parcial, com o último snapshot preservado.
- **Origem:** F03, T10 · Estudo: RF02, RF24

## Fase 2C — Inicialização e encerramento

### B-025 — Encerramento com prazo global
Fase 2C · P0 · M · IMPLEMENTADO
- **Problema:** ao sair, a espera por conector pode se acumular.
- **Comportamento esperado:** cancelar todos os workers antes de esperar, com prazo único para coleta, notificações, Telegram, API e automações.
- **Limites:** nunca destruir à força uma thread ativa.
- **UX mínima:** nenhuma.
- **Valor:** sair é rápido mesmo com monitores lentos.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio; risco de perder gravação em andamento.
- **Aceite:** o tempo de saída não cresce com o número de monitores bloqueados; sockets fechados e estado salvo.
- **Testes futuros:** 1, 5 e 20 servidores simulados sem resposta.
- **Evidência:** `treeview.py` espera cada thread com limite e abandona as presas; o PR oficial #1259 foi fechado sem merge. Nos testes, o processo às vezes travava no `os._exit` ([baseline](BASELINE.md)); em 2026-12-14, travou em 2 de 3 rodadas da suíte no commit de partida. Agora `shutdown_workers()` avisa todas as threads antes de esperar, com um prazo único de 3 s para coleta, notificações, API, Telegram e scripts (`Nagstamon/shutdown.py`). Comandos em andamento podem terminar e ser registrados; nada novo começa. O processo termina com `quit_process()`, que no Windows usa `TerminateProcess`, como decidido na D19. Com 20 monitores presos, a saída caiu de 60 s para menos de 4,5 s. Testes em `tests/test_lifecycle.py`; nenhuma trava em três rodadas completas.
- **Limites conhecidos:** um script ainda rodando no fim do prazo continua sozinho, sem o resultado no log, como antes. Um pedido de rede de um monitor preso não é interrompido; o processo termina sem esperar por ele.
- **Origem:** F08, F22 · Estudo: RF02, RF15

### B-026 — Inicialização e reconfiguração sem condição de corrida
Fase 2C · P0 · M · IMPLEMENTADO
- **Problema:** há relatos no projeto oficial de crash ao iniciar com monitor inacessível.
- **Comportamento esperado:** abrir, reconfigurar e remover servidores sem crash nem bloqueio da interface.
- **Limites:** não redesenhar a janela.
- **UX mínima:** nenhuma.
- **Valor:** o aplicativo abre mesmo com a rede fora.
- **Dependências:** B-023.
- **Risco de regressão:** médio.
- **Aceite:** funciona com 0, 1 e vários monitores, acessíveis ou não, e ao remover o último.
- **Testes futuros:** inicialização em perfil descartável com servidores simulados.
- **Evidência:** a correção oficial #1257 está na base; #1223 foi fechado sem merge; issues #1127 e #1103 seguem abertas. No fork:
  - editar, remover ou mudar o modo de exibição não espera mais por monitor preso;
  - o monitor editado volta a atualizar o ícone da bandeja;
  - remover o último monitor limpa erro e contagens;
  - notificação de monitor removido e comando da janela que falha não derrubam mais o aplicativo (`0xC0000409`);
  - duas coletas do mesmo monitor não se misturam (`poll_lock`);
  - a página de login web não acelera mais a coleta.
  Testes com 0, 1 e 20 monitores, acessíveis ou presos, em `tests/test_lifecycle.py`.
- **Limites conhecidos:** outras exceções em sinais da janela ainda podem encerrar o aplicativo; só os comandos da tabela foram protegidos. Abrir com o monitor fora do ar foi testado com monitor simulado.
- **Origem:** F26 · Estudo: RF20, RF24

## Fase 2D — Saúde do processo e idempotência

### B-022 — Ações idempotentes com reconciliação
Fase 2D · P0 · L · IMPLEMENTADO
- **Problema:** uma resposta perdida não permite saber se a ação ocorreu, e repetir pode duplicá-la.
- **Comportamento esperado:** ID por ação, alvo e snapshot conferidos antes, execução em série por alvo e consulta ao monitor antes de repetir.
- **Limites:** nenhuma repetição automática de escrita.
- **UX mínima:** resultado "desconhecido" com opção de verificar.
- **Valor:** evita downtime e comentário duplicados.
- **Dependências:** B-002, B-024.
- **Risco de regressão:** alto; alcança todos os canais de ação.
- **Aceite:** repetição e resposta perdida não geram segunda escrita sem confirmação.
- **Testes futuros:** conector simulado que executa e não responde.
- **Evidência:** antes, só o downtime automático registrava a tentativa antes do envio. No pacote 2D, `run_action()` em `agent_api.py`:
  - executa em série os comandos para o mesmo alvo;
  - guarda reconhecimento e downtime com resultado desconhecido e recusa repeti-los, por qualquer canal (MCP, Telegram, downtime automático);
  - na primeira coleta iniciada depois do envio, `reconcile()` registra no `agent_actions.log` `confirmed_later`, ou `not_applied` depois de duas coletas sem o efeito, ou `unverifiable` se o problema sumiu. Só então o comando pode ser enviado de novo.
  - Recheck não altera estado e nunca é bloqueado. Testes em `tests/test_health.py`.
- **Limites conhecidos:** a lista fica só na memória; reiniciar o Nagstamon a esquece (o downtime automático já consulta o log). Ações pela janela não passam por ela: cada clique é uma confirmação do usuário.
- **Origem:** T09 · Estudo: RM12

### B-027 — Heartbeat do aplicativo e dos conectores
Fase 2D · P1 · M · IMPLEMENTADO
- **Problema:** não há sinal externo de que o aplicativo está vivo e coletando.
- **Comportamento esperado:** estado com última tentativa, último sucesso, erro e atualidade; exportação opcional para monitor externo.
- **Limites:** desligado por padrão; sem dados de cliente.
- **UX mínima:** resumo em *Settings* ou no detalhe do servidor.
- **Valor:** descobre-se a parada do próprio vigia.
- **Dependências:** B-024.
- **Risco de regressão:** baixo.
- **Aceite:** o monitor externo distingue processo vivo de coleta saudável.
- **Testes futuros:** parada simulada da coleta e do processo.
- **Evidência:** `Nagstamon/health.py`. Desligado por padrão (`heartbeat_file`); ligado em *Settings*, *Integrations*, *Health*. A cada 30 s, `heartbeat.json` na pasta de configuração recebe pid, versão, horário e, por servidor, estado da fonte, última tentativa, último sucesso, coleta em andamento, travamento e reinícios. Sem problemas, endereços nem textos de erro. Ao sair, `running: false` distingue o fechamento de uma queda; um arquivo velho indica processo ou janela parados.
- **Limites conhecidos:** os nomes dos servidores aparecem no arquivo. Não há exportação ativa para um monitor externo: ele lê o arquivo.
- **Extensão proposta (benchmark):** NV36: a saúde de ITSM, canais e armazenamento fica no B-157.
- **Origem:** B67 · Estudo: RM02

### B-028 — Watchdog de progresso
Fase 2D · P1 · M · IMPLEMENTADO
- **Problema:** uma coleta travada pode passar despercebida.
- **Comportamento esperado:** detectar falta de progresso e recuperar com limite e backoff.
- **Limites:** sem reinício infinito; nunca repetir ação que altera estado.
- **UX mínima:** aviso no servidor afetado.
- **Valor:** recuperação sem intervenção.
- **Dependências:** B-023, B-027.
- **Risco de regressão:** médio.
- **Aceite:** travamento simulado é sinalizado e recuperado ou declarado desconhecido, com registro.
- **Testes futuros:** worker travado, recuperado e reincidente.
- **Evidência:** `Watchdog` em `Nagstamon/health.py` e `watchdog_tick()` em `qui/widgets/statuswindow.py`, ligado por padrão (`watchdog_enabled`, desligável na mesma aba). A coleta sem fim por 5 min ganha um objeto e um worker novos, sem esperar o antigo, como na edição do 2C; a paciência dobra a cada reinício seguido, até 3. Depois só fica o aviso no servidor. Um sucesso zera a contagem. Nenhuma ação é repetida. Testes em `tests/test_health.py`, incluindo a janela.
- **Limites conhecidos:** a thread presa continua até o pedido de rede terminar sozinho.
- **Origem:** B68 · Estudo: RM02

## Fase 2E — Compatibilidade crítica

### B-006 — Compatibilidade com versões dos monitores
Fase 2E · P1 · L · PARCIAL
- **Problema:** issues do projeto oficial podem afetar o fork: Nagios 4.5.12 com CSRF (#1230), Zabbix 7.4 (#1213), Zabbix sem Super Admin (#1174) e crash com servidor inacessível na inicialização (#1127, #1103).
- **Comportamento esperado:** cada issue confirmada ou descartada no fork; as confirmadas viram itens próprios.
- **Limites:** fora do escopo: testar em monitor de produção.
- **UX mínima:** nenhuma.
- **Valor:** o fork continua funcionando após atualizações dos monitores.
- **Dependências:** nenhuma.
- **Risco de regressão:** baixo na verificação; a avaliar em cada correção.
- **Aceite:** matriz de versões suportadas com evidência.
- **Testes futuros:** respostas gravadas e sanitizadas, ou laboratório próprio.
- **Evidência:** laboratório local de 2026-12-15 ([matriz](BASELINE.md#compatibilidade-com-versões-dos-monitores)). Confirmadas: #1230 (B-134); falhas novas em B-135 a B-138. Não reproduzidas: #1213 com `lastEvent` vazio, já tratado; #1174, pois um usuário comum coleta e reconhece; #1127 e #1103, pois o aplicativo abre com Zabbix inacessível. Falta: Nagios XI.
- **Complemento do catálogo:** inclui Nagios XI, usuário sem Super Admin, permissões mínimas e mapa de capacidades por versão. Correções podem ser entregues nas fases 2 ou 6A.
- **Auditoria de cobertura:** prioridade de origem P0/P1. Vira P0 se uma falha de ação ou de coleta for confirmada em versão atual do monitor.
- **Extensão proposta (benchmark):** NV34: o adaptador dedicado ao Nagios XI é o B-147. Aqui fica só a conferência do conector atual.
- **Origem:** T12 · Estudo: RF23, RF24, RM20, RM22

### B-013 — Telegram com bot real
Fase 2E · P1 · S · A VERIFICAR
- **Problema:** o Telegram só foi testado com transporte simulado.
- **Comportamento esperado:** alertas, comandos e confirmações funcionam com um bot real.
- **Limites:** fora do escopo: executar ações em monitor de produção durante o teste.
- **UX mínima:** nenhuma.
- **Valor:** recurso já divulgado passa a ter validação.
- **Dependências:** o dono fornecer um bot de teste pela interface.
- **Risco de regressão:** nenhum.
- **Aceite:** `/status`, `/problemas`, teste de envio, cancelamento e chat não permitido conferidos e registrados.
- **Testes futuros:** roteiro manual com perfil descartável.
- **Evidência:** `tests/test_telegram_bot.py`.
- **Origem:** roadmap anterior ou inspeção de 2026-12-13

### B-134 — Ações no Nagios 4.5.12 ou mais novo
Fase 2E · P0 · M · IMPLEMENTADO
- **Problema:** o Nagios exige um cookie e o campo `nagFormId` em cada comando; o fork não envia, e reconhecimento, downtime e recheck são recusados. O resultado aparece como "desconhecido", embora o monitor tenha recusado.
- **Comportamento esperado:** obter o formulário do comando, devolver cookie e campo, e tratar a mensagem de CSRF como recusa.
- **Limites:** sem orientar a desligar a proteção do Nagios; versões sem o campo continuam como hoje.
- **UX mínima:** nenhuma.
- **Valor:** o fork continua agindo depois de atualizar o Nagios.
- **Dependências:** B-006.
- **Risco de regressão:** alto; todas as ações do Nagios passam por aqui.
- **Aceite:** as ações funcionam no 4.5.11 e no 4.5.15.
- **Testes futuros:** laboratório com as duas versões e respostas gravadas.
- **Evidência:** laboratório de 2026-12-15 ([matriz](BASELINE.md#compatibilidade-com-versões-dos-monitores)); enviar cookie e campo à mão foi aceito no 4.5.15. **Corrigido em 2026-12-15:** `send_command()` e `csrf_form_id()` em `Generic.py` devolvem o cookie no campo `nagFormId`. Um comando só é repetido, uma vez, quando o Nagios o recusou por falta do cookie. Reconhecimento, downtime e recheck aceitos e visíveis no 4.5.11 e no 4.5.15; envio de resultado de check só com servidor simulado. Testes em `tests/test_monitor_versions.py`.
- **Origem:** B-006, issue oficial #1230

### B-135 — Downtime no Zabbix
Fase 2E · P0 · S · IMPLEMENTADO
- **Problema:** o ID do host fica só nos serviços, e o downtime sai com ID vazio no 7.0. O 7.4 também não aceita mais `hostids`.
- **Comportamento esperado:** enviar o ID do host no formato de cada versão.
- **Limites:** a permissão para criar manutenção continua sendo do Zabbix.
- **UX mínima:** nenhuma.
- **Valor:** o recurso passa a funcionar.
- **Dependências:** B-006.
- **Risco de regressão:** médio; isolar por versão.
- **Aceite:** downtime criado no 7.0 e no 7.4 por um usuário com permissão.
- **Testes futuros:** laboratório e respostas gravadas.
- **Evidência:** laboratório de 2026-12-15: falhou nas duas versões; no 7.0, preencher o ID bastou. **Corrigido em 2026-12-15:** o host recebe o ID na coleta; a partir do 7.0 vai em `hosts`, antes disso em `hostids`. Downtime criado no 7.0.32 e no 7.4.16; versões anteriores ao 7.0 só com resposta simulada. Vale só para o downtime do host; o de um problema está no B-139. Testes em `tests/test_monitor_versions.py`.
- **Origem:** B-006

### B-136 — Zabbix (problem based) no 7.4
Fase 2E · P0 · S · IMPLEMENTADO
- **Problema:** o conector envia o campo `auth`, que o 7.4 não aceita, e nenhuma coleta funciona.
- **Comportamento esperado:** autenticar por cabeçalho nas versões que o suportam, como o outro conector.
- **Limites:** versões antigas continuam com o campo.
- **UX mínima:** nenhuma.
- **Valor:** o conector volta a coletar em versão atual.
- **Dependências:** B-006.
- **Risco de regressão:** médio; isolar por versão.
- **Aceite:** coleta no 7.0 e no 7.4.
- **Testes futuros:** laboratório e respostas gravadas.
- **Evidência:** laboratório de 2026-12-15: erro `unexpected parameter "auth"` com os três papéis de usuário. **Corrigido em 2026-12-15:** a partir do 6.4 a autenticação vai no cabeçalho. Coleta no 7.0.32 e no 7.4.16 com os três papéis. Testes em `tests/test_monitor_versions.py`.
- **Origem:** B-006

### B-137 — Ações no Zabbix por agentes e Telegram
Fase 2E · P1 · S · IMPLEMENTADO
- **Problema:** a lista de problemas informa o nome do serviço, mas a ação procura pelo ID do trigger e recusa o pedido.
- **Comportamento esperado:** o nome mostrado na lista serve para agir.
- **Limites:** nomes repetidos no mesmo host precisam de erro claro ou de ID.
- **UX mínima:** nenhuma.
- **Valor:** agentes e Telegram passam a agir no Zabbix.
- **Dependências:** B-006.
- **Risco de regressão:** médio; a conferência depois da coleta (B-022) usa a mesma chave.
- **Aceite:** reconhecimento pelo nome listado é aceito e conferido.
- **Testes futuros:** conector simulado e laboratório.
- **Evidência:** leitura do código e laboratório de 2026-12-15: pela janela o reconhecimento funciona; pela API, não. **Corrigido em 2026-12-15:** `find_services()` em `agent_api.py` aceita o nome listado, inclusive na conferência posterior. Nome repetido no mesmo host é recusado com erro claro. Reconhecimento e downtime pelo nome aceitos no 7.0.32 e no 7.4.16. Testes em `tests/test_monitor_versions.py`.
- **Origem:** B-006

### B-138 — Trigger do Zabbix sem itens
Fase 2E · P1 · S · IMPLEMENTADO
- **Problema:** um trigger devolvido sem itens gera um erro, e a coleta inteira do servidor falha.
- **Comportamento esperado:** o problema aparece sem o valor do item e os demais continuam.
- **Limites:** nenhum.
- **UX mínima:** nenhuma.
- **Valor:** uma resposta parcial não esconde os outros alertas.
- **Dependências:** B-006.
- **Risco de regressão:** baixo.
- **Aceite:** resposta com um trigger sem itens mostra todos os problemas.
- **Testes futuros:** resposta simulada.
- **Evidência:** reproduzido em 2026-12-15 só com resposta simulada. **Corrigido em 2026-12-15:** vale para os dois conectores Zabbix, que tinham a mesma falha. Só com resposta simulada, em `tests/test_monitor_versions.py`.
- **Origem:** B-006, issue oficial #1213

### B-139 — Alcance do downtime no Zabbix
Fase 2E · P1 · M · IMPLEMENTADO
- **Problema:** o downtime de um serviço cria uma manutenção para o host, filtrada por uma tag `triggerid` que os problemas não têm. O Zabbix não suprime nenhum problema, mas o fork mostra todos os problemas do host como em downtime.
- **Comportamento esperado:** o downtime vale no Zabbix para o problema escolhido, e o fork marca só o que está de fato suprimido.
- **Limites:** sem criar tags nos triggers do usuário sem decisão do dono.
- **UX mínima:** informar o alcance quando ele for o host inteiro.
- **Valor:** nenhum alerta é dado como silenciado por engano.
- **Dependências:** B-135; decisão do dono entre silenciar o host inteiro ou suprimir só o problema (`event.acknowledge`, ação 32).
- **Risco de regressão:** médio; muda o efeito no monitor.
- **Aceite:** com dois problemas no mesmo host, o downtime de um não altera o outro, ou o alcance é informado antes.
- **Testes futuros:** laboratório com dois problemas no mesmo host.
- **Evidência:** laboratório de 2026-12-15, no 7.0.32 e no 7.4.16: manutenção ativa, os dois problemas com `suppressed` igual a 0 e ambos marcados no fork. Comportamento herdado do oficial, que o B-135 escondia. **Corrigido em 2026-12-15** (decisão D21): `suppress_problem()` em `Zabbix.py` suprime só o problema, e `get_suppressed_events()` marca só o que o Zabbix informa como suprimido. Conferido no 7.0.32 e no 7.4.16 com o papel *User*. Testes em `tests/test_monitor_versions.py`.
- **Origem:** validação do B-135

## Fase 3A — Testes, CI e cadeia de suprimentos

### B-003 — CI executar os testes do fork
Fase 3A · P1 · M · IMPLEMENTADO
- **Problema:** o workflow usa `unittest`, que não coleta testes no estilo `pytest`. Ele também publica imagens no registro do projeto oficial, o que pode falhar no fork.
- **Comportamento esperado:** o CI do fork roda a mesma suíte usada localmente, com permissões mínimas.
- **Limites:** fora do escopo: publicar pacotes ou releases.
- **UX mínima:** nenhuma.
- **Valor:** regressões aparecem antes do merge.
- **Dependências:** nenhuma.
- **Risco de regressão:** baixo; não altera o aplicativo.
- **Aceite:** a contagem de testes do CI confere com a local, descontados os pulos documentados por plataforma.
- **Testes futuros:** execução do workflow em branch.
- **Evidência:** `fork-ci.yml`. Primeira execução em 2026-12-16 (commit `0c1c3bcd`): auditoria aprovada; testes com 986 aprovados, 1 pulado e 1 falha, um teste que pesquisava o histórico antes de o disco terminar. O teste foi corrigido, e a execução seguinte (commit `f0038261`) passou inteira, com a mesma contagem local: 1056 aprovados e 1 pulado. `ruff` adotado em 2026-12-22, por decisão do dono: `ruff.toml` e o trabalho `lint` do CI.
- **Complemento do catálogo:** inclui lint existente, `pip check`, varredura de CVEs e revisão das actions, com fixtures determinísticas. Falha crítica derruba o pipeline; pulos são documentados; testes não mudam para esconder erro.
- **Origem:** T16

### B-032 — Política de dependências
Fase 3A · P1 · M · IMPLEMENTADO
- **Problema:** a maioria das dependências não tem versão fixada nem varredura de CVE.
- **Comportamento esperado:** um único bot, grupos pequenos, licença e CVE conferidos, revisão humana.
- **Limites:** passar no build não basta para aceitar atualização.
- **UX mínima:** nenhuma.
- **Valor:** menos risco na cadeia de suprimentos.
- **Dependências:** B-003.
- **Risco de regressão:** médio; Qt e Windows são sensíveis.
- **Aceite:** relatório reproduzível de vulnerabilidades; atualização com falha crítica é barrada.
- **Testes futuros:** atualização simulada com versão vulnerável.
- **Evidência:** decisão D22. `build/requirements/windows-lock.txt` fixa as versões testadas; o job `audit` de `fork-ci.yml` roda o `pip-audit`, que barra qualquer falha conhecida; `dependabot.yml` abre no máximo dois PRs agrupados por mês. Em 2026-12-15, nenhuma falha conhecida nas versões fixadas, e uma versão antiga do `requests`, usada como simulação, foi barrada. A licença continua sendo conferida na revisão de cada PR.
- **Origem:** F11 · Estudo: RF02, RM26

### B-033 — Promoção entre branches
Fase 3A · P2 · S · PARCIAL
- **Problema:** a branch padrão recebe desenvolvimento e publicação ao mesmo tempo.
- **Comportamento esperado:** fluxo documentado de promoção, com proteção e permissões mínimas.
- **Limites:** código não confiável nunca roda em workflow privilegiado.
- **UX mínima:** nenhuma.
- **Valor:** versão pública mais estável.
- **Dependências:** B-003.
- **Risco de regressão:** baixo.
- **Aceite:** promoção exige revisão e CI; nada é promovido sozinho.
- **Testes futuros:** PR de teste aprovado e recusado.
- **Evidência:** fluxo descrito na decisão D22; o CI roda PRs só com permissão de leitura. Falta o dono ativar a proteção da branch no GitHub.
- **Origem:** F13 · Estudo: RF02

## Fase 3B — Build, instalador e distribuição

Adiada para o fim do roadmap (decisão D23). Os scripts citados nas evidências foram removidos e continuam no histórico do Git, até o commit `5a3996df`.

### B-008 — Empacotamento Qt e som no executável
Fase 3B · P1 · S · A VERIFICAR
- **Problema:** pelo código-fonte aparece aviso de QtMultimedia; não se sabe se o som toca no exe.
- **Comportamento esperado:** notificação sonora funciona no exe, ou a limitação fica documentada.
- **Limites:** fora do escopo: trocar a biblioteca de áudio.
- **UX mínima:** nenhuma.
- **Valor:** alerta sonoro confiável.
- **Dependências:** nenhuma.
- **Risco de regressão:** baixo.
- **Aceite:** resultado registrado para código-fonte e exe.
- **Testes futuros:** smoke manual no Windows 11.
- **Evidência:** roadmap anterior, *Pendências conhecidas*.
- **Complemento do catálogo:** escopo ampliado para o empacotamento Qt: validar QtMultimedia, WebEngine e SVG. Instalação incompleta falha com diagnóstico claro, não com crash. Áudio e temas entram no smoke.
- **Origem:** T15 · Estudo: RF26

### B-029 — Build Windows independente
Fase 3B · P1 · M · PARCIAL
- **Problema:** os workflows herdados dependem da infraestrutura do projeto oficial.
- **Comportamento esperado:** pipeline próprio gera portátil e instalador x64, sem segredos do oficial.
- **Limites:** gerar build não é publicar release.
- **UX mínima:** nenhuma.
- **Valor:** qualquer pessoa obtém um pacote verificável.
- **Dependências:** B-003.
- **Risco de regressão:** baixo para o aplicativo.
- **Aceite:** artefatos ligados ao commit, com smoke test e checksum.
- **Testes futuros:** execução em branch e abertura do pacote em VM limpa.
- **Evidência:** o build local existe em `build/build.py`; o do CI não foi executado no fork.
- **Origem:** F09 · Estudo: RF07

### B-030 — Distribuição rastreável e rollback
Fase 3B · P1 · M · PROPOSTO
- **Problema:** não há release do fork com origem, integridade e retorno definidos.
- **Comportamento esperado:** versionamento, changelog, SHA-256, SBOM, canais estável e experimental, e rollback.
- **Limites:** nenhuma publicação automática; assinatura digital só avaliada, sem presumir certificado.
- **UX mínima:** nenhuma.
- **Valor:** usuário sabe o que instala e consegue voltar.
- **Dependências:** B-029, B-032.
- **Risco de regressão:** médio na atualização de perfis.
- **Aceite:** atualizar e voltar preserva o perfil; artefato rastreável ao commit.
- **Testes futuros:** instalação, atualização e retorno em VM.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Origem:** T17 · Estudo: RF19, RM26

### B-031 — Instalador Windows rápido e seguro
Fase 3B · P1 · S · PARCIAL
- **Problema:** compressão alta pode deixar a instalação lenta, e o encerramento do aplicativo precisa atingir só o processo certo.
- **Comportamento esperado:** encerrar uma vez e só quando necessário; compressão escolhida por medição.
- **Limites:** não encerrar processos de outro produto.
- **UX mínima:** nenhuma.
- **Valor:** instalação previsível.
- **Dependências:** B-029.
- **Risco de regressão:** baixo.
- **Aceite:** tempos medidos de instalação, atualização e remoção; configuração preservada.
- **Testes futuros:** VM com o aplicativo aberto e fechado.
- **Evidência:** o encerramento já ocorre uma vez em `build/windows/nagstamon.iss`, não por arquivo; a compressão é `lzma2/ultra64`.
- **Origem:** F25 · Estudo: RF19

## Fase 4A — Pesquisa, filtros, comentários e tabela

### B-034 — Comentários e histórico do monitor
Fase 4A · P1 · L · IMPLEMENTADO
- **Problema:** para ler comentários, o analista precisa abrir o monitor.
- **Comportamento esperado:** coluna opcional com o último comentário e painel com autor, data, link e cópia sanitizada.
- **Limites:** só leitura; notas locais ficam separadas; autor desconhecido não é inventado.
- **UX mínima:** coluna na aba *Columns* e seção no detalhe.
- **Valor:** contexto sem trocar de tela.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio; mais consultas ao monitor.
- **Aceite:** distingue "sem comentário" de "indisponível"; carregar não trava a tabela.
- **Testes futuros:** conectores simulados com, sem e sem suporte a comentários.
- **Evidência:** `comments.py`, `qui/dialogs/comments.py` e `tests/test_comments.py`; lido em Nagios 4.5.11 e 4.5.15 e Zabbix 7.0 e 7.4 em 2026-12-16. Dynatrace aparece como sem suporte.
- **Auditoria de cobertura:** ordenar por data, mostrar link da origem ou do chamado. A coluna usa o snapshot atual; o painel completo entra quando B-042 existir.
- **Origem:** F06 · Estudo: RF08

### B-036 — Filtros por duração, tentativas e grupos
Fase 4A · P1 · M · IMPLEMENTADO
- **Problema:** duração e tentativa só são filtradas por regex, sem comparação numérica.
- **Comportamento esperado:** comparar com operador e unidade, incluir e excluir, e combinar com grupos.
- **Limites:** filtra só a visão local; regex validada e limitada.
- **UX mínima:** campos na tela de filtros atual.
- **Valor:** menos ruído com regras compreensíveis.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio; filtros existentes precisam manter o resultado.
- **Aceite:** combinações corretas; estado sem suporte é distinto de vazio.
- **Testes futuros:** tabela de casos por operador, unidade e conector.
- **Evidência:** `numeric_filters.py` e `tests/test_numeric_filters.py`; as regex continuam como eram.
- **Origem:** F16 · Estudo: RF10, RF28

### B-037 — Pesquisa global
Fase 4A · P1 · M · IMPLEMENTADO
- **Problema:** não há busca na tabela de alertas.
- **Comportamento esperado:** buscar em host, serviço, mensagem, origem, ambiente, tags e responsável, quando existirem.
- **Limites:** não altera filtros salvos.
- **UX mínima:** campo na barra superior, com limpar e aviso de filtro ativo.
- **Valor:** localizar um alerta em segundos.
- **Dependências:** nenhuma.
- **Risco de regressão:** baixo.
- **Aceite:** resposta fluida com 5 mil linhas; quantidade oculta sempre visível.
- **Testes futuros:** conjunto grande, termos acentuados e combinação com filtros.
- **Evidência:** `alert_search.py` e `tests/test_alert_table.py`; cerca de 10 ms com 5 mil linhas. Busca em monitor, host, serviço, status, mensagem e comentário visível; ambiente, tags e responsável ainda não existem na tabela.
- **Auditoria de cobertura:** com debounce; funciona sobre os dados já carregados, sem banco novo.
- **Origem:** B08 · Estudo: RM04, RM05, RM08

### B-043 — Estabilidade de seleção e foco na atualização
Fase 4A · P1 · M · IMPLEMENTADO
- **Problema:** atualizar a tabela pode deslocar seleção ou foco.
- **Comportamento esperado:** preservar seleção e foco por identidade.
- **Limites:** sem mudar o visual.
- **UX mínima:** nenhuma.
- **Valor:** evita agir na linha errada.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio.
- **Aceite:** atualizar com menu aberto ou linha selecionada nunca troca o alvo.
- **Testes futuros:** atualização simulada com inserção, remoção e reordenação.
- **Evidência:** `treeview.py` (`remember_selection`, `restore_selection`, `show_data`) e `tests/test_alert_table.py`, com inserção, remoção, reordenação e menu aberto.
- **Auditoria de cobertura:** inclui cintilação, hover, margens e deslocamento de texto, com teste visual no Windows.
- **Origem:** F20 · Estudo: RF13

### B-046 — Padrão de UX incremental
Fase 4A · P1 · S · IMPLEMENTADO
- **Problema:** recursos novos podem fragmentar a interface.
- **Comportamento esperado:** critérios comuns para atualidade, filtros ativos, retorno de ações, teclado e confirmação.
- **Limites:** sem reescrita nem telas vazias.
- **UX mínima:** reutiliza janelas, menus, colunas e temas.
- **Valor:** aprendizado preservado.
- **Dependências:** nenhuma.
- **Risco de regressão:** baixo.
- **Aceite:** cada entrega com tela traz comparação com a base, sem regressão de bandeja e barra compacta.
- **Testes futuros:** roteiro visual nos temas NOC e clássico.
- **Evidência:** capturas dos temas NOC e clássico comparadas com a base em 2026-12-16; barra compacta em `tests/test_alert_table.py`. Falta o teste manual do dono.
- **Origem:** T18 · Estudo: RM05

## Fase 4B — Produtividade e detalhes

### B-038 — Filtros favoritos
Fase 4B · P1 · M · IMPLEMENTADO
- **Problema:** combinações de filtro precisam ser refeitas.
- **Comportamento esperado:** salvar, editar, remover e reaplicar filtros nomeados por perfil.
- **Limites:** sem compartilhamento entre usuários.
- **UX mínima:** lista junto da pesquisa.
- **Valor:** troca rápida de foco.
- **Dependências:** B-036, B-037.
- **Risco de regressão:** baixo.
- **Aceite:** reabrir restaura as regras; filtro inválido é informado e ignorado.
- **Testes futuros:** persistência, edição e valor corrompido.
- **Evidência:** `saved_views.py`, `qui/widgets/saved_views.py` e `tests/test_saved_views.py`.
- **Origem:** B09 · Estudo: RM05, RM08

### B-041 — Snooze local
Fase 4B · P1 · M · IMPLEMENTADO
- **Problema:** só existe silenciar por ACK ou downtime no monitor.
- **Comportamento esperado:** ocultar ou silenciar localmente por prazo, com motivo e escopo.
- **Limites:** não envia ACK nem downtime; crítico nunca é silenciado sem aviso.
- **UX mínima:** menu de contexto e indicador de itens em snooze.
- **Valor:** foco sem alterar o monitor.
- **Dependências:** B-024.
- **Risco de regressão:** médio; pode esconder problema.
- **Aceite:** expiração e agravamento trazem o alerta de volta; tudo auditado.
- **Testes futuros:** relógio simulado, agravamento e reinício.
- **Evidência:** `alert_marks.py`, `qui/dialogs/snooze.py`, `tests/test_alert_marks.py` e `tests/test_snooze.py`; registro em `agent_actions.log`.
- **Origem:** B12 · Estudo: RM03

### B-042 — Painel de detalhes do alerta
Fase 4B · P1 · M · IMPLEMENTADO
- **Problema:** a mensagem completa e os metadados não cabem na tabela.
- **Comportamento esperado:** painel ou diálogo com mensagem, metadados, ações existentes, link nativo e estado da fonte.
- **Limites:** começa só com dados já carregados.
- **UX mínima:** painel lateral opcional.
- **Valor:** entender sem abrir o navegador.
- **Dependências:** nenhuma.
- **Risco de regressão:** médio no foco da janela.
- **Aceite:** abrir não fecha a tabela, não muda o foco nem espera a rede.
- **Testes futuros:** atualização da lista com o painel aberto.
- **Evidência:** `qui/widgets/details.py` e `tests/test_details.py`.
- **Origem:** B16 · Estudo: RM05

### B-007 — Variáveis no tooltip de ações
Fase 4B · P2 · S · IMPLEMENTADO
- **Problema:** `$STATUS$` e `$DURATION$` funcionam, mas não aparecem no tooltip.
- **Comportamento esperado:** o tooltip lista todas as variáveis aceitas.
- **Limites:** fora do escopo: criar variáveis.
- **UX mínima:** nenhuma.
- **Valor:** o recurso pode ser descoberto na própria tela.
- **Dependências:** nenhuma; o PR oficial #1274 já inclui.
- **Risco de regressão:** baixo.
- **Aceite:** tooltip e variáveis aceitas conferem.
- **Testes futuros:** comparação automática entre as duas listas.
- **Evidência:** `settings_action.ui` e a comparação automática em `tests/test_long_messages.py`.
- **Origem:** roadmap anterior ou inspeção de 2026-12-13

### B-039 — Workspaces locais
Fase 4B · P2 · M · IMPLEMENTADO
- **Problema:** um só arranjo serve a todas as situações.
- **Comportamento esperado:** conjuntos de conectores visíveis, filtros, colunas e layout.
- **Limites:** trocar de visão não desconecta monitor.
- **UX mínima:** seletor na barra superior.
- **Valor:** adapta a tela à função do turno.
- **Dependências:** B-038.
- **Risco de regressão:** médio; convive com as chaves atuais.
- **Aceite:** credenciais isoladas; perfil antigo vira o workspace padrão.
- **Testes futuros:** migração, troca e remoção.
- **Evidência:** `saved_views.py`, `qui/widgets/saved_views.py` e `tests/test_saved_views.py`; só guarda chaves de uma lista fixa, sem credenciais.
- **Origem:** B10 · Estudo: RM05

### B-040 — Fixar alertas
Fase 4B · P2 · S · IMPLEMENTADO
- **Problema:** um alerta acompanhado se perde na ordenação.
- **Comportamento esperado:** fixar no topo, com marca visível.
- **Limites:** não muda a severidade nem a prioridade.
- **UX mínima:** item no menu de contexto.
- **Valor:** acompanhamento contínuo.
- **Dependências:** B-043.
- **Risco de regressão:** baixo.
- **Aceite:** persiste pela identidade; alerta resolvido não vira fantasma.
- **Testes futuros:** resolução, retorno e reinício.
- **Evidência:** `alert_marks.py`, `tests/test_alert_marks.py` e `tests/test_pins.py`. Um alerta fixado que some por 30 dias é esquecido.
- **Origem:** B11 · Estudo: RM05

### B-044 — Mensagens longas legíveis
Fase 4B · P2 · S · IMPLEMENTADO
- **Problema:** mensagens extensas são cortadas na linha.
- **Comportamento esperado:** quebra, expansão ou tooltip, com densidade configurável.
- **Limites:** altura padrão da linha mantida.
- **UX mínima:** opção em *Display*.
- **Valor:** leitura completa em tela cheia.
- **Dependências:** nenhuma.
- **Risco de regressão:** baixo.
- **Aceite:** texto integral acessível sem travar a rolagem, nos dois temas.
- **Testes futuros:** mensagens de 10 mil caracteres e sem espaços.
- **Evidência:** `alert_text.py` e `tests/test_long_messages.py`; opção *Lines per alert* em *Display*.
- **Desempenho:** em 2026-12-21, a quebra passou a medir prefixos progressivamente maiores até encontrar o limite da coluna. O teste cobre as larguras próximas à mudança de intervalo, a cópia integral e a renderização em NOC e Classic.
- **Origem:** F21 · Estudo: RF14

### B-045 — Atalhos configuráveis
Fase 4B · P2 · M · IMPLEMENTADO
- **Problema:** quase toda operação exige mouse.
- **Comportamento esperado:** atalhos para pesquisa, navegação, atualização e ações.
- **Limites:** ação que altera estado sempre pede confirmação.
- **UX mínima:** lista editável em *Settings*.
- **Valor:** rapidez e acessibilidade.
- **Dependências:** B-037.
- **Risco de regressão:** médio; conflito com atalhos do sistema.
- **Aceite:** conflitos detectados; atalho respeita o foco e o alvo selecionado.
- **Testes futuros:** teclado em tabela, pesquisa e diálogos.
- **Evidência:** `shortcuts.py`, aba *Shortcuts* e `tests/test_shortcuts.py`.
- **Origem:** B19

## Fase 4C — Visões opcionais

### B-035 — Visão de itens saudáveis
Fase 4C · P2 · M · IMPLEMENTADO
- **Problema:** não é possível ver o inventário que está UP ou OK.
- **Comportamento esperado:** visão e contadores separados, quando a API fornece o estado.
- **Limites:** não deduzir UP pela falta de alerta; não misturar com problemas.
- **UX mínima:** alternância opcional.
- **Valor:** confirma cobertura do monitoramento.
- **Dependências:** B-024.
- **Risco de regressão:** médio na carga do monitor.
- **Aceite:** fonte parcial é informada; consulta paginada.
- **Testes futuros:** inventário grande simulado e fonte sem suporte.
- **Evidência:** `Nagstamon/monitor_inventory.py`: contagens do próprio monitor (`statusjson.cgi` do Nagios 4: hosts UP e serviços OK; Zabbix: triggers OK, que não tem estado de host), no máximo a cada 15 minutos, só com a chave `inventory_enabled` ligada (desligada por padrão); falha mantém os números anteriores e avisa; tipo sem suporte é informado. Contadores no topo da janela *Tree of alerts*. Lista sob demanda pelo botão *List what is fine...* da árvore: um monitor por vez, lida em segundo plano (`read_healthy()`: `statusjson.cgi` hostlist/servicelist do Nagios 4; `trigger.get` com valor OK no Zabbix), no máximo 5000 itens mostrados com aviso do corte; falha e tipo sem suporte viram texto. Testes em `tests/test_monitor_inventory.py`. **Não executado:** testes contra monitor real.
- **Origem:** F15 · Estudo: RF09, RM05

### B-061 — Comparação de métricas sob demanda
Fase 4C · P2 · L · IMPLEMENTADO
- **Problema:** para ver a tendência, é preciso abrir o monitor.
- **Comportamento esperado:** séries obtidas da API do monitor, com unidade e intervalo compatíveis.
- **Limites:** não coletar nem armazenar métricas.
- **UX mínima:** gráfico no detalhe.
- **Valor:** diagnóstico mais rápido.
- **Dependências:** B-042.
- **Risco de regressão:** médio; carga no monitor.
- **Aceite:** fonte, unidade, fuso e lacunas visíveis; falta de API informada.
- **Testes futuros:** séries com buracos e unidades diferentes.
- **Evidência:** `Nagstamon/metric_series.py` e `qui/widgets/metric_chart.py`: *Metrics...* no menu do alerta pede ao Zabbix, em segundo plano e só quando clicado, as séries dos itens da trigger (`host.get`, `trigger.get`, `history.get`, no máximo 5000 valores por item, 1 a 72 horas). Nada é guardado. A janela diz fonte, unidade, fuso, lacunas e corte; só séries da mesma unidade dividem um gráfico; lacunas ficam vazias; valor que não é número não é desenhado. Nagios e Dynatrace: a janela diz que não há séries que o Nagstamon leia. Testes em `tests/test_metric_series.py` e `tests/test_history_window.py`. **Não executado:** leitura contra Zabbix real.
- **Origem:** B18 · Estudo: RM05

### B-090 — Árvore de serviços
Fase 4C · P2 · L · IMPLEMENTADO
- **Problema:** a tabela não mostra hierarquia.
- **Comportamento esperado:** ambiente, sistema, host e serviço, com agregação explícita.
- **Limites:** visão alternativa; a compacta continua.
- **UX mínima:** aba ou alternância.
- **Valor:** entende o alcance rapidamente.
- **Dependências:** B-024.
- **Risco de regressão:** médio.
- **Aceite:** desconhecido nunca vira saudável; sem mapeamento fica visível.
- **Testes futuros:** árvores com estado misto e desconhecido.
- **Evidência:** `Nagstamon/service_tree.py` (cliente, ambiente, sistema, host com monitor e serviço; pior estado e contagem em cada nível; ramo *not in the catalog* para o que não está mapeado; monitor com dado velho aparece como UNKNOWN e nunca como bom) e janela *Tree of alerts...*, que mantém aberto o que estava aberto. A tabela não muda. Testes em `tests/test_service_tree.py`. Só entram alertas: o que não tem alerta não aparece, em vez de virar saudável.
- **Auditoria de cobertura:** primeira versão por monitor, ambiente e host. O nível de sistema entra quando B-091 existir.
- **Extensão proposta (benchmark):** NV26: com B-151, a árvore ganha o nível de cliente; mapas dentro de mapas ficam no B-148.
- **Origem:** B17 · Estudo: RM05, RM08

## Fase 5A — Eventos, persistência e timeline

### B-048 — Modelo canônico mínimo de eventos
Fase 5A · P1 · L · IMPLEMENTADO
- **Problema:** a identidade atual mistura monitor, host, serviço e estado, sem ciclo de vida.
- **Comportamento esperado:** IDs por instância, recurso e alerta; estado nativo e normalizado; horários, revisão, integridade e proveniência.
- **Limites:** só o necessário para o histórico; conectores atuais continuam iguais.
- **UX mínima:** nenhuma.
- **Valor:** base para histórico e correlação.
- **Dependências:** B-024.
- **Risco de regressão:** alto; afeta várias camadas.
- **Aceite:** evento fora de ordem, repetido ou parcial não corrompe o ciclo.
- **Testes futuros:** sequências geradas com replay e falha.
- **Evidência:** `compare()` em `history.py` e `tests/test_history.py` (repetição, atraso, relógio corrigido, reinício). Versão mínima; as diretrizes completas estão em [ARQUITETURA.md](ARQUITETURA.md#modelo-canônico-de-evento-planejado).
- **Auditoria de cobertura:** versão mínima primeiro: identidade e atualidade. Campos extras entram quando um item precisar.
- **Origem:** T19 · Estudo: RM01, RM02

### B-049 — Histórico local persistente
Fase 5A · P1 · L · IMPLEMENTADO
- **Problema:** só as ocorrências recentes são guardadas, sem conteúdo nem resolução.
- **Comportamento esperado:** eventos e transições em SQLite, com migração, retenção, limites, cópia e restauração.
- **Limites:** sem segredos nem payload desnecessário; sem uso em pasta de rede.
- **UX mínima:** retenção e tamanho em *Settings*.
- **Valor:** permite investigar o passado.
- **Dependências:** B-048.
- **Risco de regressão:** alto; não pode atrasar a coleta.
- **Aceite:** reiniciar preserva e não duplica; fonte fora do ar não gera resolução; banco corrompido é recuperável.
- **Testes futuros:** banco vazio, corrompido, antigo, cheio e consulta paginada.
- **Evidência:** `history.py` (`alert_history.sqlite3`), janela *History*, aba *History* e `tests/test_history.py`, `tests/test_history_window.py`. A contagem de ocorrências continua em `alert_occurrences.py`, à parte.
- **Auditoria de cobertura:** inclui a pesquisa no histórico, paginada e com período. Também: o histórico não bloqueia a coleta.
- **Origem:** B20, T20 · Estudo: RM01, RM02, RM04

### B-050 — Revisão de conteúdo do alerta
Fase 5A · P1 · M · IMPLEMENTADO
- **Problema:** mudança de mensagem no mesmo estado passa despercebida.
- **Comportamento esperado:** registrar revisão sem criar ocorrência; notificação opcional.
- **Limites:** mensagem dinâmica não pode gerar tempestade.
- **UX mínima:** marca de "atualizado" e opção de notificação.
- **Valor:** percebe agravamento dentro do mesmo estado.
- **Dependências:** B-048.
- **Risco de regressão:** médio; ruído.
- **Aceite:** mesmo `CRITICAL` com outra mensagem gera revisão e mantém a contagem.
- **Testes futuros:** mensagens com números variáveis e mudança real.
- **Evidência:** `fingerprint()` em `history.py`, marca na tabela e `get_events_to_renew()` em `Generic.py`; testes em `tests/test_history.py`.
- **Origem:** F19 · Estudo: RF12

### B-051 — Timeline do incidente
Fase 5A · P1 · M · IMPLEMENTADO
- **Problema:** a sequência do incidente fica espalhada.
- **Comportamento esperado:** criação, mudanças, ACK, downtime, tratativas, chamados, ações e resolução em ordem.
- **Limites:** mudança não observada é sinalizada, não deduzida.
- **UX mínima:** seção no detalhe do alerta.
- **Valor:** passagem e análise mais rápidas.
- **Dependências:** B-049, B-050.
- **Risco de regressão:** baixo.
- **Aceite:** distingue horário da fonte e da observação; mostra autor e resultado conhecidos.
- **Testes futuros:** eventos fora de ordem e lacunas.
- **Evidência:** seção *Timeline* em `details.py` e `describe()` em `history.py`; tratativas entram pelas ações *Responsible* e *Stage* do histórico. Chamados entram por `ticket_links.py`: vínculo e mudança feita aqui (*Ticket*, com autor) e mudança de estado ou responsável lida do sistema de chamados (*Ticket changed*), que não conta como ação da equipe nos relatórios nem na passagem de turno. Só enquanto o alerta existe; testado sem sistema de chamados real.
- **Origem:** B21 · Estudo: RM04, RM06, RM11

## Fase 5B — Recorrência

### B-055 — Ranking de recorrência
Fase 5B · P1 · S · IMPLEMENTADO
- **Problema:** não se vê o que mais reincide.
- **Comportamento esperado:** ranking por host, serviço e sistema, por período e ambiente.
- **Limites:** conta ocorrências, não coletas nem revisões.
- **UX mínima:** lista com acesso aos eventos.
- **Valor:** direciona correção definitiva.
- **Dependências:** B-049.
- **Risco de regressão:** baixo.
- **Aceite:** total reproduzível a partir dos eventos.
- **Testes futuros:** reaparições, revisões e período parcial.
- **Evidência:** relatório *Recurrence* em `reports.py`, com acesso aos eventos, e `tests/test_reports.py`. "Sistema" e "ambiente" são o monitor, até existir o catálogo (B-091).
- **Origem:** B24 · Estudo: RM04

## Fase 5C — Prioridade, SLA, tempos e relatórios

### B-052 — Prioridade operacional P1–P5
Fase 5C · P1 · M · IMPLEMENTADO
- **Problema:** severidade técnica não expressa impacto no negócio.
- **Comportamento esperado:** prioridade por impacto e urgência, com regra e ajuste manual justificado.
- **Limites:** a severidade original não muda.
- **UX mínima:** coluna opcional.
- **Valor:** atende primeiro o que mais importa.
- **Dependências:** B-048.
- **Risco de regressão:** médio; confusão com severidade.
- **Aceite:** `WARNING` pode superar `CRITICAL` por regra, com motivo visível.
- **Testes futuros:** matriz de regras e ajuste manual.
- **Evidência:** `priority.py`, `alert_ranking.py`, `qui/dialogs/priority.py` e `tests/test_priority_sla.py`. Ajuste manual em `alert_marks.json`, com justificativa, até o alerta acabar.
- **Origem:** B14 · Estudo: RM06

### B-053 — Contagem regressiva de SLA
Fase 5C · P1 · L · IMPLEMENTADO
- **Problema:** prazos são controlados fora da ferramenta.
- **Comportamento esperado:** prazo de reconhecimento e de resolução por prioridade, com calendário, fuso e pausas.
- **Limites:** downtime não exclui tempo sem regra explícita.
- **UX mínima:** coluna e destaque perto do prazo.
- **Valor:** evita violação por esquecimento.
- **Dependências:** B-049, B-052.
- **Risco de regressão:** médio; cálculo errado engana.
- **Aceite:** prazo, pausa e violação corretos; dado incompleto é mostrado.
- **Testes futuros:** feriado, virada de horário e lacuna.
- **Evidência:** `sla.py`, coluna *SLA*, aba *Priority and SLA* e `tests/test_priority_sla.py` (feriado, virada de horário, turno noturno, lacuna e pausa). O fuso é o do computador.
- **Origem:** B15 · Estudo: RM06, RM09

### B-054 — MTTA e MTTR
Fase 5C · P1 · M · IMPLEMENTADO
- **Problema:** não há medida do tempo de resposta.
- **Comportamento esperado:** tempos até o primeiro ACK confirmado e até a recuperação, com fórmula, amostra e cobertura.
- **Limites:** recuperação, resolução e fechamento são medidas distintas.
- **UX mínima:** cartões no dashboard.
- **Valor:** melhoria baseada em dados.
- **Dependências:** B-049, B-051.
- **Risco de regressão:** baixo.
- **Aceite:** casos sem ACK ou abertos não viram zero; média e mediana visíveis.
- **Testes futuros:** ciclos múltiplos, abertos e com lacunas.
- **Evidência:** relatório *Response times* em `reports.py` e `tests/test_reports.py`. Os mesmos números aparecem no dashboard (B-060).
- **Extensão proposta (benchmark):** NV05, pacote 8E: medir o tempo sem responsável e separar detecção, visualização, reconhecimento e início da tratativa. Depende de B-099 e B-145. Aceite: marco ausente aparece como desconhecido, nunca como zero; lacuna de coleta não conta como tempo atendido; os números atuais não mudam.
- **Origem:** B22, B23 · Estudo: RM06

### B-057 — Relatório de turno
Fase 5C · P1 · M · IMPLEMENTADO
- **Problema:** o resumo do turno é montado à mão.
- **Comportamento esperado:** abertos, novos, reconhecidos, resolvidos, mudanças, pendências e automações do intervalo.
- **Limites:** dados sensíveis minimizados.
- **UX mínima:** ação no menu, com prévia.
- **Valor:** menos trabalho na troca de turno.
- **Dependências:** B-049.
- **Risco de regressão:** baixo.
- **Aceite:** totais conferem com filtros e cobertura.
- **Testes futuros:** intervalo com lacuna e sem eventos.
- **Evidência:** *Reports → Shift report*, com prévia, e `tests/test_reports.py` (os totais fecham). Mensagens e comentários não entram.
- **Origem:** B26 · Estudo: RM09, RM11

### B-058 — Exportação CSV, JSON e PDF
Fase 5C · P2 · M · IMPLEMENTADO
- **Problema:** só é possível copiar texto.
- **Comportamento esperado:** exportar os dados permitidos, com filtros, fuso e data de geração.
- **Limites:** sem segredos; PDF só se a dependência for aprovada.
- **UX mínima:** botão nos relatórios.
- **Valor:** compartilhar evidências.
- **Dependências:** B-049.
- **Risco de regressão:** médio; vazamento de dados.
- **Aceite:** CSV protegido contra fórmulas; falha não deixa arquivo incompleto como válido.
- **Testes futuros:** campos hostis fictícios, disco cheio e acentos.
- **Evidência:** `report_files.py` e `to_pdf()` em `qui/dialogs/reports.py`, com o próprio Qt, sem dependência nova.
- **Origem:** B27 · Estudo: RM08, RM19

### B-059 — Disponibilidade por serviço
Fase 5C · P2 · M · IMPLEMENTADO
- **Problema:** não há indicador de disponibilidade.
- **Comportamento esperado:** percentual por período, com fórmula, exclusões, lacunas e fonte.
- **Limites:** não é SLA oficial quando a observação local é incompleta.
- **UX mínima:** coluna em relatório.
- **Valor:** conversa com donos de serviço.
- **Dependências:** B-049.
- **Risco de regressão:** médio; uso indevido do número.
- **Aceite:** cobertura sempre exibida junto do valor.
- **Testes futuros:** manutenção, lacuna e período sem dados.
- **Evidência:** relatório *Availability* em `reports.py` e `tests/test_reports.py` (manutenção, lacuna e UNKNOWN). Só lista quem teve alerta no período.
- **Origem:** B28 · Estudo: RM06, RM08

## Fase 5D — Agregações e dashboard

### B-060 — Dashboard operacional opcional
Fase 5D · P1 · L · IMPLEMENTADO
- **Problema:** indicadores ficariam espalhados.
- **Comportamento esperado:** ativos por severidade, prioridade e fonte, volume, recorrência, tempos e cobertura, com acesso ao detalhe.
- **Limites:** sem gráfico decorativo nem redesenho.
- **UX mínima:** janela separada e opcional.
- **Valor:** visão do turno em uma tela.
- **Dependências:** B-049, B-054, B-055.
- **Risco de regressão:** médio no desempenho.
- **Aceite:** números conferem com fixtures; lacunas explícitas.
- **Testes futuros:** histórico grande e filtros.
- **Evidência:** `dashboard.py`, `qui/dialogs/dashboard.py`, `tests/test_dashboard.py` (números iguais aos dos relatórios) e `tests/test_dashboard_window.py`. Janela separada, aberta pelo menu; fechada, não faz nada.
- **Extensão proposta (benchmark):** NV29, pacote 8E: severidades, incidentes, responsáveis, SLA e cobertura por cliente. Depende de B-151. Aceite: não mapeados aparecem à parte e a soma confere com o total. O isolamento entre clientes é do B-126.
- **Origem:** T21 · Estudo: RM04, RM06, RM19

### B-056 — Heatmap de ocorrências
Fase 5D · P2 · S · IMPLEMENTADO
- **Problema:** padrões por dia e hora não aparecem.
- **Comportamento esperado:** mapa por dia e hora, com fuso e métrica selecionáveis.
- **Limites:** falta de coleta não é zero.
- **UX mínima:** gráfico no dashboard.
- **Valor:** ajuda a dimensionar turnos.
- **Dependências:** B-049.
- **Risco de regressão:** baixo.
- **Aceite:** soma confere com o histórico; lacunas marcadas.
- **Testes futuros:** fuso, virada de horário e lacunas.
- **Evidência:** mapa por dia e hora no dashboard, em hora local ou UTC, para alertas novos ou reconhecimentos; `tests/test_dashboard.py` (soma, fuso, virada de horário e lacunas).
- **Origem:** B25 · Estudo: RM19

## Fase 5E — Sala de controle e demonstração

### B-152 — Visão de sala de controle
Fase 5E · P2 · M · IMPLEMENTADO
- **Problema:** a janela atual é feita para quem opera de perto, não para um monitor de parede.
- **Comportamento esperado:** janela opcional em tela cheia com clientes, incidentes críticos, estado das integrações e horário da última coleta válida; fontes grandes e rotação configurável entre visões.
- **Limites:** só leitura por padrão; feita com o Qt atual, sem página web; não mantém sessão de monitor viva por conta própria.
- **UX mínima:** item de menu que abre a janela no monitor escolhido; Esc sai.
- **Valor:** a sala inteira vê o mesmo quadro.
- **Dependências:** B-024, B-060; B-151 para o recorte por cliente; B-157 para as integrações.
- **Risco de regressão:** baixo; janela separada.
- **Aceite:** nenhuma ação é possível nela; fonte velha ou com erro aparece, nunca como tudo certo; legível sem depender só de cor; a rotação para enquanto houver crítico novo, se configurado.
- **Testes futuros:** janela em temas e tamanhos, fonte parada, rotação e monitor desconectado.
- **Evidência:** `Nagstamon/control_room.py` e `qui/dialogs/control_room.py`: *Control room...* abre em tela cheia, na tela escolhida quando há mais de uma, com resumo, clientes, incidentes críticos, integrações e última coleta válida de cada monitor. Só leitura; Esc fecha. Monitor sem dado atual é sempre dito, e o resumo nunca diz que está tudo bem com dado velho. Estado escrito ao lado da cor, com marca para crítico. Rotação configurável (`control_room_seconds`, 0 para não girar) e parada de 5 minutos na primeira visão com crítico novo (`control_room_pause`). Testes em `tests/test_control_room.py`. **Não executado:** conferência num monitor de parede.
- **Origem:** NV30 · Estudo: RM27

### B-153 — Modo demonstração
Fase 5E · P2 · M · IMPLEMENTADO
- **Problema:** mostrar ou testar o produto exige monitores e dados reais.
- **Comportamento esperado:** perfil descartável com monitores, chamados, incidentes e automações sintéticos, com sinal visível de demonstração.
- **Limites:** não abre conexão com ambiente real, não lê o perfil do usuário e não executa ação, script nem envio.
- **UX mínima:** opção de abertura própria e marca fixa na janela.
- **Valor:** treinamento, capturas e testes manuais sem risco.
- **Dependências:** B-024; B-141 para os chamados simulados.
- **Risco de regressão:** médio; um caminho de ação esquecido agiria de verdade.
- **Aceite:** tentativa de rede externa, script ou escrita falha em teste; nenhum dado real ou nome de cliente nos exemplos; fechar apaga o perfil.
- **Testes futuros:** rede e processos bloqueados durante toda a demonstração; perfil real intacto.
- **Evidência:** `nagstamon_demo.py`, `Nagstamon/demo.py` e `servers/Demo.py`: perfil descartável na pasta temporária, com dois monitores sintéticos (hosts `.example`, alertas que mudam a cada 5 minutos) e incidentes ligados; atualização, API local, Telegram, webhook, entrada de alertas, arquivos e keyring desligados. Durante toda a demonstração, conexão fora de 127.0.0.1, programa, script, arquivo aberto pelo sistema e navegador são recusados, e a recusa só é registrada, sem derrubar a janela. Marca fixa *DEMONSTRATION* na barra do topo. Sair apaga o perfil (só pasta com a marca `NAGSTAMON-DEMO`). O monitor sintético só existe numa demonstração. Testes em `tests/test_demo.py`. **Limites:** sem chamados simulados (o B-141 não existe ainda) e sem automações de exemplo; processo encerrado à força deixa o perfil na pasta temporária; o bloqueio vale para conexões do Python, não para as do próprio Qt, que a demonstração não usa.
- **Origem:** NV32 · Estudo: RM27

## Fase 6A — Conectores principais

### B-012 — Dynatrace: ciclo de vida e ações
Fase 6A · P1 · M · IMPLEMENTADO
- **Problema:** o conector só comenta no problema; o endpoint de fechamento não foi verificado.
- **Comportamento esperado:** se a API oficial permitir, fechar com confirmação; se não, documentar o limite.
- **Limites:** fora do escopo: escrever no Dynatrace sem confirmação.
- **UX mínima:** nenhuma.
- **Valor:** menos troca de ferramenta.
- **Dependências:** B-002, B-023.
- **Risco de regressão:** baixo.
- **Aceite:** endpoint e escopo do token confirmados na documentação oficial.
- **Testes futuros:** respostas simuladas da API.
- **Evidência:** endpoint e escopo conferidos na documentação oficial da Dynatrace em 2026-12-20: `POST /api/v2/problems/{id}/close` com `message` obrigatória e escopo `problems.write`; 204 quer dizer já fechado. `close_problem()` em `servers/Dynatrace.py` e *Close in Dynatrace...* no menu do alerta, só com uma mensagem e depois de uma segunda confirmação; a resposta aparece na barra de estado. Testes em `tests/test_dynatrace.py`. **Não executado:** Dynatrace real.
- **Complemento do catálogo:** escopo ampliado para todo o conector experimental: autenticação e escopos, ciclo de vida, horários, paginação e recheck. Ação indisponível fica explícita no contrato de capacidades. A parte de conformidade é P1; o fechamento continua P3.
- **Origem:** T14 · Estudo: RM21

### B-063 — Token de API do Zabbix
Fase 6A · P1 · M · IMPLEMENTADO
- **Problema:** o token é informado no campo de senha, sem validação clara.
- **Comportamento esperado:** opção explícita de token por perfil, com validação por consulta autorizada.
- **Limites:** não deduzir que é token pelo formato; pode ser antecipado se virar bloqueio.
- **UX mínima:** rótulo e ajuda próprios no diálogo do servidor.
- **Valor:** evita usar a senha pessoal.
- **Dependências:** B-015.
- **Risco de regressão:** médio na autenticação existente.
- **Aceite:** token válido, inválido e sem permissão têm mensagens distintas; token nunca aparece em log.
- **Testes futuros:** respostas simuladas por versão da API.
- **Evidência:** *Authentication: Bearer* mostra o campo *API token* com ajuda; conferência em `zabbix_api.py`, nos dois conectores; `tests/test_zabbix.py` e `tests/test_zabbix_window.py`. Conferido em Zabbix 7.0.32 e 7.4.16 com token válido, inválido, vencido e sem permissão; de 5.4 a 6.4, só respostas simuladas.
- **Auditoria de cobertura:** pode ser antecipado para 2E se o acesso por token estiver bloqueado. Também: cobre versões suportadas, privilégio mínimo e tempo limite.
- **Origem:** F05 · Estudo: RF03, RM20

### B-064 — Semântica do Zabbix: severidade, nomes e IDs
Fase 6A · P1 · M · IMPLEMENTADO
- **Problema:** severidade, separadores de nome e vários problemas na mesma trigger podem ser mal representados.
- **Comportamento esperado:** usar a severidade atual do problema, preservar IDs nativos e tratar nomes de forma previsível.
- **Limites:** não mudar semântica fora do escopo.
- **UX mínima:** nenhuma.
- **Valor:** estado igual ao do Zabbix.
- **Dependências:** B-006.
- **Risco de regressão:** médio; nomes mudam filtros do usuário.
- **Aceite:** severidade alterada aparece sem criar incidente novo.
- **Testes futuros:** fixtures por versão, com " on " e " is " no nome.
- **Evidência:** severidade atual do problema, com o mesmo evento e nome; vários problemas da mesma trigger lidos por `problem.get` (`get_open_problems()` em `servers/Zabbix.py`); `nagiosify_service()`, sem uso, removida. Testes em `tests/test_zabbix.py`; caso reproduzido em laboratório. Pendente: problema "não classificado" continua tratado como OK, à espera de decisão do dono.
- **Auditoria de cobertura:** não confundir vários problemas do mesmo trigger; inclui separadores de nome, ACK e estados, com casos por versão.
- **Origem:** F18, T13 · Estudo: RF18, RF25, RM20

### B-065 — Paginação do Zabbix
Fase 6A · P1 · M · IMPLEMENTADO
- **Problema:** a lista inicial de IDs não tem limite, e o ProblemBased consulta trigger por trigger.
- **Comportamento esperado:** lotes configuráveis por endpoint, menos consultas redundantes e página incompleta tratada.
- **Limites:** 200 é referência, não obrigação.
- **UX mínima:** nenhuma.
- **Valor:** menos carga em ambientes grandes.
- **Dependências:** B-023.
- **Risco de regressão:** médio.
- **Aceite:** nenhuma perda ou duplicata; falha parcial não gera resolução.
- **Testes futuros:** milhares de triggers simuladas, com falha no meio.
- **Evidência:** tamanho por endpoint em `CHUNKS` (`zabbix_api.py`), definido no código e sem opção na tela; `problem.get` em páginas pelo número do evento; o problem based deixa de consultar trigger por trigger. 2500 problemas simulados em menos de 45 consultas e falha no meio, em `tests/test_zabbix.py`. A lista inicial de IDs do conector Zabbix continua numa consulta só, porque `trigger.get` não tem cursor.
- **Origem:** F24 · Estudo: RF17, RM20

## Fase 6B — Eventos, webhooks e entregas

### B-009 — Arquivos `status.json` e `events.jsonl`
Fase 6B · P1 · M · IMPLEMENTADO
- **Problema:** ferramentas externas só consultam os alertas pela API ou pelo MCP.
- **Comportamento esperado:** estado atualizado a cada coleta e uma linha por transição, com falha de coleta explícita.
- **Limites:** fora do escopo: substituir a API; expor credenciais.
- **UX mínima:** opção em *Integrations*, desligada por padrão.
- **Valor:** integração simples, sem rede.
- **Dependências:** B-001, B-048.
- **Risco de regressão:** baixo.
- **Aceite:** escrita atômica, limite de tamanho e retenção; coleta que falhou não aparece como OK.
- **Testes futuros:** transições, falha de coleta, rotação e disco cheio simulados.
- **Evidência:** `Nagstamon/status_files.py`, opção em *Integrations*; formato no [guia](../fork-user-guide.md#read-the-state-from-files); `tests/test_status_files.py` (transições, falha, reinício, rodízio, disco cheio e arquivo em uso).
- **Complemento do catálogo:** inclui cursor, IDs e versão do esquema. Consumidores toleram reinício e replay, e falha de escrita não interrompe a coleta.
- **Origem:** T22

### B-010 — Webhook de transições
Fase 6B · P1 · M · IMPLEMENTADO
- **Problema:** não há aviso ativo para sistemas externos a cada alerta.
- **Comportamento esperado:** POST JSON em cada transição, com assinatura HMAC opcional.
- **Limites:** fora do escopo: exigir plataforma externa; receber webhooks.
- **UX mínima:** destino, filtros e teste em *Integrations*, desligado por padrão.
- **Valor:** base para ITSM e automação externos.
- **Dependências:** B-001, B-009, B-066, B-016.
- **Risco de regressão:** médio; falha externa não pode atrasar a coleta.
- **Aceite:** TLS validado, tempo máximo, novas tentativas limitadas, segredo no keyring e ID de evento para deduplicação.
- **Testes futuros:** servidor local simulado com sucesso, lentidão, erro e repetição.
- **Evidência:** `webhook.py` e `notifier.py`; `tests/test_deliveries.py`, com servidor local simulado. Um destino por perfil; endereço e segredo no keyring.
- **Complemento do catálogo:** inclui horário e ID contra replay, lista de destinos permitidos e envio pela fila B-066. n8n e Power Automate são consumidores opcionais. Emissão de evento não aceita comando.
- **Origem:** T23 · Estudo: RM16, RM25

### B-066 — Fila persistente de notificações
Fase 6B · P1 · L · IMPLEMENTADO
- **Problema:** notificação externa se perde se o destino ou o aplicativo cair.
- **Comportamento esperado:** fila local com backoff, idempotência, validade, limite e inspeção de falhas.
- **Limites:** só notificações; nunca repetir escrita no monitor.
- **UX mínima:** lista de entregas com falha.
- **Valor:** aviso chega mesmo após queda.
- **Dependências:** B-048.
- **Risco de regressão:** médio; entrega atrasada pode confundir.
- **Aceite:** reinício preserva pendências; vencidas não são enviadas.
- **Testes futuros:** destino fora, lento e repetido.
- **Evidência:** `deliveries.py` e `deliveries.sqlite3`; janela *Sent notifications*; `tests/test_deliveries.py` e `tests/test_deliveries_window.py`. Até 8 tentativas, validade de 60 minutos configurável e mil pendências por destino. Destino que recebe e não confirma pode receber de novo, com o mesmo ID.
- **Origem:** B66 · Estudo: RM03, RM09

### B-067 — Renotificação de não atendidos
Fase 6B · P1 · M · IMPLEMENTADO
- **Problema:** um alerta ignorado é avisado uma vez só.
- **Comportamento esperado:** repetir por prioridade e estado, com intervalo e teto, até ACK ou resolução.
- **Limites:** não reabre incidente resolvido.
- **UX mínima:** regras em *Notifications*.
- **Valor:** menos alerta esquecido.
- **Dependências:** B-052, B-066.
- **Risco de regressão:** médio; ruído.
- **Aceite:** para após ACK; respeita o teto.
- **Testes futuros:** relógio simulado.
- **Evidência:** `notifier.py`; intervalo e teto por prioridade em *Settings > Notifications*, desligados. Vale para Telegram e webhook; a notificação da área de trabalho não mudou.
- **Auditoria de cobertura:** integra com escalonamento (B-100) quando existir, sem depender dele.
- **Origem:** B64 · Estudo: RM03, RM18

### B-068 — Agrupamento de notificações
Fase 6B · P1 · M · IMPLEMENTADO
- **Problema:** uma rajada gera dezenas de avisos.
- **Comportamento esperado:** agrupar por incidente, janela e destino, atualizando a mensagem onde o canal permitir.
- **Limites:** originais e críticos continuam acessíveis.
- **UX mínima:** janela de agrupamento em *Notifications*.
- **Valor:** aviso legível.
- **Dependências:** B-066.
- **Risco de regressão:** médio; atraso do primeiro aviso.
- **Aceite:** rajada vira um grupo, e nenhum crítico some.
- **Testes futuros:** rajada mista e canal sem edição.
- **Evidência:** `deliveries.py`; janela em *Settings > Notifications*, desligada. O Telegram edita a mensagem; o webhook envia o grupo no fim da janela; estado crítico ou pior sai na hora.
- **Origem:** B65 · Estudo: RM03, RM04

### B-069 — Atualização orientada a evento
Fase 6B · P2 · L · IMPLEMENTADO
- **Problema:** a mudança só aparece na próxima coleta.
- **Comportamento esperado:** gatilho por evento onde houver endpoint autorizado, com polling de reserva.
- **Limites:** não presumir WebSocket nos monitores.
- **UX mínima:** indicador de conexão ao vivo.
- **Valor:** alerta mais cedo.
- **Dependências:** B-023.
- **Risco de regressão:** médio.
- **Aceite:** evento repetido não multiplica consultas; queda da conexão não esconde problemas.
- **Testes futuros:** reconexão, rajada e perda de heartbeat.
- **Evidência:** `Refresher` em `inbound.py`: evento assinado antecipa a coleta, uma a cada 15 segundos no máximo, e a coleta periódica continua. O cabeçalho do monitor mostra *live*. Sem conexão permanente (WebSocket): nenhuma fonte atual oferece.
- **Auditoria de cobertura:** conexão cifrada (wss) e atualização manual sempre disponível.
- **Origem:** F17 · Estudo: RF11

### B-070 — Webhook de entrada
Fase 6B · P2 · L · IMPLEMENTADO
- **Problema:** sistemas externos não conseguem avisar o aplicativo.
- **Comportamento esperado:** entrada assinada, com esquema, horário, proteção contra replay, limite e fila.
- **Limites:** loopback por padrão; nenhuma porta externa é aberta sozinha.
- **UX mínima:** ativação em *Integrations*.
- **Valor:** integra fontes sem polling.
- **Dependências:** B-018, B-071.
- **Risco de regressão:** alto; nova superfície de entrada.
- **Aceite:** assinatura inválida, repetição e evento fora de ordem tratados.
- **Testes futuros:** emissor local simulado.
- **Evidência:** `inbound.py`: HMAC com horário, ID único, limite por minuto e de tamanho. Mensagem atrasada não muda o estado mais novo, e tudo é gravado antes da resposta. Testado com emissor local.
- **Auditoria de cobertura:** fora de ordem não altera o estado mais recente.
- **Origem:** B69 · Estudo: RM02, RM14

### B-071 — API genérica de alertas
Fase 6B · P2 · L · IMPLEMENTADO
- **Problema:** fonte sem conector dedicado fica de fora.
- **Comportamento esperado:** contrato versionado com ID nativo, validação e isolamento por origem.
- **Limites:** ACK e resolução só quando a fonte suportar.
- **UX mínima:** nenhuma.
- **Valor:** amplia fontes sem novo conector.
- **Dependências:** B-018, B-048.
- **Risco de regressão:** médio.
- **Aceite:** fixture externa é ingerida e consultada; erro de esquema é claro.
- **Testes futuros:** versões do contrato e origens em conflito.
- **Evidência:** `inbound.py` e conector `External`; `tests/test_inbound.py`. Contrato versão 1, só em 127.0.0.1 e desligado por padrão. Cada origem é um monitor com segredo próprio. Reconhecer e fechar ficam com a origem.
- **Origem:** B70 · Estudo: RM02, RM04

## Fase 6C — ITSM e canais

### B-072 — Jira
Fase 6C · P1 · L · IMPLEMENTADO
- **Problema:** abrir chamado exige copiar dados.
- **Comportamento esperado:** vincular ou criar manualmente, com campos mapeados, prévia e autorização.
- **Limites:** Cloud primeiro; Data Center só como contrato; payload mínimo.
- **UX mínima:** ação no menu e link no detalhe.
- **Valor:** menos digitação e vínculo preservado.
- **Dependências:** B-016, B-017, B-022.
- **Risco de regressão:** médio; chamado duplicado.
- **Aceite:** nada é criado sem confirmação; ID e link persistem; duplicata é detectada.
- **Testes futuros:** API simulada com sucesso, permissão negada e resposta perdida.
- **Evidência:** decisão do dono: Jira Cloud com token de API. `Nagstamon/itsm_jira.py` é o primeiro adaptador real do contrato do B-140: lê, procura, cria e comenta pela REST v3, com e-mail e token no keyring. Não faz transições, porque os workflows mudam em cada projeto. Toda escrita passa pelo B-142: a marca vai como *label*, então uma resposta perdida é achada por JQL e nunca vira uma segunda issue. *Jira...* no menu do alerta (`qui/dialogs/jira_ticket.py`) traz título e texto prontos e sem segredos, para editar. **Create issue...** pede confirmação e avisa se o alerta já tem chamado. **Link** vincula uma issue existente depois de lê-la, e **Add comment...** comenta, também confirmado. Os vínculos ficam em `ticket_links.json`, sobrevivem ao fim do alerta e aparecem na linha *Tickets* do painel de detalhes. Passa na suíte de contrato. Testes em `tests/test_jira.py`. Conferidos na documentação oficial: login com e-mail e token, 429 com `Retry-After`, leitura, comentário e busca por `/search/jql`. **Não confirmados:** o corpo exato da criação e as chaves das categorias de estado (`new`, `indeterminate` e `done`); uma categoria desconhecida fica *unknown*. **Não executado:** Jira real.
- **Auditoria de cobertura:** permissão por projeto; comentários e anexos fora da primeira entrega.
- **Extensão proposta (benchmark):** NV08 e NV10: segue o contrato do B-140 e a escrita do B-142.
- **Extensão proposta (catálogo de chamados):** CT06: o alvo é o Jira Service Management, pela REST v3 e pela Service Desk API; transições pelo *workflow*, marca em propriedade da *issue*, nota com `public: false` ([catálogo](ITSM-CATALOGO.md#jira-service-management-b-072)).
- **Origem:** B30 · Estudo: RM14

### B-075 — Microsoft Teams
Fase 6C · P1 · M · IMPLEMENTADO
- **Problema:** equipes que usam Teams não recebem alertas.
- **Comportamento esperado:** cartões com estado e link por mecanismo suportado pelo tenant.
- **Limites:** não usar conector descontinuado; licença e dono do fluxo A VERIFICAR.
- **UX mínima:** destino e teste em *Integrations*.
- **Valor:** alerta no canal da equipe.
- **Dependências:** B-066, B-016.
- **Risco de regressão:** baixo.
- **Aceite:** 429 e falha tratados; mensagem sanitizada.
- **Testes futuros:** receptor local simulado.
- **Evidência:** decisão do dono: fluxo do Workflows. `Nagstamon/teams.py` envia as mesmas mudanças do webhook, sem reconhecimentos e downtimes, como um cartão adaptável 1.2 com estado, prioridade, monitor e botão para abrir o monitor. Usa a fila de entregas, com repetição, agrupamento e limite de validade. Throttling é tratado também quando vem só no texto da resposta, como a Microsoft documenta. Cada mensagem fica abaixo de 28 KB, e o texto do alerta passa pelo mascaramento de segredos. O endereço do fluxo contém a chave: fica no keyring e nunca aparece. Endereços do conector Office 365 aposentado são recusados com explicação. Ligação, endereço e *Send test card* ficam em *Integrations*, e o estado aparece na saúde das integrações. Testes em `tests/test_teams.py`. **Não executado:** canal real do Teams.
- **Origem:** B61 · Estudo: RM16

### B-073 — ServiceNow
Fase 6C · P2 · L · IMPLEMENTADO
- **Problema:** incidentes corporativos ficam sem vínculo com o alerta.
- **Comportamento esperado:** abrir ou vincular, ler andamento e comentários autorizados.
- **Limites:** API, licença e campos dependem da instância; A VERIFICAR.
- **UX mínima:** mesmo fluxo do Jira.
- **Valor:** atende outro ITSM comum.
- **Dependências:** B-016, B-017, B-022.
- **Risco de regressão:** médio.
- **Aceite:** permissão mínima; erro não cria duplicata.
- **Testes futuros:** API simulada.
- **Evidência:** `Nagstamon/itsm_servicenow.py` cria, comenta, procura e lê incidentes pela Table API, com usuário de integração e senha no keyring. A marca vai em `correlation_id`; comentário é sempre `work_notes`, interno. Estados 1, 2, 3, 6, 7 e 8 mapeados; os próprios da instância ficam *unknown*. Não resolve: a instância costuma exigir código e nota de fechamento. Na janela *Tickets...*. Passa na suíte de contrato. Testes em `tests/test_servicenow.py`. **Não confirmado:** a Table API não pôde ser lida na documentação oficial; campos usuais da tabela de incidentes. **Não executado:** ServiceNow real.
- **Extensão proposta (benchmark):** NV08 e NV10: segue o contrato do B-140 e a escrita do B-142.
- **Extensão proposta (catálogo de chamados):** CT07: Table API com marca em `correlation_id`, `work_notes` para nota interna e código de resolução ([catálogo](ITSM-CATALOGO.md#servicenow-b-073)).
- **Origem:** B31 · Estudo: RM15

### B-074 — Sincronização com ITSM
Fase 6C · P2 · L · IMPLEMENTADO
- **Problema:** chamado e alerta divergem com o tempo.
- **Comportamento esperado:** sincronizar vínculo, estado e comentários permitidos, com autoridade por campo.
- **Limites:** ticket fechado não fecha alerta no monitor sem política.
- **UX mínima:** estado do chamado no detalhe.
- **Valor:** informação única.
- **Dependências:** B-072, B-070.
- **Risco de regressão:** alto; laço de atualização.
- **Aceite:** conflito e laço tratados; comentário interno não vira público.
- **Testes futuros:** alterações simultâneas e eventos repetidos. ServiceNow entra quando B-073 existir.
- **Evidência:** `Nagstamon/ticket_sync.py` relê os chamados vinculados a cada 5 minutos, numa thread própria depois da coleta: estado, estado nativo, responsável e mudanças, guardados em `ticket_links.json` e mostrados na linha *Tickets* do painel e na janela *Tickets...*. Falha guarda o último estado e diz o tipo (login, rede, permissão, inexistente). Só recusas do próprio chamado durante 24 h o marcam como inacessível; o vínculo fica e volta a ser lido. Fechados são lidos por mais um dia. Nunca fecha nem muda alerta. Testes em `tests/test_ticket_sync.py`. comentários não são copiados de propósito, para nota interna nunca virar pública. Autoridade por campo: o sistema de chamados manda no estado, no responsável e no título; o Nagstamon manda no vínculo e nos fatos do alerta. Nada volta escrito ao chamado pela sincronização, então não há laço. Divergência: chamado resolvido ou fechado com o alerta ainda em problema vira proposta de reabrir ou de abrir chamado novo (B-144) e devolve o alerta à fila (B-145).
- **Extensão proposta (benchmark):** NV18 e NV19: detectar chamado resolvido, encerrado, reatribuído ou alterado por outra equipe, sem laço de reabertura. Distinguir falha de autenticação, rede, permissão, indisponibilidade e ausência definitiva; só recusas repetidas e específicas do chamado, por um prazo mínimo, o marcam como inacessível, e o vínculo histórico é mantido. Chamado encerrado não encerra alerta. A parte do GLPI depende de B-141 e B-142, não do B-072, e é pré-requisito do 6G.
- **Origem:** B32 · Estudo: RM04, RM14, RM15

### B-076 — Slack
Fase 6C · P2 · M · IMPLEMENTADO
- **Problema:** equipes que usam Slack não recebem alertas.
- **Comportamento esperado:** envio a canais permitidos, com atualização da mensagem.
- **Limites:** sem payload bruto.
- **UX mínima:** destino e teste em *Integrations*.
- **Valor:** alerta no canal da equipe.
- **Dependências:** B-066, B-016.
- **Risco de regressão:** baixo.
- **Aceite:** entrega idempotente; falha visível.
- **Testes futuros:** API simulada.
- **Evidência:** `Nagstamon/slack.py`: app com token de bot (escopo `chat:write`) no keyring e lista de canais permitidos por id. Pela fila de entregas: um grupo de mudanças vira uma mensagem, estendida com `chat.update` enquanto o grupo dura; mensagem apagada vira nova. 429 ou `ratelimited` esperam o `Retry-After`; outras recusas não são repetidas e dizem o que fazer. Textos mascarados. Botão de teste. Testes em `tests/test_slack_email.py`. **Não confirmado:** `chat.update` na documentação oficial. **Não executado:** Slack real.
- **Origem:** B62 · Estudo: RM17

### B-077 — E-mail
Fase 6C · P2 · M · IMPLEMENTADO
- **Problema:** não há aviso por e-mail.
- **Comportamento esperado:** SMTP com TLS ou serviço autorizado, modelos e destinatários permitidos.
- **Limites:** conteúdo mínimo.
- **UX mínima:** servidor, destinatários e teste em *Integrations*.
- **Valor:** alcance fora do chat.
- **Dependências:** B-066, B-016.
- **Risco de regressão:** baixo.
- **Aceite:** credencial protegida; falha temporária não duplica.
- **Testes futuros:** SMTP local simulado.
- **Evidência:** `Nagstamon/mail.py`, escolha do usuário: SMTP com STARTTLS ou TLS direto (nunca texto aberto), usuário e senha no keyring; ou Microsoft Graph `sendMail` com app do Entra ID (permissão de aplicação Mail.Send), segredo no keyring e token reaproveitado até vencer. Só destinatários permitidos; um e-mail por grupo, pela fila de entregas, sem duplicar em falha temporária. Login recusado não é repetido e nunca mostra a senha. Botão de teste. Testes com SMTP e Graph simulados em `tests/test_slack_email.py`. **Não executado:** servidor real.
- **Origem:** B63 · Estudo: RM03, RM09

### B-156 — Microsoft Graph
Fase 6C · P3 · M · IMPLEMENTADO
- **Problema:** e-mail corporativo sem SMTP e nomes de operadores dependem de serviços da Microsoft.
- **Comportamento esperado:** envio de e-mail e leitura do nome do operador pelo Graph, com consentimento da organização.
- **Limites:** opcional; SMTP e outros provedores continuam possíveis. Uma permissão por função, negadas em separado. Cache só do nome, com prazo.
- **UX mínima:** conta, teste e permissões usadas em *Integrations*.
- **Valor:** atende locatários que bloqueiam SMTP.
- **Dependências:** B-017, B-066, B-077, B-078.
- **Risco de regressão:** baixo; desligado por padrão.
- **Aceite:** envio restrito à caixa autorizada; sem permissão de nomes, o resto funciona; token fora de logs; revogação tratada.
- **Testes futuros:** Graph simulado, consentimento negado, token revogado, 429 e cache vencido.
- **Evidência:** Envio de e-mail pelo Graph no B-077. Nome do operador: `Nagstamon/graph_names.py`, desligado por padrão, usa o mesmo app (que então precisa da permissão de aplicação User.Read.All) e pergunta `login@domínio` só pelo `displayName`. Guarda só o nome, por um dia, em `graph_names.json`; recusa fica guardada por uma hora. A pergunta roda em segundo plano, e quem precisa do nome recebe o guardado ou o login. Usado como autor na janela *Tickets...*. Testes em `tests/test_graph_names.py`. **Não executado:** Graph real.
- **Relação:** complementa B-075, B-077 e B-078, sem substituí-los.
- **Origem:** NV35 · Estudo: RM16, RM27

## Fase 6D — Autenticação corporativa

### B-078 — SSO, OIDC e auxiliar de autenticação
Fase 6D · P2 · L · PARCIAL
- **Problema:** ambientes com provedor de identidade dependem do login web embutido.
- **Comportamento esperado:** contrato de autenticação por conector, com PKCE, renovação, expiração e redirecionamento seguro.
- **Limites:** auxiliar sem shell e separado da interface; conector sem suporte é informado.
- **UX mínima:** método no diálogo do servidor.
- **Valor:** uso em ambiente corporativo.
- **Dependências:** B-016, B-017, B-020.
- **Risco de regressão:** alto.
- **Aceite:** login, renovação, cancelamento e falha tratados; página de login nunca é lida como resposta do monitor.
- **Testes futuros:** provedor de identidade simulado.
- **Evidência:** já existem `basic`, `digest`, `bearer`, `kerberos`, `ecp` e `web` em `servers/Generic.py`. Em 2026-12-20 o dono adiou o OIDC: não há provedor de identidade nem monitor por trás dele para testar.
- **Auditoria de cobertura:** avaliar OAuth2, OIDC e Entra, com escopo de sessão.
- **Extensão proposta (benchmark):** NV33: este item autentica o aplicativo nos monitores. A entrada do usuário na plataforma é o B-155.
- **Origem:** F10, T25 · Estudo: RF04, RF32

### B-079 — Certificado de cliente (mTLS)
Fase 6D · P2 · M · IMPLEMENTADO
- **Problema:** monitores que exigem certificado de cliente não são atendidos.
- **Comportamento esperado:** certificado e CA por conector, com validade e rotação.
- **Limites:** formatos e biblioteca definidos após auditoria.
- **UX mínima:** campos no diálogo do servidor.
- **Valor:** atende redes restritas.
- **Dependências:** B-016, B-017.
- **Risco de regressão:** médio.
- **Aceite:** válido, inválido, expirado e ausente têm mensagens próprias; chave nunca exposta.
- **Testes futuros:** servidor TLS local.
- **Evidência:** Decisão do dono: PEM, chave sem senha. Campos *Client certificate* e *Client key* no diálogo do servidor; `Nagstamon/client_cert.py` confere antes de usar: arquivo ausente, sem certificado ou chave PEM, chave com senha ou certificado vencido não são enviados, e o diálogo avisa; vencimento em menos de 30 dias é aviso. A sessão do conector recebe o par em `cert`. Testes em `tests/test_client_cert.py`, com handshake TLS real em 127.0.0.1 recusado sem o certificado e aceito com ele, e o diálogo em `tests/test_tls.py`. **Limites:** sem PFX/P12 e sem chave com senha, para não trazer dependência nova; a rotação é trocar os arquivos.
- **Auditoria de cobertura:** avaliar PFX, P12 e PEM; senha do certificado em armazenamento seguro.
- **Origem:** F14, T25 · Estudo: RF05

## Fase 6E — Conectores experimentais

### B-080 — Viabilidade: SolarWinds Orion
Fase 6E · P3 · M · A VERIFICAR
- **Problema:** há interesse histórico, sem prova de viabilidade atual.
- **Comportamento esperado:** estudo de API, versão, licença e permissões, com contrato de capacidades.
- **Limites:** leitura primeiro; sem aproveitar código antigo por presunção.
- **UX mínima:** nenhuma.
- **Valor:** decisão informada.
- **Dependências:** B-132.
- **Risco de regressão:** nenhum no estudo.
- **Aceite:** parecer de adotar, adiar ou descartar, com evidência.
- **Testes futuros:** fixture pública ou fornecida pelo dono.
- **Evidência:** o PR oficial #796 foi fechado sem merge.
- **Origem:** F27 · Estudo: RF21

### B-081 — Viabilidade: MikroTik The Dude
Fase 6E · P3 · S · A VERIFICAR
- **Problema:** o conector antigo lê arquivos legados.
- **Comportamento esperado:** confirmar se existe interface suportada.
- **Limites:** sem scraping nem execução privilegiada.
- **UX mínima:** nenhuma.
- **Valor:** evita investir em base insegura.
- **Dependências:** B-132.
- **Risco de regressão:** nenhum no estudo.
- **Aceite:** sem API segura, marcar BLOQUEADO ou DESCARTADO com justificativa.
- **Testes futuros:** fixture, se houver interface.
- **Evidência:** o fork de referência não recebe alterações desde 2014.
- **Origem:** F28 · Estudo: RF22

### B-082 — Viabilidade: outros conectores
Fase 6E · P3 · L · A VERIFICAR
- **Problema:** conectores removidos ou de outros forks podem voltar a ser pedidos.
- **Comportamento esperado:** avaliar IcingaDBWeb, Alertmanager, Checkmk, Monitos e outros por demanda.
- **Limites:** não reintroduzir legado automaticamente; recusar patch que reduza segurança.
- **UX mínima:** nenhuma.
- **Valor:** escopo controlado.
- **Dependências:** B-132.
- **Risco de regressão:** nenhum no estudo.
- **Aceite:** parecer por conector, com demanda, licença, API e custo.
- **Testes futuros:** fixtures por conector aprovado.
- **Evidência:** tipos removidos listados em `REMOVED_SERVER_TYPES`, em `servers/__init__.py`.
- **Auditoria de cobertura:** prioridade de origem P2/P3; sobe para P2 só com demanda confirmada.
- **Origem:** T24 · Estudo: RF28, RF29, RF30, RF31, RF32

## Fase 6F — Contrato ITSM e GLPI

### B-140 — Contrato genérico de ITSM
Fase 6F · P1 · L · IMPLEMENTADO
- **Problema:** cada plataforma de chamados tem estados, campos e permissões próprios; sem contrato, Jira, ServiceNow e GLPI virariam três soluções.
- **Comportamento esperado:** contrato único com capacidades declaradas (ler, vincular, criar, comentar, resolver, fechar, reabrir, relacionar), identidade do chamado por plataforma, instância e ID, estado normalizado ao lado do estado nativo, e autorização por operação.
- **Limites:** só o comum; o que a plataforma não oferece é declarado como não suportado. Estado nativo desconhecido continua visível e nunca é lido como resolvido. Não escreve em monitor.
- **UX mínima:** nenhuma própria; textos e campos usados pelos adaptadores.
- **Valor:** B-072, B-073 e B-141 seguem as mesmas regras de segurança.
- **Dependências:** B-016, B-017, B-022, B-132.
- **Risco de regressão:** baixo; módulo novo, desligado sem adaptador.
- **Aceite:** um adaptador de teste com suporte parcial passa pela mesma suíte de contrato que os reais; estado técnico, atendimento e estado do chamado são campos independentes; nenhuma credencial em log, exportação ou mensagem.
- **Testes futuros:** suíte de contrato reutilizável, adaptador parcial, estado nativo novo e permissão negada.
- **Evidência:** `Nagstamon/itsm.py` (capacidades, identidade, estados, erros e política sem permissão por padrão); adaptador simulado e suíte de contrato reutilizável em `tests/itsm_fake.py`. Ainda não há adaptador real.
- **Origem:** NV08 · Estudo: RM14, RM15, RM27, RM28

### B-142 — Escrita confirmada e idempotente em ITSM
Fase 6F · P1 · L · IMPLEMENTADO
- **Problema:** um HTTP de sucesso não prova o estado final, e uma resposta perdida pode duplicar chamado, comentário ou transição.
- **Comportamento esperado:** cada escrita tem identidade própria, gravada antes do envio; o resultado é confirmado por releitura; um resultado desconhecido é reconciliado pela marca de correlação antes de qualquer nova tentativa.
- **Limites:** **gate:** nenhuma automação de escrita em ITSM é habilitada sem este item. Se a plataforma não permitir procurar a marca, o resultado fica desconhecido e pede decisão humana.
- **UX mínima:** estado da operação no detalhe: confirmada, falhou ou desconhecida.
- **Valor:** sem chamados duplicados nem sucesso falso.
- **Dependências:** B-022, B-066, B-140.
- **Risco de regressão:** médio; reaproveita a fila de entregas sem mudar o que ela já envia.
- **Aceite:** timeout depois de criar, reinício no meio, duas tentativas ao mesmo tempo e resposta perdida geram no máximo um chamado, um comentário e uma transição; aceite sem mudança de estado não conta como sucesso; rejeição definitiva não é repetida.
- **Testes futuros:** servidor simulado que grava e não responde, que aceita e não aplica, 429, 401, 5xx e queda do processo em cada etapa.
- **Evidência:** `Nagstamon/itsm_writes.py`: registro em `itsm_writes.sqlite3` gravado antes do envio, marca de correlação, releitura, reconciliação, trava por chave e cancelamento manual. Testes com sistema simulado em `tests/test_itsm.py`: resposta perdida, aceite sem mudança, 429, 401, 403, 5xx, reinício no meio e oito tentativas simultâneas. Nenhuma automação de escrita está ligada; o gate vale para B-141, B-143 e B-144. Em 2027-01-01: pedir de novo depois de uma recusa usa outra chave, e o texto de um chamado sem resposta pode mudar se ele certamente não foi criado.
- **Achado do benchmark:** a referência relê o chamado depois de resolver, fechar e reabrir, o que vale adotar. A criação não grava uma marca de correlação, então uma resposta perdida pode duplicar; aqui a marca é obrigatória.
- **Arquitetura futura:** no modo central (B-126), avaliar restrição única, *transactional outbox* e coordenação de workers. Um só processo escreve até haver essa garantia.
- **Origem:** NV20, NV21 · Estudo: RM27

### B-141 — GLPI
Fase 6F · P1 · L · IMPLEMENTADO
- **Problema:** abrir e acompanhar chamado no GLPI exige copiar dados entre telas.
- **Comportamento esperado:** primeiro ler e vincular chamados existentes; depois criar manualmente, com prévia, validação de campos e autorização. Entidade, categoria, grupo, responsável e prioridade mapeados por cliente. Mostra ID, link, estado, responsável, grupo, última sincronização e divergência.
- **Limites:** só as versões do GLPI verificadas; criação manual apenas depois do B-142. Sem abertura, resolução nem fechamento automáticos (B-143, B-144). Conta de menor privilégio.
- **UX mínima:** ação no menu do alerta, prévia antes de criar e linha do chamado no painel de detalhes.
- **Valor:** alerta e chamado ligados sem digitação.
- **Dependências:** B-016, B-017, B-140, B-142; B-151 para entidade por cliente.
- **Risco de regressão:** baixo; desligado por padrão.
- **Aceite:** nada é criado sem confirmação; texto do alerta é escapado; conta sem permissão gera mensagem clara; sessão expirada não é tratada como chamado inexistente; vínculo sobrevive ao reinício.
- **Testes futuros:** GLPI simulado por versão, sessão expirada, entidade negada, campo ignorado pelo servidor e texto hostil.
- **Evidência:** `Nagstamon/itsm_glpi.py` cria, comenta, procura, lê e resolve chamados pela API REST do GLPI, com *App-Token* e *user token* no keyring. Cada operação abre e fecha a própria sessão; sessão vencida é erro de login, nunca *chamado inexistente*. A marca vai no conteúdo e é achada pela busca, então uma resposta perdida nunca vira um segundo chamado. Acompanhamentos são privados. Entidade, categoria e grupo são opcionais. A janela *Jira...* virou *Tickets...* (`qui/dialogs/ticket_window.py`, lógica em `Nagstamon/tickets.py`), com a escolha do sistema entre os configurados. Passa na suíte de contrato. Testes em `tests/test_glpi_tickets.py`. **Não confirmados na documentação oficial:** nomes dos campos do chamado, números de estado, opção de busca 21 e o POST de acompanhamento. **Não executado:** GLPI real.
- **APIs:** a antiga (`apirest.php`) usa token de usuário, token de aplicação e sessão. A v2 (`api.php`) usa OAuth2 e versão na URL. A documentação consultada não diz desde qual versão a v2 existe nem se está completa: escolha A VERIFICAR com a versão em uso.
- **Atenção:** a documentação lista também o estado *Approval*; o adaptador precisa aceitar estados além dos que conhece.
- **Extensão proposta (catálogo de chamados):** CT08: mesmo contrato dos demais sistemas do catálogo ([catálogo](ITSM-CATALOGO.md#glpi-b-141)).
- **Origem:** NV09, NV10, NV12 · Estudo: RM27, RM28

### B-157 — Saúde das integrações
Fase 6F · P1 · M · IMPLEMENTADO
- **Problema:** o heartbeat cobre os monitores, mas uma falha de chamados, mensagens ou armazenamento pode passar despercebida.
- **Comportamento esperado:** para cada monitor, ITSM, canal, armazenamento e serviço interno: última tentativa, último sucesso, latência, atualidade e diagnóstico sanitizado, com verificação sob demanda limitada por intervalo.
- **Limites:** não mistura processo vivo com integração saudável. O endpoint externo só entra com B-125 ou B-126; até lá, vale a API local.
- **UX mínima:** lista em *Settings* e resumo no dashboard.
- **Valor:** descobrir a falha antes do incidente.
- **Dependências:** B-024, B-027, B-028, B-066, B-123.
- **Risco de regressão:** baixo; amplia `health.py` sem mudar os campos atuais.
- **Aceite:** cada falha simulada aparece só na integração afetada; integração desligada não conta como falha; nenhum segredo, endereço com credencial ou nome de cliente no diagnóstico.
- **Testes futuros:** credencial vencida, destino lento, banco só leitura, verificação repetida e contrato da API.
- **Evidência:** `Nagstamon/integration_health.py`, chamado pela fila de entregas e pelas escritas em ITSM; `integrations` em `GET /v1/health` (API 1.2) e no `heartbeat.json`, sem mudar `status`; lista em *Settings → Integrations → Health* e aviso no dashboard. Testes em `tests/test_itsm.py`. Verificação sob demanda existe no código, mas ainda nenhum verificador está ligado; os monitores continuam no `health.py`.
- **Origem:** NV36 · Estudo: RM02, RM27

## Fase 6G — Ciclo automático do chamado


### B-158 — Zendesk
Fase 6I · P2 · M · IMPLEMENTADO
- **Problema:** quem usa Zendesk abre e acompanha chamados copiando dados do alerta.
- **Comportamento esperado:** adaptador do contrato B-140: ler e vincular primeiro; depois criar e comentar manualmente, com prévia e confirmação, pela escrita do B-142. Mapeamento de estados por instância, com o estado nativo sempre visível.
- **Limites:** desligado por padrão; nada permitido até a política liberar. Conta dedicada de menor privilégio (token de API ou OAuth). Marca de correlação: `external_id` filtrado diretamente. `closed` é definitivo e não reabre; reabrir só até `solved`. Sem abertura automática (6G) nem anexos.
- **UX mínima:** instância e teste em *Integrations*; ação no menu do alerta e linha do chamado no detalhe.
- **Valor:** amplia o catálogo de chamados sem nova regra de segurança.
- **Dependências:** B-140, B-142, B-157; conta e instância de teste autorizadas.
- **Risco de regressão:** baixo; módulo novo e desligado.
- **Aceite:** passa a suíte de contrato de `tests/itsm_fake.py`; resposta perdida não duplica; 401, 403 e 429 tratados como no contrato; nenhuma credencial em log, diagnóstico ou mensagem.
- **Testes futuros:** servidor simulado com as respostas documentadas e, depois, instância de teste real.
- **Evidência:** Adaptador experimental em `Nagstamon/itsm_desks.py` (configurações em `desk_options.py`): lê, procura a marca, cria e comenta, sempre pela janela *Tickets...*, com confirmação e pelas escritas confirmadas; comentários internos. Desligado até ser configurado em *Settings → Integrations*. Testado contra uma simulação da API em `tests/test_itsm_desks.py`: suíte de contrato, resposta perdida sem segundo chamado, 401 e falha de rede sem segredo na mensagem. **Não confirmados:** os campos, a busca da marca e o formato das respostas, tirados da documentação do fabricante. **Não executado:** instância real. Sem resolver, fechar ou reabrir.
- **Origem:** CT01 · Estudo: RM31

### B-159 — Freshdesk
Fase 6I · P2 · M · IMPLEMENTADO
- **Problema:** quem usa Freshdesk abre e acompanha chamados copiando dados do alerta.
- **Comportamento esperado:** adaptador do contrato B-140: ler e vincular primeiro; depois criar e comentar manualmente, com prévia e confirmação, pela escrita do B-142. Mapeamento de estados por instância, com o estado nativo sempre visível.
- **Limites:** desligado por padrão; nada permitido até a política liberar. Conta dedicada de menor privilégio (chave de API do agente). Marca de correlação: campo personalizado, se a busca aceitar o tipo. Estados numéricos e personalizados; busca com atraso. Sem abertura automática (6G) nem anexos.
- **UX mínima:** instância e teste em *Integrations*; ação no menu do alerta e linha do chamado no detalhe.
- **Valor:** amplia o catálogo de chamados sem nova regra de segurança.
- **Dependências:** B-140, B-142, B-157; conta e instância de teste autorizadas.
- **Risco de regressão:** baixo; módulo novo e desligado.
- **Aceite:** passa a suíte de contrato de `tests/itsm_fake.py`; resposta perdida não duplica; 401, 403 e 429 tratados como no contrato; nenhuma credencial em log, diagnóstico ou mensagem.
- **Testes futuros:** servidor simulado com as respostas documentadas e, depois, instância de teste real.
- **Evidência:** Adaptador experimental em `Nagstamon/itsm_desks.py` (configurações em `desk_options.py`): lê, procura a marca, cria e comenta, sempre pela janela *Tickets...*, com confirmação e pelas escritas confirmadas; comentários internos. Desligado até ser configurado em *Settings → Integrations*. Testado contra uma simulação da API em `tests/test_itsm_desks.py`: suíte de contrato, resposta perdida sem segundo chamado, 401 e falha de rede sem segredo na mensagem. **Não confirmados:** os campos, a busca da marca e o formato das respostas, tirados da documentação do fabricante. **Não executado:** instância real. Sem resolver, fechar ou reabrir.
- **Origem:** CT02 · Estudo: RM31

### B-160 — Freshservice
Fase 6I · P2 · M · IMPLEMENTADO
- **Problema:** quem usa Freshservice abre e acompanha chamados copiando dados do alerta.
- **Comportamento esperado:** adaptador do contrato B-140: ler e vincular primeiro; depois criar e comentar manualmente, com prévia e confirmação, pela escrita do B-142. Mapeamento de estados por instância, com o estado nativo sempre visível.
- **Limites:** desligado por padrão; nada permitido até a política liberar. Conta dedicada de menor privilégio (chave de API do agente). Marca de correlação: campo personalizado, pelo filtro de tickets. *workspaces* entram na identidade da instância. Sem abertura automática (6G) nem anexos.
- **UX mínima:** instância e teste em *Integrations*; ação no menu do alerta e linha do chamado no detalhe.
- **Valor:** amplia o catálogo de chamados sem nova regra de segurança.
- **Dependências:** B-140, B-142, B-157; conta e instância de teste autorizadas.
- **Risco de regressão:** baixo; módulo novo e desligado.
- **Aceite:** passa a suíte de contrato de `tests/itsm_fake.py`; resposta perdida não duplica; 401, 403 e 429 tratados como no contrato; nenhuma credencial em log, diagnóstico ou mensagem.
- **Testes futuros:** servidor simulado com as respostas documentadas e, depois, instância de teste real.
- **Evidência:** Adaptador experimental em `Nagstamon/itsm_desks.py` (configurações em `desk_options.py`): lê, procura a marca, cria e comenta, sempre pela janela *Tickets...*, com confirmação e pelas escritas confirmadas; comentários internos. Desligado até ser configurado em *Settings → Integrations*. Testado contra uma simulação da API em `tests/test_itsm_desks.py`: suíte de contrato, resposta perdida sem segundo chamado, 401 e falha de rede sem segredo na mensagem. **Não confirmados:** os campos, a busca da marca e o formato das respostas, tirados da documentação do fabricante. **Não executado:** instância real. Sem resolver, fechar ou reabrir.
- **Origem:** CT03 · Estudo: RM31

### B-161 — HubSpot Service Hub
Fase 6I · P2 · M · IMPLEMENTADO
- **Problema:** quem usa HubSpot Service Hub abre e acompanha chamados copiando dados do alerta.
- **Comportamento esperado:** adaptador do contrato B-140: ler e vincular primeiro; depois criar e comentar manualmente, com prévia e confirmação, pela escrita do B-142. Mapeamento de estados por instância, com o estado nativo sempre visível.
- **Limites:** desligado por padrão; nada permitido até a política liberar. Conta dedicada de menor privilégio (token de *private app* ou OAuth com PKCE). Marca de correlação: propriedade de valor único, que recusa a segunda criação. Estado é a etapa de um *pipeline* configurável; mapeamento por *pipeline*. Sem abertura automática (6G) nem anexos.
- **UX mínima:** instância e teste em *Integrations*; ação no menu do alerta e linha do chamado no detalhe.
- **Valor:** amplia o catálogo de chamados sem nova regra de segurança.
- **Dependências:** B-140, B-142, B-157; conta e instância de teste autorizadas.
- **Risco de regressão:** baixo; módulo novo e desligado.
- **Aceite:** passa a suíte de contrato de `tests/itsm_fake.py`; resposta perdida não duplica; 401, 403 e 429 tratados como no contrato; nenhuma credencial em log, diagnóstico ou mensagem.
- **Testes futuros:** servidor simulado com as respostas documentadas e, depois, instância de teste real.
- **Evidência:** Adaptador experimental em `Nagstamon/itsm_desks.py` (configurações em `desk_options.py`): lê, procura a marca, cria e comenta, sempre pela janela *Tickets...*, com confirmação e pelas escritas confirmadas; comentários internos. Desligado até ser configurado em *Settings → Integrations*. Testado contra uma simulação da API em `tests/test_itsm_desks.py`: suíte de contrato, resposta perdida sem segundo chamado, 401 e falha de rede sem segredo na mensagem. **Não confirmados:** os campos, a busca da marca e o formato das respostas, tirados da documentação do fabricante. **Não executado:** instância real. Sem resolver, fechar ou reabrir.
- **Origem:** CT04 · Estudo: RM31

### B-162 — Zoho Desk
Fase 6I · P2 · M · IMPLEMENTADO
- **Problema:** quem usa Zoho Desk abre e acompanha chamados copiando dados do alerta.
- **Comportamento esperado:** adaptador do contrato B-140: ler e vincular primeiro; depois criar e comentar manualmente, com prévia e confirmação, pela escrita do B-142. Mapeamento de estados por instância, com o estado nativo sempre visível.
- **Limites:** desligado por padrão; nada permitido até a política liberar. Conta dedicada de menor privilégio (OAuth 2.0 da Zoho, por região). Marca de correlação: campo personalizado, se procurável. Região define API e login; créditos diários. Sem abertura automática (6G) nem anexos.
- **UX mínima:** instância e teste em *Integrations*; ação no menu do alerta e linha do chamado no detalhe.
- **Valor:** amplia o catálogo de chamados sem nova regra de segurança.
- **Dependências:** B-140, B-142, B-157; conta e instância de teste autorizadas.
- **Risco de regressão:** baixo; módulo novo e desligado.
- **Aceite:** passa a suíte de contrato de `tests/itsm_fake.py`; resposta perdida não duplica; 401, 403 e 429 tratados como no contrato; nenhuma credencial em log, diagnóstico ou mensagem.
- **Testes futuros:** servidor simulado com as respostas documentadas e, depois, instância de teste real.
- **Evidência:** Adaptador experimental em `Nagstamon/itsm_desks.py` (configurações em `desk_options.py`): lê, procura a marca, cria e comenta, sempre pela janela *Tickets...*, com confirmação e pelas escritas confirmadas; comentários internos. Desligado até ser configurado em *Settings → Integrations*. Testado contra uma simulação da API em `tests/test_itsm_desks.py`: suíte de contrato, resposta perdida sem segundo chamado, 401 e falha de rede sem segredo na mensagem. **Não confirmados:** os campos, a busca da marca e o formato das respostas, tirados da documentação do fabricante. **Não executado:** instância real. Sem resolver, fechar ou reabrir.
- **Origem:** CT05 · Estudo: RM31

### B-163 — Movidesk
Fase 6I · P2 · M · IMPLEMENTADO
- **Problema:** quem usa Movidesk abre e acompanha chamados copiando dados do alerta.
- **Comportamento esperado:** adaptador do contrato B-140: ler e vincular primeiro; depois criar e comentar manualmente, com prévia e confirmação, pela escrita do B-142. Mapeamento de estados por instância, com o estado nativo sempre visível.
- **Limites:** desligado por padrão; nada permitido até a política liberar. Conta dedicada de menor privilégio (token na URL, mascarado antes da primeira requisição). Marca de correlação: campo adicional, por filtro OData. Limite baixo por minuto; endereço completo nunca em log. Sem abertura automática (6G) nem anexos.
- **UX mínima:** instância e teste em *Integrations*; ação no menu do alerta e linha do chamado no detalhe.
- **Valor:** amplia o catálogo de chamados sem nova regra de segurança.
- **Dependências:** B-140, B-142, B-157; conta e instância de teste autorizadas.
- **Risco de regressão:** baixo; módulo novo e desligado.
- **Aceite:** passa a suíte de contrato de `tests/itsm_fake.py`; resposta perdida não duplica; 401, 403 e 429 tratados como no contrato; nenhuma credencial em log, diagnóstico ou mensagem.
- **Testes futuros:** servidor simulado com as respostas documentadas e, depois, instância de teste real.
- **Evidência:** Adaptador experimental em `Nagstamon/itsm_desks.py` (configurações em `desk_options.py`): lê, procura a marca, cria e comenta, sempre pela janela *Tickets...*, com confirmação e pelas escritas confirmadas; comentários internos. Desligado até ser configurado em *Settings → Integrations*. Testado contra uma simulação da API em `tests/test_itsm_desks.py`: suíte de contrato, resposta perdida sem segundo chamado, 401 e falha de rede sem segredo na mensagem. **Não confirmados:** os campos, a busca da marca e o formato das respostas, tirados da documentação do fabricante. **Não executado:** instância real. Sem resolver, fechar ou reabrir.
- **Origem:** CT09 · Estudo: RM31

### B-164 — OTRS, Znuny e OTOBO
Fase 6I · P2 · L · IMPLEMENTADO
- **Problema:** quem usa OTRS, Znuny e OTOBO abre e acompanha chamados copiando dados do alerta.
- **Comportamento esperado:** adaptador do contrato B-140: ler e vincular primeiro; depois criar e comentar manualmente, com prévia e confirmação, pela escrita do B-142. Mapeamento de estados por instância, com o estado nativo sempre visível.
- **Limites:** desligado por padrão; nada permitido até a política liberar. Conta dedicada de menor privilégio (usuário dedicado com sessão). Marca de correlação: campo dinâmico, por `TicketSearch`. Exige *web service* REST criado pelo administrador; versão conferida por produto. Sem abertura automática (6G) nem anexos.
- **UX mínima:** instância e teste em *Integrations*; ação no menu do alerta e linha do chamado no detalhe.
- **Valor:** amplia o catálogo de chamados sem nova regra de segurança.
- **Dependências:** B-140, B-142, B-157; conta e instância de teste autorizadas.
- **Risco de regressão:** baixo; módulo novo e desligado.
- **Aceite:** passa a suíte de contrato de `tests/itsm_fake.py`; resposta perdida não duplica; 401, 403 e 429 tratados como no contrato; nenhuma credencial em log, diagnóstico ou mensagem.
- **Testes futuros:** servidor simulado com as respostas documentadas e, depois, instância de teste real.
- **Evidência:** Adaptador experimental em `Nagstamon/itsm_desks.py` (configurações em `desk_options.py`): lê, procura a marca, cria e comenta, sempre pela janela *Tickets...*, com confirmação e pelas escritas confirmadas; comentários internos. Desligado até ser configurado em *Settings → Integrations*. Testado contra uma simulação da API em `tests/test_itsm_desks.py`: suíte de contrato, resposta perdida sem segundo chamado, 401 e falha de rede sem segredo na mensagem. **Não confirmados:** os campos, a busca da marca e o formato das respostas, tirados da documentação do fabricante. **Não executado:** instância real. Sem resolver, fechar ou reabrir.
- **Origem:** CT10 · Estudo: RM31
### B-143 — Abertura e atualização automática de chamados
Fase 6G · P2 · L · IMPLEMENTADO
- **Problema:** problema persistente depende de alguém lembrar de abrir e atualizar o chamado.
- **Comportamento esperado:** política por persistência, severidade, prioridade, cliente e estado da fonte abre o chamado; depois acrescenta só o que é relevante: agravamento, resultado autorizado de runbook e fatos do histórico.
- **Limites:** desligada por padrão, com simulação antes. Nada é criado com fonte velha ou com erro, nem para os problemas que já existiam ao ligar. Agrupa pelo incidente quando houver.
- **UX mínima:** editor de política com prévia do que seria aberto.
- **Valor:** chamado no prazo, sem ruído.
- **Dependências:** B-011, B-052, B-083, B-141, B-142, B-146.
- **Risco de regressão:** alto; escreve em sistema de terceiros.
- **Aceite:** fonte velha, downtime, reconhecido, instável e sintoma de causa conhecida não abrem chamado; a mesma evidência não é comentada duas vezes; teto de chamados por hora, com aviso ao atingir; comentário não leva segredo nem dado além do permitido.
- **Testes futuros:** tempestade de alertas, fonte velha, reinício, política alterada e teto atingido.
- **Evidência:** `Nagstamon/auto_tickets.py`: desligado por padrão e, ligado, começa como simulação, que só registra o que abriria (*Show simulation*). Abre só para os estados da lista que duram os minutos pedidos, com no máximo tantos por hora (o limite aparece na saúde das integrações), pelas escritas confirmadas do B-142. Nunca com coleta falha ou velha, reconhecido, em downtime, flapping, esperando causa conhecida, já vinculado ou alerta que já existia quando a política viu o monitor. A abertura roda numa thread própria. Testes em `tests/test_auto_tickets.py`. Depois: regra de prioridade (lista como P1,P2, prioridade ajustada à mão ou pelas regras) e um comentário automático só quando o alerta piora (WARNING para CRITICAL), nunca repetido, em chamado aberto pela política. Por fim: filtro por cliente do catálogo; alerta de um incidente que já tem chamado aberto entra nesse chamado em vez de abrir outro; comentários, uma vez cada, com o resultado de automações e runbooks e com reconhecimento e downtime no monitor. Os resultados só são lidos de um motor de automação que já esteja rodando. Em 2027-01-01: corrigida a criação, que falhava sempre fora da simulação, e acrescentadas novas tentativas enquanto o alerta durar. Falta testar com um sistema de chamados real.
- **Origem:** NV11, NV13 · Estudo: RM27

### B-144 — Resolução, fechamento e reabertura controlados
Fase 6G · P2 · L · IMPLEMENTADO
- **Problema:** chamado fica aberto depois da recuperação, ou é fechado quando o problema ainda existe.
- **Comportamento esperado:** propor ou aplicar a resolução só depois de um período mínimo em OK observado. Resolução técnica, resolução do chamado e fechamento administrativo são passos separados. Se o problema voltar dentro da janela, reabrir quando a plataforma e a política deixarem; senão, criar outro chamado relacionado ao anterior.
- **Limites:** falha do monitor, reinício, filtro e recurso que sumiu não são recuperação. Sem fechamento automático por padrão. Reconhecimento no monitor não é alterado sem política e autorização.
- **UX mínima:** política por cliente e motivo visível no detalhe.
- **Valor:** estado do chamado fiel ao que foi observado.
- **Dependências:** B-024, B-048, B-074, B-084, B-142, B-143.
- **Risco de regressão:** alto; fechar cedo esconde problema.
- **Aceite:** o tempo em OK só conta com coleta válida e pausa quando a fonte fica velha; recurso removido pede decisão humana; fechamento recusado mantém o chamado resolvido e avisa; chamado fechado nunca é reaberto contra a regra da plataforma; histórico do chamado anterior preservado.
- **Testes futuros:** queda da fonte durante a contagem, reinício, retorno no limite da janela, recurso removido e aprovação recusada.
- **Evidência:** Decisão do dono: propõe e alguém confirma. Depois dos minutos de OK, contados só entre coletas válidas, a janela *Tickets...* mostra *Ready to resolve* com o motivo; **Resolve ticket...** pede confirmação e resolve pelas escritas confirmadas. O GLPI resolve (estado 5); Jira e ServiceNow não, pelos workflows e códigos de fechamento de cada instância. Alerta que volta tira a proposta. Recurso removido do monitor parece OK para o Nagstamon, que só vê problemas; por isso só é proposto. Testes em `tests/test_auto_tickets.py` e `tests/test_glpi_tickets.py`. Depois, também com decisão do dono (propõe e alguém confirma): **Close...**, **Reopen...** e **New related ticket...** na janela *Tickets...*. Alerta que volta com o chamado resolvido propõe reabrir; com o chamado fechado, propõe um chamado novo que cita o anterior, guardado como `related`. Chamado fechado nunca é reaberto: o pedido é recusado antes de escrever. Transições pelas escritas confirmadas, uma chave por vez. O GLPI fecha (6) e reabre (2); Jira, ServiceNow e os sistemas do catálogo não.
- **Divergência da referência:** nela, um recurso que desaparece do monitor também leva à resolução. Aqui isso não é aceito como recuperação.
- **Origem:** NV14, NV15, NV16, NV17 · Estudo: RM27, RM28

## Fase 6H — Nagios XI

### B-147 — Nagios XI pela API REST
Fase 6H · P2 · L · PARCIAL
- **Problema:** o conector atual lê as páginas do Nagios Core; o XI tem API própria e nunca foi conferido.
- **Comportamento esperado:** adaptador próprio, com contrato por versão, capacidades declaradas, paginação, identificadores estáveis e chave de menor privilégio.
- **Limites:** o Nagios Core continua como está, sem migração automática. Comandos só depois da leitura validada.
- **UX mínima:** novo tipo no diálogo do servidor.
- **Valor:** suporte real a quem usa XI.
- **Dependências:** B-016, B-023, B-024, B-132; instância de teste do XI.
- **Risco de regressão:** baixo; tipo de servidor novo.
- **Aceite:** a chave, que a API recebe na URL, não aparece em log, erro nem exportação; lista parcial não vira ausência de problemas; falha ao ler objetos auxiliares fica visível; suíte do Core igual.
- **Testes futuros:** respostas gravadas por versão, página incompleta, chave inválida, somente leitura e comando sem resposta.
- **Evidência:** Tipo experimental *Nagios XI* (`servers/NagiosXI.py`), só leitura: `objects/hoststatus` e `objects/servicestatus` com a chave no parâmetro `apikey`, que nunca aparece em mensagem nem log. Lista com menos linhas que o `recordcount` é tratada como resposta incompleta, nunca como menos problemas. Contrato em CONECTORES. Testes com respostas simuladas em `tests/test_nagios_xi.py`. **Falta:** comandos e validação com um Nagios XI real; os campos vêm da documentação, não de uma instância.
- **Relação com B-006:** B-006 confere se o conector atual funciona com o XI; este item é o adaptador dedicado.
- **Origem:** NV34 · Estudo: RM22, RM27

## Fase 7A — Normalização, catálogo e tags

### B-091 — Catálogo de sistemas
Fase 7A · P1 · L · IMPLEMENTADO
- **Problema:** cada monitor usa nomes próprios.
- **Comportamento esperado:** entidade com ID, apelidos, ambiente, criticidade e donos, ligada a vários monitores.
- **Limites:** ambientes não se cruzam.
- **UX mínima:** importação e edição simples.
- **Valor:** base do contexto.
- **Dependências:** B-048.
- **Risco de regressão:** médio; cadastro desatualizado.
- **Aceite:** conflito e item não mapeado ficam visíveis.
- **Testes futuros:** importação válida, inválida e com apelido repetido.
- **Evidência:** `catalog.py`, `qui/dialogs/systems.py` e `catalog.json`; `tests/test_catalog.py` e `tests/test_incidents_window.py`. Alerta que serve a vários sistemas não pertence a nenhum, e aparece na aba *Check* com os não mapeados.
- **Extensão proposta (benchmark):** NV28: a identidade de cliente é o B-151.
- **Origem:** B40 · Estudo: RM07, RM11

### B-093 — Tags locais e nativas
Fase 7A · P1 · M · IMPLEMENTADO
- **Problema:** não há classificação comum entre monitores.
- **Comportamento esperado:** tags por origem, com prefixo, usadas em regras e filtros.
- **Limites:** tag local não altera o monitor.
- **UX mínima:** coluna e filtro.
- **Valor:** organiza por equipe, cliente e aplicação.
- **Dependências:** B-048.
- **Risco de regressão:** baixo.
- **Aceite:** nomes iguais de origens diferentes não colidem.
- **Testes futuros:** colisão, remoção e filtro combinado.
- **Evidência:** colunas *System* e *Tags*, ocultas por padrão, e `make_tags()` em `catalog.py`; prefixos `local:`, `group:` e `zabbix:`. Filtro pela pesquisa. Nas regras, por enquanto só os checklists e os incidentes semelhantes usam tags.
- **Origem:** B42 · Estudo: RM01, RM04

### B-088 — Detecção própria de flapping
Fase 7A · P2 · M · IMPLEMENTADO
- **Problema:** só se mostra o flapping informado pelo monitor.
- **Comportamento esperado:** calcular por transições observadas, com janela e limites.
- **Limites:** lacuna de coleta não é transição.
- **UX mínima:** indicador distinto do nativo.
- **Valor:** identifica instabilidade em qualquer fonte.
- **Dependências:** B-049.
- **Risco de regressão:** baixo.
- **Aceite:** alternância aciona, e estabilidade limpa.
- **Testes futuros:** sequências alternadas, estáveis e com lacunas.
- **Evidência:** `flapping.py`; texto `[UNSTABLE, n changes]` na mensagem, distinto do ícone nativo; `tests/test_flapping.py`. Desligado por padrão.
- **Auditoria de cobertura:** separar o flapping calculado do informado pelo monitor.
- **Origem:** B06 · Estudo: RM01

## Fase 7B — Deduplicação e correlação

### B-083 — Motor de incidentes e correlação
Fase 7B · P1 · L · IMPLEMENTADO
- **Problema:** sinais do mesmo problema aparecem soltos entre monitores.
- **Comportamento esperado:** agrupar por identidade mapeada, ambiente, janela e regras explicáveis, com ciclo de vida e união ou separação manual.
- **Limites:** o monitor continua sendo a autoridade do estado técnico; produção não se mistura a homologação sem regra.
- **UX mínima:** visão agrupada alternável.
- **Valor:** um incidente no lugar de vários alertas.
- **Dependências:** B-048, B-049, B-084, B-091.
- **Risco de regressão:** alto; associação errada.
- **Aceite:** mostra motivo e originais; agrupamento reversível; replay não altera o resultado.
- **Testes futuros:** fixtures de vários monitores, fora de ordem e concorrentes.
- **Evidência:** `incidents.py`, `qui/dialogs/incidents.py` e `incidents.json`; desligado por padrão. Uma regra: mesmo sistema, e portanto mesmo ambiente, com início próximo. Mostra o motivo; permite unir e separar. Só entram alertas de sistemas do catálogo.
- **Auditoria de cobertura:** ciclo: novo, aberto, reconhecido, em tratamento, resolvido e fechado, conforme política. Configuração de regras versionada. Nunca encerra por lacuna de coleta.
- **Origem:** B01, T26 · Estudo: RM01, RM04, RM07

### B-084 — Deduplicação por ciclo de vida
Fase 7B · P1 · M · IMPLEMENTADO
- **Problema:** repetição pode virar alerta novo.
- **Comportamento esperado:** repetição atualiza a última observação e o contador; retorno após resolução é ocorrência nova.
- **Limites:** texto sozinho não define identidade.
- **UX mínima:** nenhuma.
- **Valor:** contagem confiável.
- **Dependências:** B-048.
- **Risco de regressão:** médio.
- **Aceite:** replay idempotente; serviços diferentes não se fundem.
- **Testes futuros:** repetição, revisão e retorno.
- **Evidência:** `incidents.py`, sobre a mesma comparação do histórico: repetição só conta, retorno é ocorrência nova; `tests/test_incidents.py`.
- **Origem:** B02 · Estudo: RM01, RM03

### B-086 — Detecção de tempestade de alertas
Fase 7B · P1 · M · IMPLEMENTADO
- **Problema:** volume anormal esconde o que importa.
- **Comportamento esperado:** detectar por ambiente e serviço, com limite e histerese, e consolidar o aviso.
- **Limites:** crítico de prioridade P1 nunca some.
- **UX mínima:** faixa de aviso e acesso aos originais.
- **Valor:** foco durante a crise.
- **Dependências:** B-068, B-083.
- **Risco de regressão:** médio.
- **Aceite:** entra e sai do estado sem oscilar.
- **Testes futuros:** rajada, retorno e oscilação no limite.
- **Evidência:** `count_storms()` em `incidents.py` e aviso na barra superior; entra no limite e sai na metade dele. Agrupa mensagens de Telegram e webhook, exceto P1. Desligado por padrão.
- **Origem:** B04 · Estudo: RM03, RM04

## Fase 7C — Contexto, topologia e impacto

### B-095 — Correlação com GMUD
Fase 7C · P1 · M · IMPLEMENTADO
- **Problema:** não se vê que um alerta começou durante uma mudança.
- **Comportamento esperado:** associar por horário, escopo e componente, incluindo mudanças recentes.
- **Limites:** não é o downtime por GMUD; coincidência não é causa.
- **UX mínima:** indicação no incidente.
- **Valor:** acelera a decisão de reverter.
- **Dependências:** B-083, B-091.
- **Risco de regressão:** médio.
- **Aceite:** mostra evidência e janela; crítico continua visível.
- **Testes futuros:** dentro, fora e no limite da janela.
- **Evidência:** `find_changes()` em `incidents.py`: mudanças cadastradas em *Systems* e GMUDs ativas, até 2 horas depois do fim, sempre como coincidência.
- **Origem:** B44 · Estudo: RM04, RM07

### B-087 — Inibição por dependência
Fase 7C · P2 · M · IMPLEMENTADO
- **Problema:** sintomas geram avisos junto com a causa.
- **Comportamento esperado:** suprimir a notificação secundária por regra, com motivo, prazo e anulação.
- **Limites:** não apaga evento nem cria downtime.
- **UX mínima:** marca de inibido e motivo.
- **Valor:** menos ruído.
- **Dependências:** B-068, B-094.
- **Risco de regressão:** alto; supressão indevida.
- **Aceite:** agravamento ou fim da causa reavalia; modo desligado disponível.
- **Testes futuros:** causa resolvida, expirada e regra incorreta.
- **Evidência:** `inhibit()` em `incidents.py`, desligado por padrão. Só Telegram e webhook, por até 1 hora e nunca para P1. Agravamento, fim da causa ou *Tell it anyway* liberam o aviso.
- **Origem:** B05 · Estudo: RM03

### B-092 — Consulta à CMDB
Fase 7C · P2 · L · IMPLEMENTADO
- **Problema:** dados de ativos já existem fora da ferramenta.
- **Comportamento esperado:** leitura autorizada, com cache e atualidade.
- **Limites:** só leitura; só os campos necessários.
- **UX mínima:** dados no detalhe, com a idade.
- **Valor:** contexto sem recadastro.
- **Dependências:** B-016, B-091.
- **Risco de regressão:** médio.
- **Aceite:** falha da CMDB não afeta o monitoramento; dado velho é marcado.
- **Testes futuros:** API simulada fora do ar e desatualizada.
- **Evidência:** `Nagstamon/cmdb.py`, decisão do dono: GLPI. API REST do GLPI (`initSession` com token de usuário, computadores página a página com `range`, `killSession` sempre), só `GET`. Lê de hora em hora numa thread própria, depois de uma coleta, e guarda só nome, serial, estado, local, técnico, grupo técnico, comentário curto e data em `cmdb_cache.json`. A falha mantém o que já se sabia, e o dado com mais de 24 horas aparece como *OLD DATA*. Linha *CMDB* no painel de detalhes; estado em *Integration health*; tokens no keyring. Desligado por padrão, na aba *Integrations*. Testes em `tests/test_cmdb.py`. **Não executado:** GLPI real; a busca por critérios (`search`) não é usada.
- **Origem:** B41 · Estudo: RM04, RM07, RM15

### B-094 — Mapa de dependências
Fase 7C · P2 · L · IMPLEMENTADO
- **Problema:** relações entre serviços não são conhecidas.
- **Comportamento esperado:** grafo configurado ou importado, separando relação verificada de sugerida.
- **Limites:** dependência não é causalidade.
- **UX mínima:** visualização navegável.
- **Valor:** mostra o que pode ser afetado.
- **Dependências:** B-091.
- **Risco de regressão:** médio.
- **Aceite:** ciclos tratados; sintomas continuam visíveis.
- **Testes futuros:** ciclo, nó ausente e importação parcial.
- **Evidência:** `system_map.py` (posições, ciclos e ausentes), `qui/widgets/system_map.py` e aba *Map* da janela *Systems*; `tests/test_system_map.py` e `tests/test_oncall_window.py`. Relação verificada em linha cheia e sugerida em tracejada; o estado é só o dos alertas do próprio sistema, em cor e em texto.
- **Extensão proposta (benchmark):** NV22 a NV27: importação de mapas no B-148 e relações lidas dos monitores no B-150; este mapa continua.
- **Origem:** B43 · Estudo: RM07, RM08

### B-096 — Correlação com deploys
Fase 7C · P2 · M · IMPLEMENTADO
- **Problema:** alterações de versão não chegam ao NOC.
- **Comportamento esperado:** receber serviço, versão, ambiente e horário do CI/CD autorizado.
- **Limites:** deploy não é declarado causa.
- **UX mínima:** indicação na timeline.
- **Valor:** contexto de mudança.
- **Dependências:** B-070, B-091.
- **Risco de regressão:** baixo.
- **Aceite:** evento idempotente, com origem.
- **Testes futuros:** repetido, atrasado e de serviço não mapeado.
- **Evidência:** `POST /v1/deploys` em `inbound.py`, assinado com o segredo de eventos, e `deploys.py`; `tests/test_inbound.py` e `tests/test_incidents.py`. Repetido não duplica, ID com outro conteúdo é recusado, atrasado vale pelo próprio horário, e serviço não mapeado aparece na aba *Check*. Aparece na timeline do alerta e no contexto do incidente, como coincidência. Testado só com emissor local.
- **Origem:** B45 · Estudo: RM04, RM07

### B-097 — Impacto de negócio
Fase 7C · P2 · L · IMPLEMENTADO
- **Problema:** o alerta técnico não diz qual processo parou.
- **Comportamento esperado:** relacionar incidente a processo, criticidade e dependência, com regra documentada.
- **Limites:** estimativa não é perda real.
- **UX mínima:** estado do processo no incidente.
- **Valor:** comunicação com a gestão.
- **Dependências:** B-091, B-094.
- **Risco de regressão:** médio.
- **Aceite:** distingue impactado, degradado e desconhecido, com evidência.
- **Testes futuros:** regras de agregação e dados ausentes.
- **Evidência:** `processes()` em `catalog.py`: impactado, degradado, desconhecido ou sem problema conhecido, com evidência. É estimativa a partir dos alertas abertos.
- **Origem:** B46 · Estudo: RM07, RM08

### B-098 — Contatos por serviço
Fase 7C · P2 · S · IMPLEMENTADO
- **Problema:** descobrir quem acionar demora.
- **Comportamento esperado:** canais autorizados conforme catálogo e plantão.
- **Limites:** mínimo de dados pessoais; fora das exportações.
- **UX mínima:** seção no detalhe.
- **Valor:** acionamento rápido.
- **Dependências:** B-091.
- **Risco de regressão:** médio; privacidade.
- **Aceite:** contato ausente ou vencido é sinalizado.
- **Testes futuros:** vencido, ausente e exportação.
- **Evidência:** aba *Context* dos incidentes; contato vencido ou ausente é sinalizado e não sai na exportação. Quem está de plantão aparece junto, pelo B-101.
- **Origem:** B47 · Estudo: RM09, RM11

## Fase 7D — Causa provável e semelhantes

### B-085 — Hipóteses de causa raiz
Fase 7D · P2 · L · IMPLEMENTADO
- **Problema:** o analista deduz a causa sem apoio.
- **Comportamento esperado:** hipóteses por regras determinísticas, com relações, tempo e evidências.
- **Limites:** nunca age sozinha nem afirma certeza.
- **UX mínima:** seção no incidente, com correção humana.
- **Valor:** investigação mais curta.
- **Dependências:** B-083, B-091, B-094.
- **Risco de regressão:** médio; confiança indevida.
- **Aceite:** mostra sinais, alternativas e falta de evidência.
- **Testes futuros:** cenários com causa conhecida, ambígua e ausente.
- **Evidência:** `hypotheses()` e `judge_hypothesis()` em `incidents.py`: regras fixas (dependência verificada fora do ar, com o tempo a favor ou contra; relação aceita do monitor; GMUD, deploy e mudança no horário; primeiro alerta; causa confirmada em incidente semelhante), cada uma com sinais e o que pesa contra, e a linha *no evidence* com o que falta saber. Aba *Context* da janela *Incidents* com *Right* e *Wrong*; o julgamento fica no incidente, com autor, nota e horário, e a hipótese recusada vai para o fim. Testes em `tests/test_incidents.py`.
- **Auditoria de cobertura:** o analista pode corrigir a hipótese.
- **Origem:** B03 · Estudo: RM04, RM07

### B-089 — Incidentes semelhantes
Fase 7D · P2 · M · IMPLEMENTADO
- **Problema:** soluções anteriores não são encontradas.
- **Comportamento esperado:** buscar por serviço, tags, mensagem, causa e ações; RAG só depois, opcional.
- **Limites:** semelhança não garante solução.
- **UX mínima:** lista no incidente.
- **Valor:** reaproveita conhecimento.
- **Dependências:** B-049, B-083.
- **Risco de regressão:** baixo.
- **Aceite:** mostra origem, relevância e contexto.
- **Testes futuros:** casos semelhantes, parecidos e sem relação.
- **Evidência:** `find_similar()` em `incidents.py`, com relevância e motivos; sem RAG.
- **Origem:** B07 · Estudo: RM04, RM11

## Fase 7E — Mapas importados e dependências nativas

### B-148 — Mapas importados
Fase 7E · P2 · L · PARCIAL
- **Problema:** diagramas e mapas NagVis já existentes teriam de ser refeitos à mão.
- **Comportamento esperado:** importar `.cfg` do NagVis com a imagem de fundo (hosts, serviços, grupos, linhas, textos e mapas citados) e diagramas SVG, PNG e JPG. Cada elemento é ligado ao identificador do recurso e mostra o estado atual. Mapas podem conter mapas: cliente, ambiente, infraestrutura, sistema e serviço.
- **Limites:** o mapa de dependências do B-094 continua. Objeto não suportado é listado, não descartado em silêncio. Nada é buscado fora do arquivo.
- **UX mínima:** importação com resumo do que foi reconhecido, ligação manual e navegação com caminho de volta.
- **Valor:** aproveita mapas que a equipe já conhece.
- **Dependências:** B-024, B-091, B-094; B-151 para o nível de cliente.
- **Risco de regressão:** médio; arquivo externo é entrada não confiável.
- **Aceite:** SVG não executa script, evento nem CSS ativo e não carrega recurso externo; tipo real, tamanho, dimensões e profundidade são limitados; caminho fora da pasta é recusado; elemento sem correspondência, fonte velha e ciclo entre mapas ficam visíveis.
- **Testes futuros:** SVG hostil, imagem gigante, extensão falsa, `.cfg` quebrado, mapa circular e nomes repetidos entre monitores.
- **Evidência:** `Nagstamon/nagvis_maps.py` (leitura do `.cfg` como texto: hosts, serviços, grupos, mapas, linhas e textos; fundo PNG ou JPG só da pasta do mapa, conferido pelos bytes, até 20 MB e 8000 pixels; o resto é listado; ciclo entre mapas marcado; estado por elemento com todos os monitores), janela *Maps...* com importação, resumo do reconhecido, estados atualizados a cada 10 s, abertura de mapa interno com caminho de volta. Testes em `tests/test_nagvis_maps.py`. **Falta:** SVG (decisão do dono: fica para depois), estado de grupos (o monitor não informa membros aqui) e identificação de host sem correspondência (só se conhecem os hosts com alerta). Ligação manual feita: *Link...* na janela *Maps* troca o host ou serviço de um elemento e guarda o nome original do NagVis (`link_element()`).
- **Origem:** NV22, NV23, NV24, NV26 · Estudo: RM05, RM08, RM27, RM29

### B-150 — Dependências informadas pelos monitores
Fase 7E · P2 · L · PARCIAL
- **Problema:** a relação entre hosts já existe nos monitores, mas hoje é cadastrada à mão no catálogo.
- **Comportamento esperado:** ler pai e filho do Nagios e, quando viável, dependências do Zabbix e topologia do Dynatrace, e entregá-las ao mapa e à correlação com origem e horário.
- **Limites:** só leitura; os alertas originais continuam visíveis. Relação do monitor indica causa provável, nunca confirmada.
- **UX mínima:** origem da relação no mapa e no motivo do agrupamento.
- **Valor:** menos cadastro e agrupamento melhor.
- **Dependências:** B-083, B-087, B-094, B-132.
- **Risco de regressão:** médio; relação errada esconderia aviso.
- **Aceite:** falha ao ler relações não apaga as anteriores nem muda alertas, e a idade fica visível; ciclos tratados; relação importada só inibe aviso depois de aceita pelo usuário.
- **Testes futuros:** fixtures por monitor, ciclo, relação removida e leitura parcial.
- **Evidência:** `Nagstamon/monitor_relations.py` (leitura de `objectjson.cgi` do Nagios 4 e das dependências de trigger do Zabbix, nos dois conectores, no máximo uma vez por hora; guarda em `monitor_relations.json` com origem e horário; falha mantém o que foi lido; ciclo listado e nunca usado). Chave `monitor_relations_enabled`, desligada por padrão. Relação aceita em *Incidents > Relations...* segura o aviso do filho quando o pai está fora do ar, com os limites do B-087 e motivo no alerta (`inhibit_by_relations()` em `incidents.py`). Testes em `tests/test_monitor_relations.py`. Relação aceita entre hosts de sistemas diferentes aparece no mapa de sistemas como linha pontilhada com a origem (`get_relation_edges()` em `system_map.py`). **Falta:** topologia do Dynatrace: a documentação lida não confirma os nomes das relações entre entidades e não há token (escopo `entities.read`) para conferir. Não testado contra monitor real.
- **Origem:** NV27 · Estudo: RM07, RM20, RM21, RM27

### B-149 — Sugestão de associações por OCR
Fase 7E · P3 · M · ADIADO
- **Problema:** imagem sem texto selecionável exige ligar cada elemento à mão.
- **Comportamento esperado:** sugerir a ligação a partir dos textos encontrados na imagem, com grau de confiança.
- **Limites:** opcional e local: a imagem não sai do computador e nada é baixado em tempo de uso. Nunca liga sozinho.
- **UX mínima:** lista de sugestões para aceitar ou recusar.
- **Valor:** agiliza a importação de imagens.
- **Dependências:** B-032, B-148.
- **Risco de regressão:** baixo; recurso separado.
- **Aceite:** sem revisão humana nada é gravado; funciona sem rede; licença e CVEs da dependência aprovadas antes.
- **Testes futuros:** imagem sem texto, nomes parecidos, imagem grande e cancelamento.
- **Evidência:** nenhuma implementação localizada na busca por texto de 2026-12-17.
- **Decisão do dono (2026-12-18):** adiado até a aprovação de uma dependência de OCR.
- **Origem:** NV25 · Estudo: RM27

## Fase 8A — Runbooks, simulação e aprovação

### B-011 — `dry_run` nas regras de automação
Fase 8A · P1 · S · IMPLEMENTADO
- **Problema:** não há como testar uma regra sem executar o script.
- **Comportamento esperado:** com `dry_run`, registra o comando que seria executado e não o executa.
- **Limites:** fora do escopo: simular o efeito do script.
- **UX mínima:** nenhuma.
- **Valor:** regras conferidas antes de agir.
- **Dependências:** B-020.
- **Risco de regressão:** baixo; regras sem a chave não mudam.
- **Aceite:** nenhum processo iniciado; registro marcado como simulação no `automation.log`.
- **Testes futuros:** regra com e sem `dry_run`.
- **Evidência:** `dry_run` por regra ou geral em `automation.py`; evento `simulation` no `automation.log`; `tests/test_automation.py`.
- **Complemento do catálogo:** a prévia mostra gatilho, parâmetros, alvo, ações e restrições, e também não envia notificação. Ela não garante sucesso na execução real.
- **Origem:** T27

### B-106 — Biblioteca de runbooks
Fase 8A · P1 · L · IMPLEMENTADO
- **Problema:** procedimentos ficam dispersos.
- **Comportamento esperado:** runbooks versionados, com parâmetros, permissões e gatilho, manuais ou automatizados.
- **Limites:** importar ou abrir nunca executa.
- **UX mínima:** busca e associação ao alerta.
- **Valor:** resposta padronizada.
- **Dependências:** B-020.
- **Risco de regressão:** médio.
- **Aceite:** versão e aprovação registradas; regras atuais reaproveitadas quando seguras.
- **Testes futuros:** importação válida, inválida e nova versão.
- **Evidência:** `runbooks.py`, `qui/dialogs/runbooks.py` e `runbooks.json`; `tests/test_runbooks.py` e `tests/test_runbooks_window.py`. Conteúdo alterado vira versão nova, que precisa ser liberada; importação nunca traz liberação. Scripts são os das regras existentes. Nenhum runbook começa sozinho: o gatilho só o oferece para o alerta.
- **Origem:** B48 · Estudo: RM04, RM12

### B-108 — Aprovação vinculada à ação
Fase 8A · P1 · M · IMPLEMENTADO
- **Problema:** confirmar na interface não garante o que será executado.
- **Comportamento esperado:** aprovação presa a ação, alvo, parâmetros, versão, estado e validade, verificada na execução.
- **Limites:** a verificação é do núcleo, não da interface nem da IA.
- **UX mínima:** resumo exato do que será aprovado.
- **Valor:** controle real sobre automação.
- **Dependências:** B-018, B-022.
- **Risco de regressão:** alto.
- **Aceite:** parâmetro alterado, prazo vencido, replay e usuário sem permissão são negados.
- **Testes futuros:** cada caso de negação.
- **Evidência:** `approvals.py` e `Runner` em `runbooks.py`. Vale uma vez, por 5 minutos, para a mesma pessoa, versão, passo, alvo, parâmetros, comando, conteúdo do script e estado do alerta; o núcleo confere na execução. Vale para passos de runbook; as regras automáticas seguem sem aprovação.
- **Origem:** B50 · Estudo: RM12

### B-115 — Diagnóstico somente leitura
Fase 8A · P1 · M · IMPLEMENTADO
- **Problema:** age-se antes de reunir evidência.
- **Comportamento esperado:** coletar o mínimo necessário, com prazo e proveniência, antes do plano.
- **Limites:** nenhuma escrita; capacidade não declarada é negada.
- **UX mínima:** resultado no incidente.
- **Valor:** decisão com evidência.
- **Dependências:** B-018, B-106.
- **Risco de regressão:** baixo.
- **Aceite:** fluxo diagnóstico, plano, aprovação, execução, recheck, validação e auditoria demonstrado.
- **Testes futuros:** diagnóstico com falha, parcial e negado.
- **Evidência:** `diagnostics.py`: estado, outros alertas do host, comentários, histórico e sistema, com origem, horário, prazo e recusa do que o runbook não declara. O último fica no incidente. O fluxo até a auditoria é demonstrado em teste, com monitor simulado.
- **Origem:** T28 · Estudo: RM12

### B-107 — Editor visual de regras
Fase 8A · P2 · L · IMPLEMENTADO
- **Problema:** regras só são editadas em arquivo.
- **Comportamento esperado:** formulário com validação e prévia.
- **Limites:** sem perder campos do arquivo; sem redesenho geral.
- **UX mínima:** aba *Automation*.
- **Valor:** uso sem conhecer YAML.
- **Dependências:** B-011, B-106.
- **Risco de regressão:** médio; perda de comentários do arquivo.
- **Aceite:** abrir e salvar sem mudança mantém a regra equivalente; ciclo e ação desconhecida recusados.
- **Testes futuros:** ida e volta com regras reais anonimizadas.
- **Evidência:** `rules_file.py` e `qui/dialogs/rules.py`; `tests/test_rules_file.py`. Salvar sem mudança não altera um byte; comentários são mantidos, com cópia `.bak`. Regra nova começa simulando. A recusa de ciclo só fará sentido com o B-109.
- **Origem:** B49 · Estudo: RM04, RM25

## Fase 8B — Execução governada e validação

### B-110 — Histórico de execução
Fase 8B · P1 · M · IMPLEMENTADO
- **Problema:** o registro atual é um arquivo, sem vínculo com o incidente.
- **Comportamento esperado:** ID, origem, autor, parâmetros sanitizados, etapas, horários, estado e saída limitada.
- **Limites:** saída sensível protegida.
- **UX mínima:** lista de execuções.
- **Valor:** auditoria e diagnóstico.
- **Dependências:** B-015, B-049.
- **Risco de regressão:** baixo.
- **Aceite:** falha, cancelamento e desconhecido persistem.
- **Testes futuros:** reinício durante a execução.
- **Evidência:** `automation_runs.py` e `automation_runs.sqlite3`; janela *Automation runs*; `tests/test_automation_runs.py` e `tests/test_automation_window.py`. Reinício no meio vira "desconhecido", nunca êxito.
- **Auditoria de cobertura:** cada execução fica ligada ao alerta ou incidente de origem.
- **Origem:** B52 · Estudo: RM12

### B-111 — Validação após automação
Fase 8B · P1 · M · IMPLEMENTADO
- **Problema:** script terminado não prova recuperação.
- **Comportamento esperado:** recheck ou nova consulta dentro de uma janela.
- **Limites:** sem recheck onde o conector não suporta.
- **UX mínima:** estado enviado, aceito, executado, verificado ou recuperado.
- **Valor:** só encerra o que voltou.
- **Dependências:** B-022, B-110.
- **Risco de regressão:** médio.
- **Aceite:** saída zero com monitor em `CRITICAL` não é resolução; prazo vencido pede ação humana.
- **Testes futuros:** recuperação, falha e falta de resposta.
- **Evidência:** `verify_seconds` e `recheck_after` por regra; só vale coleta começada depois do fim do script; `tests/test_automation_runs.py`.
- **Origem:** B53 · Estudo: RM12

### B-112 — Circuit breaker
Fase 8B · P1 · M · IMPLEMENTADO
- **Problema:** regra com defeito pode repetir falhas.
- **Comportamento esperado:** interromper por regra e alvo após falhas, com espera e retomada controlada.
- **Limites:** não afeta outros alvos.
- **UX mínima:** estado e reinício autorizado.
- **Valor:** limita o dano.
- **Dependências:** B-110.
- **Risco de regressão:** médio.
- **Aceite:** novas execuções param; retomada auditada.
- **Testes futuros:** falhas seguidas e recuperação parcial.
- **Evidência:** `breaker_failures` e `breaker_seconds` por regra; a pausa vale por regra, monitor, host e serviço, sobrevive a reinício e é encerrada na janela, com registro `breaker_reset`.
- **Origem:** B54

### B-113 — Concorrência e travas
Fase 8B · P1 · M · IMPLEMENTADO
- **Problema:** duas ações podem disputar o mesmo recurso.
- **Comportamento esperado:** limites globais, por conector e por alvo, com trava segura e fila.
- **Limites:** trava não sobrevive a crash sem prazo.
- **UX mínima:** fila visível.
- **Valor:** evita conflito.
- **Dependências:** B-110.
- **Risco de regressão:** médio; bloqueio indevido.
- **Aceite:** ações simultâneas no mesmo alvo seguem a política.
- **Testes futuros:** disputa, crash e prazo vencido.
- **Evidência:** `max_workers`, `max_per_server`, `max_per_target` e `max_wait_seconds`; trava em memória, que não sobrevive a crash; a fila aparece na janela como `waiting`.
- **Origem:** B55 · Estudo: RM12

### B-062 — Indicadores de automação
Fase 8B · P2 · S · IMPLEMENTADO
- **Problema:** não se sabe se a automação ajuda.
- **Comportamento esperado:** execuções, êxitos, falhas, canceladas, desconhecidas, recuperações e duração.
- **Limites:** economia de tempo é estimativa, com premissas.
- **UX mínima:** seção no dashboard.
- **Valor:** decide o que manter.
- **Dependências:** B-110, B-111.
- **Risco de regressão:** baixo.
- **Aceite:** código de saída zero não conta como incidente resolvido.
- **Testes futuros:** histórico com todos os resultados.
- **Evidência:** linha *Automation* no dashboard, no período escolhido; economia de tempo não é estimada.
- **Auditoria de cobertura:** B29 aparece em 5–8 na origem. Fica em 8B porque depende do histórico de execução; isso evita ciclo com 5D.
- **Origem:** B29 · Estudo: RM12

### B-109 — Encadeamento de passos
Fase 8B · P2 · L · IMPLEMENTADO
- **Problema:** cada regra roda um único script.
- **Comportamento esperado:** passos com condição, prazo, dependência, variáveis tipadas e parada segura.
- **Limites:** rollback só quando definido e permitido.
- **UX mínima:** lista de passos no runbook.
- **Valor:** tratativa completa.
- **Dependências:** B-106, B-110.
- **Risco de regressão:** alto.
- **Aceite:** passo falho segue a política e não continua às cegas.
- **Testes futuros:** falha no início, no meio e no rollback.
- **Evidência:** `chains.py` e `Runner` em `runbooks.py`; `tests/test_chains.py`. Condição, prazo, dependência, parâmetros com tipo, política de falha e passo que desfaz outro. Resultado desconhecido sempre para. Cada passo é conferido de novo na hora de executar. Testado só com monitor simulado.
- **Origem:** B51 · Estudo: RM12, RM25

### B-114 — Rundeck e AWX
Fase 8B · P2 · L · IMPLEMENTADO
- **Problema:** automação corporativa já vive em outras ferramentas.
- **Comportamento esperado:** delegar jobs permitidos, com ID, parâmetros e retorno seguros.
- **Limites:** opcional e desligado; licença e API A VERIFICAR.
- **UX mínima:** destino no runbook.
- **Valor:** reaproveita o que existe.
- **Dependências:** B-016, B-108.
- **Risco de regressão:** médio.
- **Aceite:** envio, consulta, cancelamento e estado desconhecido tratados.
- **Testes futuros:** API simulada.
- **Evidência:** `Nagstamon/job_runners.py` e passo `job` dos runbooks, decisão do dono: passo de runbook. Só jobs da lista permitida das configurações (`rundeck:<id>`, `awx:<id do template>`), sempre com aprovação, como os outros passos que agem. O job recebe os parâmetros do runbook e monitor, host, serviço e estado. É enviado uma vez: resposta perdida vira *unknown* e nunca é reenviada. Estado consultado (running, succeeded, failed, canceled ou unknown), e **Stop** de uma sequência cancela o job. Tokens no keyring. Rundeck conferido na documentação oficial (API 41, abort por `GET`); no AWX a resposta do lançamento e os estados não foram confirmados na documentação oficial, e o código aceita `job` ou `id`. Testes em `tests/test_job_runners.py` e `tests/test_runbooks.py`. **Não executado:** Rundeck e AWX reais.
- **Origem:** B56 · Estudo: RM12, RM13

## Fase 8C — Gestão local do incidente

### B-102 — Passagem de turno
Fase 8C · P1 · M · IMPLEMENTADO
- **Problema:** pendências se perdem na troca.
- **Comportamento esperado:** pacote com pendência, responsável, última ação, próximo passo e prazo.
- **Limites:** local primeiro, por exportação; confirmação de recebimento (P2) só no modo central.
- **UX mínima:** assistente a partir do relatório de turno.
- **Valor:** continuidade.
- **Dependências:** B-057, B-099.
- **Risco de regressão:** baixo.
- **Aceite:** toda pendência aberta entra; histórico preservado.
- **Testes futuros:** turno sem pendência e com muitas.
- **Evidência:** `handover.py`, `qui/dialogs/handover.py` e `handovers.json`; `tests/test_handover.py`. Sem confirmação de recebimento, que é do modo central.
- **Origem:** B35 · Estudo: RM10, RM11

### B-103 — Checklist por tipo de incidente
Fase 8C · P1 · M · IMPLEMENTADO
- **Problema:** etapas dependem da memória.
- **Comportamento esperado:** etapas obrigatórias e opcionais, com evidência.
- **Limites:** marcar não executa comando.
- **UX mínima:** seção no incidente.
- **Valor:** atendimento uniforme.
- **Dependências:** B-049.
- **Risco de regressão:** baixo.
- **Aceite:** versão e estado persistem; conclusão exige as obrigatórias.
- **Testes futuros:** mudança de versão no meio do uso.
- **Evidência:** `incident_documents.py` e aba *Checklist*; `tests/test_incident_documents.py`. O incidente guarda uma cópia da versão usada, e fechar exige as etapas obrigatórias.
- **Origem:** B36 · Estudo: RM11, RM12

### B-099 — Responsável pelo incidente
Fase 8C · P2 · M · IMPLEMENTADO
- **Problema:** não se sabe quem está atuando.
- **Comportamento esperado:** assumir e repassar, com registro.
- **Limites:** no modo local, deixa claro que não é compartilhado.
- **UX mínima:** coluna e menu de contexto.
- **Valor:** evita trabalho duplicado.
- **Dependências:** B-049.
- **Risco de regressão:** médio; falsa impressão de sincronismo.
- **Aceite:** mudança auditada; compartilhamento só com B-126.
- **Testes futuros:** assumir, repassar e reiniciar.
- **Evidência:** `alert_marks.py`, `qui/dialogs/responsible.py` e coluna *Responsible*, oculta por padrão; `tests/test_alert_marks.py` e `tests/test_deliveries_window.py`. Só local, e o diálogo diz isso.
- **Extensão proposta (benchmark):** NV03: equipe além da pessoa, pacote 8E, só local. No modo central (B-126), dois operadores não assumem o mesmo incidente sem resolver o conflito: o segundo vê quem assumiu e confirma a troca, e ambos ficam no registro.
- **Origem:** B13 · Estudo: RM06, RM09, RM10

### B-104 — Pós-incidente
Fase 8C · P2 · M · IMPLEMENTADO
- **Problema:** o aprendizado não é registrado.
- **Comportamento esperado:** modelo com causa, timeline, impacto, solução, ações e prazos.
- **Limites:** hipótese separada de fato; revisão humana.
- **UX mínima:** documento exportável.
- **Valor:** evita reincidência.
- **Dependências:** B-051.
- **Risco de regressão:** baixo.
- **Aceite:** vínculo e versão preservados.
- **Testes futuros:** incidente com causa confirmada e sem causa.
- **Evidência:** aba *Review*, com versões e exportação em CSV, JSON ou PDF. Causa não confirmada sai como hipótese. A timeline vem do histórico.
- **Origem:** B37 · Estudo: RM11

### B-105 — Comunicado de indisponibilidade
Fase 8C · P2 · M · IMPLEMENTADO
- **Problema:** cada comunicado é escrito do zero.
- **Comportamento esperado:** modelos por público, com impacto, estado e próxima atualização.
- **Limites:** revisão obrigatória; sem detalhes internos.
- **UX mínima:** prévia antes do envio.
- **Valor:** comunicação rápida e consistente.
- **Dependências:** B-066.
- **Risco de regressão:** médio; divulgação indevida.
- **Aceite:** nada sai sem aprovação; envio auditado.
- **Testes futuros:** modelos com campos ausentes e sensíveis.
- **Evidência:** aba *Message*: três públicos, prévia e bloqueio de nome de host, IP, endereço, senha e campo ausente. Copia ou envia ao Telegram só depois da aprovação, com registro em `agent_actions.log`.
- **Origem:** B38 · Estudo: RM09, RM11

### B-174 — Origem do alerta no histórico (GMUD ou deploy)
Fase 8C · P1 · M · IMPLEMENTADO
- **Problema:** quando um alerta volta, "o que mudou logo antes?" depende da memória.
- **Comportamento esperado:** ao começar, o alerta guarda no próprio histórico a GMUD, a mudança do catálogo ou o deploy em curso ou terminado até 2 horas antes, como *From GMUD* ou *From deploy*.
- **Limites:** é coincidência no tempo, e o texto diz isso (*same time, no proof*); só o que está no catálogo, nas regras de GMUD ou foi informado por deploy; alertas anteriores a este recurso não são completados.
- **UX mínima:** linha do tempo, detalhes na página, histórico pesquisável pelo número da GMUD e coluna na passagem de turno.
- **Valor:** resposta imediata na recorrência, mesmo depois de a mudança ser apagada.
- **Dependências:** B-057, B-095, B-096.
- **Risco de regressão:** médio: roda a cada coleta; uma falha aqui não interrompe o histórico.
- **Aceite:** a origem fica gravada uma vez por ocorrência e aparece quando o alerta volta.
- **Testes futuros:** GMUD, catálogo e deploys reais.
- **Evidência:** `Nagstamon/alert_evidence.py`, evento `change` em `history.py`, sem mudar o banco; `tests/test_alert_evidence.py` e `tests/test_alert_evidence_window.py`. A regra de GMUD não tem início, então só vale para alerta que começou até 2 horas antes de ser visto.
- **Origem:** comentário recebido pelo dono no LinkedIn, 2026-12-22

### B-175 — Hipóteses descartadas por alerta
Fase 8C · P1 · S · IMPLEMENTADO
- **Problema:** o turno seguinte repete testes já feitos.
- **Comportamento esperado:** registrar a hipótese descartada e, se quiser, como foi descartada, com autor e hora.
- **Limites:** só neste computador; só para alerta aberto e com o histórico ligado; não é apagada nem editada.
- **UX mínima:** *Ruled out...* no menu do alerta, no painel de detalhes e na página.
- **Valor:** menos retrabalho na troca de turno e na recorrência.
- **Dependências:** B-057, B-102.
- **Risco de regressão:** baixo.
- **Aceite:** aparece na linha do tempo, na passagem de turno e de novo quando o alerta volta.
- **Testes futuros:** uso em turno real.
- **Evidência:** ação `ruled_out` em `history.py`, `qui/dialogs/ruled_out.py` e `POST /api/do`; senhas e tokens no texto são mascarados como no resto do histórico; os mesmos testes do B-174 e `tests/test_web_pages.py`.
- **Origem:** comentário recebido pelo dono no LinkedIn, 2026-12-22

## Fase 8D — Plantão e escalonamento

### B-100 — Escalonamento N1, N2 e N3
Fase 8D · P2 · L · IMPLEMENTADO
- **Problema:** escalar depende de lembrar o prazo.
- **Comportamento esperado:** política por prazo, prioridade e confirmação.
- **Limites:** notificar não é abrir chamado.
- **UX mínima:** editor simples de política.
- **Valor:** ninguém fica sem atender.
- **Dependências:** B-067, B-101.
- **Risco de regressão:** médio.
- **Aceite:** não atendimento, feriado e destinatário indisponível tratados.
- **Testes futuros:** relógio e calendário simulados.
- **Evidência:** `escalate()` e `Escalation` em `oncall.py`, com `notifier.py`; `tests/test_oncall.py`, com relógio e calendário simulados. Desligado por padrão, com modo só de simulação e registro. Destinatário indisponível passa ao próximo nível; no último, vai aos chats habituais. Só local: depende deste Nagstamon aberto.
- **Auditoria de cobertura:** política local é simulação e aviso. Escalonamento compartilhado exige B-126.
- **Origem:** B33 · Estudo: RM06, RM09

### B-101 — Plantão
Fase 8D · P2 · L · IMPLEMENTADO
- **Problema:** a escala fica fora da ferramenta.
- **Comportamento esperado:** rotação, substituição, fuso, janelas e reserva, com importação opcional.
- **Limites:** escala local não é autoridade compartilhada.
- **UX mínima:** calendário simples.
- **Valor:** aviso à pessoa certa.
- **Dependências:** B-098.
- **Risco de regressão:** médio.
- **Aceite:** lacunas visíveis; virada de horário correta.
- **Testes futuros:** substituição, lacuna e horário de verão.
- **Evidência:** `oncall.py` e janela *On call*; `tests/test_oncall.py` e `tests/test_oncall_window.py`. Rotação, substituição, ausência, reserva, fuso, janelas e feriados; lacunas aparecem no calendário. Importa e exporta JSON, sem chats nem ausências na exportação.
- **Auditoria de cobertura:** uso compartilhado exige B-126.
- **Origem:** B34 · Estudo: RM09

## Fase 8E — Triagem operacional e clientes

### B-151 — Identidade de cliente
Fase 8E · P1 · M · IMPLEMENTADO
- **Problema:** hosts e serviços com o mesmo nome em clientes diferentes podem se confundir, e não há como recortar por cliente.
- **Comportamento esperado:** cliente com ID estável, ligado a ambientes, instâncias de monitor, grupos e organizações do ITSM; nome e apelido podem mudar sem perder o vínculo.
- **Limites:** um alerta sem cliente fica como não mapeado, nunca no cliente errado. Não é isolamento de acesso: isso é do B-126.
- **UX mínima:** campo no catálogo e filtro por cliente.
- **Valor:** base para contadores, chamados e mapas por cliente.
- **Dependências:** B-048, B-091.
- **Risco de regressão:** médio; o catálogo existente precisa abrir sem mudança.
- **Aceite:** nomes iguais em clientes diferentes nunca se juntam; renomear não altera histórico; conflito de regra fica visível; catálogo antigo continua válido.
- **Testes futuros:** colisão de nomes, renomeação, regra ambígua e catálogo sem clientes.
- **Evidência:** `catalog.py`: lista `customers` (id, nome, outros nomes, monitores) e `customer` em cada sistema; `Catalog.customer()` devolve o cliente ou o motivo da dúvida. Aba *Customers* e campo *Customer* em *Systems*; coluna *Customer* (oculta por padrão), pesquisável; contagem por cliente no dashboard. Testes em `tests/test_customers_stages.py`. Não há filtro próprio por cliente além da pesquisa.
- **Origem:** NV28 · Estudo: RM27

### B-145 — Fluxo operacional de atendimento
Fase 8E · P1 · L · IMPLEMENTADO
- **Problema:** não se vê o que é novo, o que alguém já viu e o que está em tratamento.
- **Comportamento esperado:** etapa do atendimento por alerta ou incidente: novo, visualizado, em atendimento, aguardando, em validação e concluído. *Visualizado* guarda operador e horário. O item volta à fila, com motivo, quando é abandonado, transferido ou tem o chamado encerrado sem recuperação técnica. Contadores por etapa, monitor, cliente e prioridade.
- **Limites:** estado técnico, atendimento e chamado são dimensões independentes. Visualizar não reconhece, não atribui e não muda o monitor. O reconhecimento nunca é removido automaticamente sem política e autorização. Local até o B-126, com aviso.
- **UX mínima:** coluna, ação no menu e contadores no dashboard, sem tela nova.
- **Valor:** nada se perde entre o alerta e o atendimento.
- **Dependências:** B-049, B-060, B-083, B-099; B-151 para o recorte por cliente.
- **Risco de regressão:** médio; amplia a janela e as marcas locais.
- **Aceite:** nenhuma mudança de etapa gera chamada ao monitor; concluído não encerra problema ativo; a passagem de tempo sozinha não marca como visualizado; nova ocorrência volta como nova; cada mudança registra operador, origem, horário, alvo e resultado; contadores conferem com a lista.
- **Testes futuros:** transições inválidas, reinício, nova ocorrência, chamado fechado com problema ativo e fonte velha.
- **Evidência:** etapas em `alert_marks.py` (`set_stage()`, chave `stages` em `alert_marks.json`), janela *Stage...* no menu e no painel, coluna *Stage* (oculta por padrão), registro em `agent_actions.log` e na timeline, contagem por etapa no dashboard, alertas sem atendimento (etapa nova, sem reconhecimento nem downtime) por prioridade com o tempo do mais antigo (`count_alerts()` e `describe_team()` em `dashboard.py`), contagem de cada etapa por monitor quando há mais de um. Testes em `tests/test_customers_stages.py`. etapa por incidente ao lado do estado, sem mudar as etapas dos alertas (`set_stage()` em `incidents.py`, coluna e seletor na janela *Incidents*). Volta automática à fila feita: chamado resolvido ou fechado com o alerta ainda em problema, numa coleta válida, põe o alerta de novo em *New*, com motivo, uma vez por fechamento (`auto_tickets.py`, `requeue()`). **Limite:** o tempo sem atendimento usa a duração do alerta no monitor.
- **Divergências da referência:** nela o sistema marca como visto após dois minutos e remove o reconhecimento quando o chamado é fechado à mão. Nenhum dos dois é adotado por padrão.
- **Origem:** NV01, NV02, NV04, NV06 · Estudo: RM06, RM10, RM27

### B-146 — Regras globais de triagem
Fase 8E · P2 · L · IMPLEMENTADO
- **Problema:** filtros, silêncios, avisos e automações têm regras separadas, e não se vê qual delas afetou um alerta.
- **Comportamento esperado:** regras por cliente, fonte, ambiente, grupo, host, serviço, severidade, duração e prioridade, com efeito explícito em um de quatro alvos: exibição, aviso, criação de chamado ou comando no monitor.
- **Limites:** um efeito nunca implica outro: ocultar não silencia chamado nem muda o monitor. Comando continua exigindo a aprovação e os limites atuais. Os filtros existentes não são convertidos.
- **UX mínima:** editor com prévia dos alertas afetados e o motivo no detalhe do alerta.
- **Valor:** menos ruído sem perder controle.
- **Dependências:** B-036, B-041, B-107, B-145, B-151.
- **Risco de regressão:** médio; regra ampla demais esconde alerta.
- **Aceite:** ordem e conflito entre regras são previsíveis; toda regra tem autor, motivo e prazo opcional; o total ocultado fica sempre visível; simulação não altera nada.
- **Testes futuros:** conflito, regra vencida, campo ausente na fonte e simulação contra o histórico.
- **Evidência:** `Nagstamon/triage.py` (regras em `triage_rules.json`, ordem, exceção *allow*, prazo, autor e motivo, simulação); efeitos em `is_triaged_out()` de `servers/Generic.py`, `update()` de `notifier.py`, `new_alerts()` de `telegram_bot.py` e `triaged_out()` de `automation.py`; janela *Triage rules...* com prévia, motivo no painel de detalhes e total oculto na barra superior e no dashboard. Testes em `tests/test_triage.py`. O efeito *ticket* fica guardado até existir abertura automática (6G). A simulação contra o histórico não foi feita: a prévia usa os alertas atuais.
- **Origem:** NV07 · Estudo: RM03, RM27

### B-165 — Painel de turno
Fase 8E · P2 · M · IMPLEMENTADO
- **Problema:** etapa, responsável, incidente, SLA e chamado existem, mas em lugares diferentes; quem assume o turno não vê uma fila só.
- **Comportamento esperado:** uma janela com os alertas abertos como fila de trabalho, agrupados por incidente e ordenados por prioridade e urgência, com contadores por etapa e ações de atendimento.
- **Limites:** não substitui a tabela nem a barra; não envia nada ao monitor. Reconhecimento, downtime e recheck continuam na tabela. Etapa e responsável só existem neste Nagstamon.
- **UX mínima:** *Shift panel...* no menu principal, sem bloquear as outras janelas.
- **Valor:** saber o que fazer agora e o que ainda não tem dono.
- **Dependências:** B-054, B-060, B-074, B-145.
- **Risco de regressão:** baixo; a janela é separada e parada enquanto fechada.
- **Aceite:** mostra os mesmos alertas da tabela; seleção e grupos recolhidos ficam como estão quando chegam dados; alerta de outra pessoa só é assumido depois de uma pergunta; monitor sem resposta é avisado.
- **Testes futuros:** uso em turno real com muitos alertas.
- **Evidência:** `Nagstamon/shift_panel.py` (filtros, contagem, ordem e grupos) e `qui/dialogs/shift_panel.py`; `tests/test_shift_panel.py`. Tela conferida em imagem com dados fictícios, não num turno real.
- **Origem:** pedido do dono (interface B)

### B-166 — DashManage, central web local
Fase 8E · P2 · L · PARCIAL
- **Problema:** o menu do botão direito tem muitas entradas, e cada uma abre uma janela diferente.
- **Comportamento esperado:** *Open DashManage* abre uma página no navegador com menu lateral, de onde se chega a tudo, inclusive à visão dos alertas. Quatro etapas:
  1. **Feita e aprovada pelo dono:** alertas, Dashboard e Shift panel.
  2. **Feita:** History, Reports (tela, copiar, CSV e JSON) e ações nos alertas: reconhecer, downtime, recheck, assumir, responsável e etapa, em um ou vários, com confirmação.
  3. **Feita em parte:** Incidents, Systems, Tree, Maps, Relations, On call, Runbooks, Triage rules, Snoozed alerts, Automation runs e Sent notifications são mostrados e têm os seus cadastros na página: sistema, cliente, checklist, mudanças, pessoas, escala, escalonamento, runbook, regra de triagem, revisão, mensagem, junção e divisão de incidente e passagem de turno. Continuam nas janelas: desenho dos mapas e do mapa de sistemas, importar e exportar arquivos, aprovar, executar e diagnosticar passos de runbook, abrir chamado, e o editor de regras de automação.
  4. **Feita:** todas as abas de Settings, com os campos do fork, e o cadastro de monitores e de ações. Um teste compara a página com a janela: opção nova que não aparece na página faz o teste falhar. Só na janela, porque iniciam programa ou dependem de arquivo deste computador: comandos e ações do tipo *Command*, navegador próprio, sons próprios, arquivo de depuração, uso do cofre de senhas do sistema e início com o login.
- **Menu:** *Refresh*, *Recheck all*, *Open DashManage*, *Windows*, *Monitors*, *Settings...* e *Exit*. O submenu *Windows* guarda as janelas cujas páginas o dono ainda não aprovou; Dashboard e Shift panel saíram dele e abrem por *More* na página.
- **Limites:** só neste computador, com o Nagstamon aberto com janela. Bandeja, barra flutuante, sons, avisos e login web dos monitores continuam no aplicativo. Cada janela só sai do menu depois que o dono aprovar a página equivalente. Senhas, chaves e tokens podem ser trocados ou removidos pela página, mas nunca são mostrados. Comandos e programas não são mostrados nem mudados por ela.
- **UX mínima:** primeira entrada do menu; aviso visível quando um monitor ou o Nagstamon não responde.
- **Valor:** um lugar só, no lugar de muitas janelas.
- **Dependências:** B-054, B-060, B-165; a etapa 2 depende de B-018 e B-022.
- **Risco de regressão:** alto, porque a página escreve; ela usa as mesmas funções das janelas e da API local.
- **Aceite:** mostra os mesmos alertas da tabela; nada é dito sem sessão, a outro site ou a outro computador; texto de monitor nunca vira HTML; dado velho é avisado; nenhum comando sai sem confirmação, sem registro ou duas vezes; configuração inválida não grava nada.
- **Testes futuros:** monitores reais, muitos alertas, Firefox e leitor de tela.
- **Evidência:** `Nagstamon/web_panel.py`, `web_pages.py`, `web_forms.py`, `qui/web_panel.py`, `qui/web_settings.py`, `qui/web_monitors.py`, `resources/web/`, `tests/test_web_panel.py`, `test_web_pages.py`, `test_web_forms.py` e `test_web_settings.py`; página conferida no navegador com dados fictícios. A página ainda não mostra cliente, sistema, tags nem CMDB. O Safari pode recusar o cookie `Secure` em HTTP local.
- **Origem:** pedido do dono

## Fase 9A — Governança, modelo e conhecimento locais

### B-121 — Governança de agentes
Fase 9A · P1 · L · PARCIAL
- **Problema:** agentes leem conteúdo não confiável e podem propor ações.
- **Comportamento esperado:** leitura por padrão, escrita governada pelo núcleo, autor identificado e limite de consumo e de laços.
- **Limites:** marcação de ferramenta no MCP não é autorização. O reforço de base (B-018) é da fase 1.
- **UX mínima:** registro do que cada agente fez.
- **Valor:** uso seguro de IA.
- **Dependências:** B-018, B-108.
- **Risco de regressão:** alto.
- **Aceite:** conteúdo hostil em log, documento ou alerta não dispara ação; ferramenta não permitida e replay negados.
- **Testes futuros:** conjunto de conteúdos hostis fictícios.
- **Evidência:** as cinco ferramentas têm esquema e marcação em `nagstamon_mcp.py`; ações vão para `agent_actions.log`.
- **Auditoria de cobertura:** entrega em partes: governança e leitura em 9A, agentes com escrita em 9C.
- **Origem:** T30 · Estudo: RM23

### B-117 — Base de conhecimento local (RAG)
Fase 9A · P2 · L · PROPOSTO
- **Problema:** procedimentos não são consultáveis pelo contexto.
- **Comportamento esperado:** documentos com versão, controle de acesso, origem, validade e curadoria; reindexação e remoção.
- **Limites:** sem ajuste automático de pesos; nova tratativa exige revisão humana.
- **UX mínima:** gestão de documentos.
- **Valor:** conhecimento da equipe acessível.
- **Dependências:** B-120, B-121.
- **Risco de regressão:** alto; vazamento e conteúdo velho.
- **Aceite:** cita documento e versão; sem evidência, declara insuficiência; remoção some do índice.
- **Testes futuros:** conflito de versões, acesso negado e documento removido.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Auditoria de cobertura:** curadoria inclui conflito entre versões, proteção de dados e avaliação das respostas.
- **Origem:** B58, T31 · Estudo: RM24

### B-120 — Modelos locais e provedores externos
Fase 9A · P2 · M · PROPOSTO
- **Problema:** depender de um provedor fere o uso local.
- **Comportamento esperado:** adaptador para modelo local e provedores opcionais, com limites de contexto, custo e tempo.
- **Limites:** nunca trocar de local para nuvem sozinho.
- **UX mínima:** escolha e política de dados em *Settings*.
- **Valor:** liberdade de escolha.
- **Dependências:** B-016, B-017.
- **Risco de regressão:** alto; envio indevido de dados.
- **Aceite:** funciona offline com modelo local; falha não afeta o monitoramento; nuvem só com opt-in.
- **Testes futuros:** adaptadores simulados.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Auditoria de cobertura:** entrega em partes: modelo local em 9A e provedores externos em 9C.
- **Origem:** T29 · Estudo: RM24

## Fase 9B — Assistente e sugestões

### B-116 — Assistente de IA no desktop
Fase 9B · P2 · L · PROPOSTO
- **Problema:** a IA hoje só existe em clientes externos.
- **Comportamento esperado:** painel contextual com fontes citadas.
- **Limites:** desligado por padrão; não executa fora do núcleo.
- **UX mínima:** painel ou diálogo no alerta.
- **Valor:** ajuda sem sair da tela.
- **Dependências:** B-042, B-115, B-120, B-121.
- **Risco de regressão:** alto; dados e confiança.
- **Aceite:** resposta traz evidência; nada sai da máquina sem opt-in.
- **Testes futuros:** modelo simulado, desligado e com falha.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Origem:** B57 · Estudo: RM04, RM11, RM23

### B-118 — Sugestão de tratativa
Fase 9B · P2 · L · PROPOSTO
- **Problema:** o analista precisa montar a resposta do zero.
- **Comportamento esperado:** sugestão com justificativa, evidência, risco, pré-condições e validação.
- **Limites:** diagnóstico separado de ação; aprovação humana sempre.
- **UX mínima:** cartão com fontes.
- **Valor:** resposta mais rápida.
- **Dependências:** B-108, B-116, B-117.
- **Risco de regressão:** alto.
- **Aceite:** sem evidência, pede verificação; instrução hostil em alerta não muda o comportamento.
- **Testes futuros:** casos com injeção e documentos conflitantes.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Origem:** B59 · Estudo: RM04, RM11, RM23

## Fase 9C — Provedores externos e agentes

## Fase 9D — Análise preventiva

### B-119 — Análise preventiva
Fase 9D · P3 · L · PROPOSTO
- **Problema:** a recorrência só é vista depois.
- **Comportamento esperado:** indicar padrões para investigação.
- **Limites:** sem promessa de previsão nem ação autônoma.
- **UX mínima:** lista de sugestões.
- **Valor:** antecipa correções.
- **Dependências:** B-049, B-055.
- **Risco de regressão:** médio; alarme falso.
- **Aceite:** falsos positivos, lacunas e precisão declarados.
- **Testes futuros:** avaliação em histórico separado.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Origem:** B60 · Estudo: RM07, RM18

## Fase 10A — Núcleo headless e API

### B-122 — Execução headless
Fase 10A · P2 · L · IMPLEMENTADO
- **Problema:** coleta e API dependem da interface aberta.
- **Comportamento esperado:** núcleo e coleta sem Qt gráfico, reutilizando snapshots.
- **Limites:** o desktop não passa a depender de servidor.
- **UX mínima:** nenhuma.
- **Valor:** base para serviço e painéis.
- **Dependências:** B-023, B-025, B-048.
- **Risco de regressão:** alto; separa núcleo e interface.
- **Aceite:** inicia sem ambiente gráfico; cada requisição não recarrega monitores.
- **Testes futuros:** ambiente sem Qt gráfico.
- **Evidência:** `headless.py` e `nagstamon_headless.py`; `tests/test_headless.py` roda com o Qt bloqueado. Mesma configuração, filtros e serviços do desktop; uma pasta só aceita um dos dois por vez. Consultar a API não consulta monitores. Monitor que pede senha nova só é relatado. Testado no Windows, com monitores simulados.
- **Origem:** F07 · Estudo: RF06

### B-123 — API REST versionada
Fase 10A · P2 · L · IMPLEMENTADO
- **Problema:** a API atual é mínima e sem contrato publicado.
- **Comportamento esperado:** consulta, ação, saúde, paginação, esquema, limites e política de descontinuação.
- **Limites:** estender a API atual, sem segundo servidor local.
- **UX mínima:** nenhuma.
- **Valor:** integrações estáveis.
- **Dependências:** B-018, B-071.
- **Risco de regressão:** médio; o MCP depende dela.
- **Aceite:** contrato testado; leitura separada de escrita; erro controlado.
- **Testes futuros:** testes de contrato e de versão antiga.
- **Evidência:** `api_contract.py` e `agent_api.py`; contrato em `docs/openapi.json` e em `/v1/openapi.json`; `tests/test_api_contract.py`. Saúde, paginação por cursor, erros com código, limites, token só de leitura e política de descontinuação. O que a versão 1.0 respondia continua igual, e o MCP não mudou.
- **Origem:** T32 · Estudo: RM02

## Fase 10B — Grafana, serviço e contêiner

### B-124 — Grafana
Fase 10B · P2 · M · IMPLEMENTADO
- **Problema:** painéis existentes não mostram a visão consolidada.
- **Comportamento esperado:** JSON de leitura e exemplo de dashboard.
- **Limites:** não amplia a escuta de rede sozinho; Grafana é opcional.
- **UX mínima:** nenhuma.
- **Valor:** reaproveita painéis.
- **Dependências:** B-024, B-123.
- **Risco de regressão:** baixo.
- **Aceite:** mostra atualidade e erro; token só de leitura.
- **Testes futuros:** consulta simulada com dado velho.
- **Evidência:** `/v1/grafana` na API local: uma linha por monitor com estado, atual ou não, idade em segundos, erro, problemas, críticos, avisos e o pior estado, com `schema_version`. Para o Grafana conectar sempre: porta fixa opcional (`agent_api_port`, 0 muda a cada abertura) e token próprio de painel no keyring (`dashboard_token`, mínimo de 32 caracteres), que só lê `/v1` e `/v1/grafana`; ambos na aba *Integrations*. Painel de exemplo em `docs/grafana/nagstamon-dashboard.json` (plugin Infinity), que marca dado velho em vermelho. Testes em `tests/test_agent_api.py` e `tests/test_api_contract.py`. **Não executado:** Grafana real.
- **Auditoria de cobertura:** o painel consome snapshot com versão de esquema.
- **Origem:** F12 · Estudo: RF06, RM19

### B-125 — Serviço Windows e contêiner
Fase 10B · P3 · L · IMPLEMENTADO
- **Problema:** uso contínuo exige sessão aberta.
- **Comportamento esperado:** pacotes opcionais com conta mínima, saúde, logs e atualização.
- **Limites:** o desktop continua autônomo.
- **UX mínima:** nenhuma.
- **Valor:** operação 24x7.
- **Dependências:** B-122, B-022.
- **Risco de regressão:** alto; keyring muda de contexto.
- **Aceite:** reiniciar não perde estado nem repete comando.
- **Testes futuros:** reinício forçado, volume sem permissão e atualização.
- **Evidência:** `tools/windows/headless-task.ps1`: registra `nagstamon_headless.py` como tarefa do Windows da própria conta, desde o início do computador e sem sessão aberta; reinicia até 3 vezes, nunca roda duas vezes, grava `headless.log` na pasta de configuração e `-Remove` desfaz. A senha da conta vai do aviso do Windows ao Windows, e o keyring continua o mesmo. Saúde por `/v1/health` e `heartbeat.json`. Reiniciar sem repetir comando já era garantido pelo B-022 (testes de reinício existentes). Teste de sintaxe e de conteúdo em `tests/test_headless.py`. **Decisões do dono:** tarefa agendada em vez de serviço com `pywin32`; sem contêiner. **Não executado:** registro da tarefa e reinício do computador.
- **Origem:** T33 · Estudo: RF06

### B-154 — Distribuição de eventos em tempo real
Fase 10B · P3 · L · IMPLEMENTADO
- **Problema:** vários consumidores teriam de consultar a API em laço para saber o que mudou.
- **Comportamento esperado:** *Server-Sent Events* ou equivalente, com snapshot inicial e eventos numerados, para o núcleo sem janela e o futuro modo central.
- **Limites:** local e só leitura até o B-126; não abre porta na rede. A consulta comum continua.
- **UX mínima:** nenhuma.
- **Valor:** menos carga e atraso para painéis e clientes.
- **Dependências:** B-069, B-122, B-123.
- **Risco de regressão:** médio; conexões longas ocupam recursos.
- **Aceite:** token e autorização conferidos na abertura e durante a conexão; reconexão retoma do último evento ou pede snapshot novo, sem lacuna silenciosa; heartbeat; limite de conexões, e consumidor lento é desligado sem travar a coleta.
- **Testes futuros:** queda, retomada, evento já descartado, consumidor lento, token revogado e muitos clientes.
- **Evidência:** `Nagstamon/event_stream.py` e `/v1/events` em `agent_api.py`: Server-Sent Events na API local (127.0.0.1, token de leitura ou de ações, conferido na abertura e a cada volta). Snapshot inicial com o número do último evento; eventos numerados `problem.new`, `problem.changed`, `problem.gone` e `source.changed`, só quando algo muda; `Last-Event-ID` retoma, e número descartado ou desconhecido recebe snapshot novo; heartbeat a cada 15 s; até 8 conexões (503 depois); leitor lento é desligado em 10 s pela própria thread, sem travar a coleta; parar a API encerra as conexões. Contrato em `docs/openapi.json`. Testes em `tests/test_event_stream.py` e `tests/test_agent_api.py`. **Não executado:** muitos clientes reais por longo tempo.
- **Nota do benchmark:** a referência reenvia o estado inteiro a cada mudança, sem número de evento. É simples, mas não permite retomada.
- **Origem:** NV31 · Estudo: RM27

## Fase 10C — Centralização e multiusuário

### B-126 — Operação centralizada e multiusuário
Fase 10C · P3 · L · PROPOSTO
- **Problema:** equipes não compartilham estado.
- **Comportamento esperado:** autoridade central com RBAC, isolamento, sessão, auditoria, travas, cópia e restauração.
- **Limites:** opcional; SQLite local nunca é exposto em rede.
- **UX mínima:** indicação clara de modo local ou central.
- **Valor:** colaboração confiável.
- **Dependências:** B-122, B-123, B-049, B-099.
- **Risco de regressão:** alto.
- **Aceite:** concorrência, isolamento e acesso negado demonstrados.
- **Testes futuros:** usuários simultâneos, queda e restauração.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Extensão proposta (benchmark):** NV03, NV29, NV31 e NV33: posse de incidente com controle de concorrência, isolamento por cliente conferido no backend em consultas, streams e exportações, eventos pelo B-154 e acesso pelo B-155.
- **Origem:** T34 · Estudo: RM06

### B-155 — Autenticação e papéis na plataforma
Fase 10C · P3 · L · PROPOSTO
- **Problema:** o modo central precisa saber quem é o operador e o que ele pode ver e fazer.
- **Comportamento esperado:** entrada por OIDC, incluindo Entra ID, com papéis, expiração e revogação de sessão e acesso por cliente.
- **Limites:** diferente do B-078, que autentica o aplicativo nos monitores. Nenhum provedor é obrigatório. O desktop local continua sem login.
- **UX mínima:** entrar, sair e papel atual visível.
- **Valor:** responsabilidade individual e acesso mínimo.
- **Dependências:** B-078, B-126, B-151.
- **Risco de regressão:** médio; só existe no modo central.
- **Aceite:** autorização conferida no backend em consulta, stream, exportação e ação; papel removido vale sem esperar novo login além do prazo definido; tela de parede usa conta só de leitura; troca de provedor demonstrada.
- **Testes futuros:** provedor simulado, sessão vencida, grupo removido, acesso cruzado entre clientes e CSRF.
- **Evidência:** nenhuma implementação localizada na busca por texto de 2026-12-17.
- **Origem:** NV33 · Estudo: RF32, RM27

### B-127 — Status page
Fase 10C · P3 · L · PROPOSTO
- **Problema:** usuários externos não veem o estado dos sistemas.
- **Comportamento esperado:** página com estados e incidentes aprovados.
- **Limites:** separada do estado bruto; não expõe infraestrutura; publicação tem gate próprio.
- **UX mínima:** nenhuma.
- **Valor:** menos contatos repetidos.
- **Dependências:** B-105, B-126.
- **Risco de regressão:** alto; divulgação indevida.
- **Aceite:** só conteúdo aprovado aparece; histórico e acesso controlados.
- **Testes futuros:** tentativa de publicar sem aprovação.
- **Evidência:** nenhuma implementação localizada na inspeção por leitura.
- **Origem:** B39 · Estudo: RM09, RM11

## Fase 11A — Diagnóstico e decisão visual

### B-167 — Diagnóstico e decisão visual do DashManage
Fase 11A · P2 · M · IMPLEMENTADO
- **Problema:** o dono aprovou as funções da página, mas não o visual, e a base tecnológica ainda não foi escolhida.
- **Comportamento esperado:** fases 0 e 1 do pedido: diagnóstico de uso e de arquitetura, capturas e medições da página atual (carga, latência, CPU, memória), conferência das divergências listadas na especificação e comparação das propostas A, B e C pela matriz de pesos do pedido.
- **Limites:** não altera arquivos do produto; nada de React instalado; segurança, integridade, uso offline e funções atuais eliminam proposta, não somam pontos.
- **UX mínima:** três propostas mostradas com dados fictícios antes de qualquer código.
- **Valor:** decisão com evidência, e não por gosto.
- **Dependências:** B-166.
- **Risco de regressão:** nenhum.
- **Aceite:** recomendação com matriz preenchida, orçamentos de desempenho, critérios de homologação e a D48 pronta para o dono aceitar ou recusar.
- **Testes futuros:** repetir as medições nas mesmas condições na homologação.
- **Evidência:** medições, matriz, escolha do dono e critérios de homologação na [especificação](DASHMANAGE-UI.md#resultado-do-11a-2026-12-22). Não medidos: custo do vidro na placa de vídeo, uso prolongado, leitor de tela e monitores reais.
- **Origem:** pedido do dono em 2026-12-21, fases 0 e 1 da [especificação](DASHMANAGE-UI.md)

## Fase 11B — Base do frontend e Design System

### B-168 — Base do frontend e Design System
Fase 11B · P2 · L · IMPLEMENTADO
- **Problema:** a página atual é HTML, CSS e JavaScript simples, sem componentes nem temas.
- **Comportamento esperado:** estrutura React, TypeScript e Vite com Tailwind e shadcn/ui; tokens semânticos; temas Operational Dark e Soft Light no início; superfícies sólida, fosca e de vidro seletivo; componentes essenciais; arquivos prontos servidos pelo Nagstamon.
- **Limites:** Node.js só para desenvolver; nada da internet; só as dependências usadas; a política de conteúdo não é afrouxada; a página atual continua sendo a padrão.
- **UX mínima:** densidade, tema e redução de efeitos ajustáveis.
- **Valor:** uma base visual única e fácil de manter.
- **Dependências:** B-167 e D48 aceita.
- **Risco de regressão:** médio: cadeia de dependências nova e mudança no servidor da página.
- **Aceite:** os arquivos gerados abrem pelo servidor Python real, sem internet e sem erro de política de conteúdo; quem roda pelo código-fonte não precisa de Node.js; licenças e falhas conhecidas auditadas no CI; os arquivos gerados correspondem ao código.
- **Testes futuros:** contraste sobre a superfície real, redução de movimento, build repetível e auditoria do npm.
- **Evidência:** `web/` (código e regras em `web/README.md`), `Nagstamon/resources/web/` (arquivos gerados), `FILES` em `web_panel.py`, `tests/test_web_page.py`, `web/test/` e o trabalho `web` do `fork-ci`. A amostra com dados fictícios deu lugar à página do B-169. As preferências valem só enquanto a página está aberta, até o B-170. Conferida no Chromium do aplicativo; faltam Firefox, leitor de tela e a aprovação do dono.
- **Origem:** pedido do dono em 2026-12-21, fase 2; seções 8 a 11, 19, 20 e 22 da [especificação](DASHMANAGE-UI.md)

## Fase 11C — Página piloto de Alertas

### B-169 — Página piloto de Alertas
Fase 11C · P2 · L · IMPLEMENTADO
- **Problema:** a lista atual é uma tabela longa, e o detalhe abre por cima dela.
- **Comportamento esperado:** resumo, filtros, tabela com agrupamento, colunas e densidade ajustáveis, painel ao lado com o detalhe, busca por comando com alternativa por clique, teclado e estado da comunicação e de cada fonte.
- **Limites:** só a página de Alertas; as mesmas ações, confirmações e recusas de hoje; nenhum estado, métrica ou relação inventados; a página atual continua disponível para comparar e voltar.
- **UX mínima:** atualização não rouba foco nem seleção e não move a linha em uso; pausa da tela com aviso e contagem do que chegou.
- **Valor:** triagem mais rápida e com menos esforço.
- **Dependências:** B-168; funciona com a consulta periódica atual, sem esperar o B-170.
- **Risco de regressão:** alto: é a tela por onde se age no monitor.
- **Aceite:** tudo o que a página de Alertas atual faz continua possível; severidade identificável sem cor; dado velho ou fonte fora do ar nunca parece normal; 10 mil alertas fictícios utilizáveis por teclado.
- **Testes futuros:** 100, 1.000 e 10.000 registros, rajadas, filtro e seleção durante a atualização, texto malicioso, zoom e leitor de tela.
- **Evidência:** `web/src/app.tsx`, `model.ts`, `feed.ts`, `commands.ts` e `components/`; testes em `web/test/` e `tests/test_web_page.py`. Desde o B-172 é a única página de alertas do DashManage. Conferida no Chromium do aplicativo, pelo servidor real, com 42 e 10.002 alertas fictícios: teclado, seleção, filtros, grupos, pausa, mudança durante o uso, ação enviada e recusada, texto malicioso, tema claro, tela estreita e queda do Nagstamon. Faltam leitor de tela, zoom, Firefox, 60 minutos aberta e uso com monitor real (B-171). Largura de coluna não é ajustável; quais colunas aparecem, sim.
- **Origem:** pedido do dono em 2026-12-21, fase 3; seções 5 a 7, 12 a 14, 18, 20 e 25 da [especificação](DASHMANAGE-UI.md)

### B-170 — Atualização em tempo real e preferências do DashManage
Fase 11C · P2 · M · IMPLEMENTADO
- **Problema:** a página pergunta tudo de novo a cada 5 segundos, e o que o navegador guardasse se perderia, porque a porta muda a cada abertura.
- **Comportamento esperado:** eventos do servidor para a página, com identificador, sinal de vida, volta ao ponto perdido e cópia completa quando não der; preferências visuais guardadas pelo Nagstamon, com botão de restaurar.
- **Limites:** muda o servidor da página, então exige autorização própria; mantém sessão, `Origin` e limites; sem segredo nem dado de monitor nas preferências; chaves novas na configuração, nenhuma renomeada.
- **UX mínima:** conectado, reconectando, desconectado e dado velho são estados diferentes, separados da saúde das fontes.
- **Valor:** mudança visível em menos tempo e com menos trabalho repetido.
- **Dependências:** B-167; B-123 como referência, pois a API local já envia eventos.
- **Risco de regressão:** médio: conexões longas prendem uma thread cada.
- **Aceite:** nenhuma mudança perdida nem duplicada após queda, suspensão do computador ou reinício do Nagstamon; sem conexão nova, a página volta à consulta periódica e avisa.
- **Testes futuros:** queda, ordem trocada, aba escondida, várias abas e cliente lento.
- **Evidência:** `Nagstamon/web_events.py` e `/api/stream` em `web_panel.py`: cópia completa na abertura, depois só as diferenças, com identificador que muda a cada início do Nagstamon, sinal de vida a cada 10 segundos, até 4 fluxos e fim junto com a sessão. `Nagstamon/web_view.py` e `/api/view`: aparência, colunas, ordem e grupo em `dashmanage_view`, só valores de uma lista fixa; busca, filtros e monitor não são guardados, para ninguém começar com alertas escondidos. Na página, `web/src/stream.ts`, `feed.ts` e `view.ts`. Testes: `tests/test_web_events.py` (inclui 300 rodadas de mudanças ao acaso com 4 leitores que somem e voltam, cliente que não lê e limite de fluxos), `web/test/feed.test.ts` e `stream.test.ts`. Só horários mudando são enviados juntos, a cada 30 segundos. Falta conferir a suspensão real do computador (B-171).
- **Origem:** pedido do dono em 2026-12-21, seções 4, 15 e 23 da [especificação](DASHMANAGE-UI.md)

## Fase 11D — Homologação do visual novo

### B-171 — Homologação do visual novo
Fase 11D · P2 · M · PARCIAL
- **Problema:** bonito não prova que serve ao plantão.
- **Comportamento esperado:** comparar a página atual e a nova nas mesmas condições: tempo para achar um incidente, passos até o detalhe, erros, legibilidade, acessibilidade, consumo e uso sem internet; evidência das dez heurísticas nas jornadas principais.
- **Limites:** teste curto nunca é relatado como longo; sem ganho de desempenho declarado sem medição comparável.
- **UX mínima:** roteiro curto para o dono.
- **Valor:** troca só com prova.
- **Dependências:** B-169.
- **Risco de regressão:** baixo.
- **Aceite:** critérios do B-167 atendidos; WCAG 2.2 AA conferida; 60 minutos de operação sem crescimento de memória; teste de 8 a 12 horas feito ou registrado como não feito; dono aprova ou volta à página atual.
- **Testes futuros:** o próprio item; ferramenta de teste no navegador a decidir, por ser dependência nova.
- **Evidência:** relatório em [DASHMANAGE-UI.md](DASHMANAGE-UI.md): comparação com a página anterior, metas, acessibilidade, quatro falhas corrigidas e roteiro do dono. Faltam plantão real, Firefox, leitor de tela, suspensão e 8 a 12 horas (não feito). O dono aprovou ficar só com o visual novo em 2026-12-22, antes dessas conferências. Em 2027-01-01 relatou cerca de uma semana de uso da versão, por ele e pelo time, sem falhas apontadas; o roteiro ainda não foi respondido.
- **Origem:** pedido do dono em 2026-12-21, fase 4; seções 21, 24 e 25 da [especificação](DASHMANAGE-UI.md)

## Fase 11E — Expansão e janela

### B-172 — Expansão do visual novo às demais páginas
Fase 11E · P3 · L · IMPLEMENTADO
- **Problema:** duas aparências na mesma central confundem.
- **Comportamento esperado:** levar o Design System a Dashboard, turno, incidentes, relatórios, sistemas, plantão, runbooks, Settings e cadastros; gráficos e mapas interativos onde já houver dados; temas Night Shift e High Contrast; retirar a página antiga ao final.
- **Limites:** uma página por vez era a proposta; em 2026-12-22 o dono pediu todas juntas; painéis arrastáveis só se fizerem falta; nenhuma relação ou métrica inventada; toda informação de gráfico e mapa também em texto ou tabela.
- **UX mínima:** Settings com busca.
- **Valor:** uma aparência só em toda a central.
- **Dependências:** B-171 aprovado; B-094 e B-148 para mapas.
- **Risco de regressão:** alto: são muitos formulários que gravam.
- **Aceite:** cada página faz tudo o que a atual faz, com os mesmos testes de recusa; a antiga só sai depois da aprovação.
- **Testes futuros:** os de `tests/test_web_*.py` em cada página trocada.
- **Evidência:** as 20 páginas em `web/src/`, conferidas item por item com a anterior, em [DASHMANAGE-UI.md](DASHMANAGE-UI.md). Desenho de sistemas e de mapas importados, árvore que abre e fecha, gráfico por dia e temas Night Shift e High Contrast feitos em 2026-12-22 (`tests/test_web_pages.py`, `tests/test_dashboard.py`, `web/test/drawing.test.ts`). A página anterior foi retirada no mesmo dia, por decisão do dono; a última versão com ela é o commit `0c90e9fc`.
- **Origem:** pedido do dono em 2026-12-21, fase 5; seções 10, 16 e 17 da [especificação](DASHMANAGE-UI.md)

### B-173 — Mesma visão na janela do Nagstamon
Fase 11E · P3 · L · PROPOSTO
- **Problema:** a janela em Qt e a página teriam aparências diferentes, e cada mudança seria feita duas vezes.
- **Comportamento esperado:** mostrar a página nova dentro da janela pelo Qt WebEngine, que já é dependência; barra flutuante, menu e ícone continuam em Qt, com as mesmas cores e ícones.
- **Limites:** opção desligada por padrão; a janela atual continua como reserva; sem Electron; bandeja e avisos continuam do sistema.
- **UX mínima:** abrir ao passar o mouse, tamanho, atalhos e menu do botão direito como hoje.
- **Valor:** uma tela só para manter.
- **Dependências:** B-171 aprovado; D2.
- **Risco de regressão:** alto: é a tela principal do aplicativo.
- **Aceite:** memória e tempo de abertura medidos e aceitos pelo dono; se o navegador embutido falhar, a janela atual aparece e nenhum alerta some.
- **Testes futuros:** falha do WebEngine, vários monitores de vídeo, escala e modo flutuante.
- **Evidência:** `Nagstamon/qui/dialogs/weblogin.py` já usa o WebEngine no login web.
- **Origem:** pergunta do dono em 2026-12-21; não faz parte do pedido de interface

## Fase BR-A — Liberação do nome

### B-014 — Liberação jurídica da marca
Fase BR-A · P2 · L · BLOQUEADO
- **Problema:** o nome foi escolhido, mas a liberação jurídica é inconclusiva.
- **Comportamento esperado:** cumprir as condições de [MARCA.md](MARCA.md#condições-para-liberar-fase-br) antes de qualquer adoção pública.
- **Limites:** fora do escopo: trocar nomes antes da liberação; perder o crédito ao Nagstamon.
- **UX mínima:** nenhuma.
- **Valor:** identidade própria com risco jurídico conhecido.
- **Dependências:** validação especializada e aprovação do dono. Nenhum item P0 depende deste.
- **Risco de regressão:** nenhum, pois não altera o aplicativo.
- **Aceite:** parecer especializado registrado, domínios e namespaces verificados, e decisão do dono em [DECISOES.md](DECISOES.md).
- **Testes futuros:** não se aplica.
- **Evidência:** decisão [D12](DECISOES.md). Em 2026-12-22, a pedido do dono: verificação técnica de domínios e namespaces e [roteiro para o especialista](MARCA.md#roteiro-da-liberação-b-014). O endereço será um subdomínio da Viva Impulso ([D50](DECISOES.md)). Faltam a pesquisa em bases oficiais, o parecer e a decisão.
- **Complemento do catálogo:** este item cobre só a liberação: INPI, USPTO, EUIPO, WIPO e TMview, classes 9 e 42, variantes, domínios por RDAP e namespaces, com avaliação especializada. Sem registro ou compra nesta etapa. A migração técnica passou para B-129, e a comunicação, para B-130.
- **Origem:** BR02

## Fase BR-B — Diretrizes e plano de migração

### B-128 — Plano visual e verbal da marca
Fase BR-B · P2 · M · BLOQUEADO
- **Problema:** a identidade está só descrita.
- **Comportamento esperado:** diretrizes de símbolo, paleta, voz e acessibilidade.
- **Limites:** sem logotipo nem tema nesta etapa; cores de alerta mantêm o significado.
- **UX mínima:** nenhuma.
- **Valor:** marca coerente.
- **Dependências:** B-014.
- **Risco de regressão:** baixo.
- **Aceite:** contraste conferido e aprovação do dono.
- **Testes futuros:** revisão de acessibilidade.
- **Evidência:** [diretrizes propostas](MARCA.md#diretrizes-visuais-e-verbais-b-128-proposta), com contraste calculado, em 2026-12-22. Falta a aprovação do dono; adoção bloqueada até o B-014.
- **Origem:** BR03

### B-129 — Migração técnica do nome
Fase BR-B · P2 · L · BLOQUEADO
- **Problema:** o nome atual está em interface, pacote, imports, MCP, API, pastas, keyring, instalador e workflows.
- **Comportamento esperado:** inventário e troca gradual, com apelidos, cópia, migração e retorno.
- **Limites:** sem substituição global de texto; crédito ao oficial mantido.
- **UX mínima:** nenhuma.
- **Valor:** renomear sem quebrar usuários.
- **Dependências:** B-014, B-030, B-047.
- **Risco de regressão:** alto; perda de perfil e senhas.
- **Aceite:** perfil antigo abre na versão nova e volta à anterior.
- **Testes futuros:** atualização e retorno com perfil descartável.
- **Evidência:** [inventário e plano](MARCA.md#plano-de-migração-do-nome-b-129-só-plano) escritos em 2026-12-22. Nenhum nome foi trocado; a execução depende do B-014 e do B-030.
- **Auditoria de cobertura:** plano em BR-B; execução só em BR-C, após parecer e autorização.
- **Origem:** BR04

## Fase BR-C — Migração técnica e publicação

### B-130 — Repositório e comunicação da marca
Fase BR-C · P2 · M · BLOQUEADO
- **Problema:** links, releases e canais usam o nome atual.
- **Comportamento esperado:** plano de renomeação, changelog, documentação e aviso à comunidade.
- **Limites:** preservar histórico, créditos e GPL; não sugerir endosso do oficial.
- **UX mínima:** nenhuma.
- **Valor:** transição clara.
- **Dependências:** B-014, B-129.
- **Risco de regressão:** médio; links quebrados.
- **Aceite:** redirecionamentos e atualização validados antes.
- **Testes futuros:** lista de links e canais conferida.
- **Evidência:** [plano](MARCA.md#plano-do-repositório-e-da-comunicação-b-130-só-plano) escrito em 2026-12-22. Nada foi renomeado nem anunciado.
- **Origem:** BR05

## Transversal

### B-047 — Preservação dos recursos atuais
Transversal · P1 · M · JÁ EXISTENTE
- **Problema:** a evolução pode quebrar o que já é usado.
- **Comportamento esperado:** ocorrências, colunas, ordenação, variáveis, downtime, scripts, Telegram, MCP, temas e perfis continuam funcionando.
- **Limites:** não congela melhorias aprovadas.
- **UX mínima:** nenhuma.
- **Valor:** confiança para atualizar.
- **Dependências:** B-131.
- **Risco de regressão:** alto se não houver cobertura.
- **Aceite:** cada recurso tem teste de regressão ou roteiro registrado.
- **Testes futuros:** suíte atual mais um perfil antigo.
- **Evidência:** recursos e testes listados em [ARQUITETURA.md](ARQUITETURA.md#capacidades-confirmadas); execução pendente em B-131.
- **Origem:** T35 · Estudo: RF33

### B-132 — Contrato e governança por conector
Transversal · P1 · M · IMPLEMENTADO
- **Problema:** capacidades e limites dos conectores não estão num contrato único.
- **Comportamento esperado:** documento por conector com leitura, escrita, versões, permissões, dados coletados e retenção.
- **Limites:** nenhuma alegação de conformidade sem evidência; separar produto local, central opcional e serviços de terceiros.
- **UX mínima:** nenhuma.
- **Valor:** adoção corporativa consciente.
- **Dependências:** nenhuma.
- **Risco de regressão:** nenhum.
- **Aceite:** todo conector suportado tem contrato revisado.
- **Testes futuros:** conferência do contrato contra o código.
- **Evidência:** [CONECTORES.md](CONECTORES.md), conferido contra o código por `tests/test_connector_contracts.py`. Falta a revisão do dono.
- **Auditoria de cobertura:** registrar também minimização, rollback e compatibilidade; telemetria, se um dia proposta, só com opt-in.
- **Origem:** T36 · Estudo: RM26
