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

## D12 — Nome planejado: MEERONANCE (2026-12-13)
- **Contexto:** o dono quer identidade própria para a evolução do fork.
- **Decisão:** o nome escolhido é MEERONANCE. A liberação jurídica é inconclusiva, então a adoção pública está bloqueada até concluir a fase BR.
- **Consequência:** aplicativo, pacote, repositório e README continuam com o nome atual. Regras em [MARCA.md](MARCA.md).

## D13 — Evolução local-first, por fases, sem reescrever a interface (2026-12-13)
- **Contexto:** a visão cresceu de monitor de status para inteligência operacional.
- **Decisão:** manter o desktop e separar responsabilidades aos poucos. Serviços externos são sempre opcionais, e IA não executa nada sem supervisão. Diretrizes em [ARQUITETURA.md](ARQUITETURA.md#diretrizes-permanentes).
- **Consequência:** o uso local continua sem nuvem, conta externa ou assinatura.

## D14 — Planejamento separado da autorização (2026-12-13)
- **Contexto:** planos e prompts anteriores citavam a execução das fases 0 (testes), 1A (logs) e 1B (TLS). Nenhum documento do repositório registrava essas fases.
- **Decisão:** toda autorização anterior de implementação foi substituída. Roadmap e backlog só descrevem; cada execução exige aprovação expressa, com escopo.
- **Consequência:** nenhuma fase está autorizada. Os IDs `B-nnn` não mudam com fase nem prioridade, para manter a rastreabilidade.

## D15 — Controles novos sem quebrar o que já funciona (2026-12-14)
- **Contexto:** o pacote 1C reforça acesso, segredos e scripts, e clientes MCP, ações e automações existentes precisam continuar funcionando.
- **Decisão:** o que restringe escolhas do usuário é opcional e vem no comportamento antigo (acesso dos agentes, usuários do Telegram, `allowed_paths`, `minimal_environment`). O que só afeta dados externos vale sempre: texto de alerta nunca é comando, pedido repetido nunca é executado. As ações do usuário continuam no shell, porque muitas dependem dele.
- **Consequência:** quem quer o máximo de restrição precisa ligar as opções. Tornar algum padrão mais restrito é decisão do dono.

## D16 — Canal de segurança: relato privado do GitHub (2026-12-14)
- **Contexto:** o `SECURITY.md` herdado apontava só para o projeto oficial, que não responde pelo código do fork.
- **Decisão:** falhas do fork são relatadas pelo formulário privado do GitHub. O contato oficial continua indicado para falhas que também existam lá.
- **Consequência:** nenhum e-mail do dono é exposto, mas quem relata precisa de conta no GitHub. O recurso precisa estar ativado no repositório.

## D17 — Escalada para CRITICAL durante o downtime automático (2026-12-14)
- **Contexto:** a regra noturna põe em downtime um serviço em `WARNING`. Se ele vira `CRITICAL`, o Nagios continua sem notificar até o fim da janela.
- **Decisão:** o aplicativo destaca e notifica o crítico, sem mudar nada no monitor. Vale só para a regra noturna; crítico coberto por GMUD ativa continua silenciado, porque é esperado na mudança.
- **Alternativas recusadas:** cancelar o downtime no Nagios, que enviaria um comando novo à produção; manter o silêncio.
- **Consequência:** o aviso depende do aplicativo aberto. Fuso e horário de verão seguem o relógio local, e falha antes do envio é repetida até 3 vezes por janela.

## D18 — Redirecionamentos e espera entre coletas (2026-12-14)
- **Contexto:** um redirecionamento podia reenviar usuário, senha ou comando a outro servidor, e um monitor fora do ar era consultado no mesmo ritmo de um saudável.
- **Decisão:** redirecionamento só é seguido no mesmo nome de servidor e sem perder a criptografia. Exceções: login web, ECP e Kerberos, desde que nada seja enviado no corpo, e a consulta pública de versão. Em falha, a espera dobra até 5 minutos.
- **Alternativas recusadas:** seguir qualquer redirecionamento; recusar todos, o que quebraria o login único; teto maior, que atrasaria a percepção da volta do monitor.
- **Consequência:** quem usa um endereço que redireciona para outro nome precisa configurar o final. Um monitor que volta pode levar até 5 minutos para aparecer, ou menos com *Refresh*.

## D19 — Fim do processo e prazo de saída (2026-12-14)
- **Contexto:** a saída esperava 3 segundos por monitor, um de cada vez, e `os._exit` às vezes travava no Windows com threads esperando a rede.
- **Decisão:** um prazo único de 3 segundos para tudo. No fim, o processo é terminado pelo sistema (`TerminateProcess` no Windows, `os._exit` nos outros), depois de gravar configuração e logs.
- **Alternativas recusadas:** esperar cada thread, que acumula tempo; forçar o fim de threads em Python, que pode travar o processo inteiro.
- **Consequência:** o que ainda estiver preso no fim do prazo é abandonado. Um script em execução continua sozinho, sem o resultado no log.

## D20 — Comando sem resposta, heartbeat e watchdog (2026-12-14)
- **Contexto:** pacote 2D. Uma resposta perdida não diz se o monitor executou o comando, e não havia sinal externo de vida nem detecção de coleta parada.
- **Decisão, escolhida pelo dono:**
  - **Comando sem resposta:** nada é reenviado. A coleta seguinte confere o efeito e registra o resultado; repetir fica com o usuário.
  - **Heartbeat:** um arquivo `heartbeat.json` na pasta de configuração, desligado por padrão, sem porta aberta.
  - **Watchdog:** avisa e recria a coleta, no máximo 3 vezes com espera crescente; depois só avisa.
- **Alternativas recusadas:** rota HTTP na API dos agentes, que só existe com ela ligada; botão *Verificar*, que traria mais interface; watchdog que só avisa.
- **Consequência:** a lista de comandos sem resposta vive só na memória. A thread presa não é interrompida, só abandonada.

## D21 — Downtime no Zabbix por problema (2026-12-15)
- **Contexto:** o downtime de um serviço criava uma manutenção do host, limitada por uma tag que nenhum problema tem. O Zabbix não silenciava nada, e o fork mostrava o host inteiro em downtime.
- **Decisão, escolhida pelo dono:** suprimir só o problema (`event.acknowledge`, ação 32) até a hora de fim.
- **Alternativas recusadas:** manutenção do host inteiro, que silenciaria alertas não escolhidos; criar tags nos triggers.
- **Consequência:** exige Zabbix 6.2 e não permite início futuro; nos dois casos o pedido é recusado sem enviar nada. Se o problema se resolver e voltar, o novo evento não está suprimido.

## D22 — CI, dependências e promoção (2026-12-15)
- **Contexto:** o CI herdado usa `unittest`, que não coleta os testes do fork, e publica imagens no registro do projeto oficial. A maioria das dependências não tinha versão fixada.
- **Decisão, ferramentas escolhidas pelo dono:**
  - **CI próprio:** um workflow separado, só com leitura e com as ações fixadas por commit. Os herdados de build foram removidos (D23).
  - **Dependências:** versões testadas em `windows-lock.txt`, `pip-audit` só no CI e Dependabot mensal.
  - **Promoção:** o trabalho sai de uma branch `feature/` ou `fix/` e chega à branch padrão por PR, com os jobs `test` e `audit` aprovados e revisão do dono. Código de terceiros nunca roda com permissão de escrita; nada é promovido sozinho.
- **Alternativas recusadas:** adaptar os workflows oficiais; só `pip check`, que não vê falhas de segurança.
- **Consequência:** uma falha nova numa dependência deixa o CI vermelho mesmo sem mudança de código. As ações do GitHub são atualizadas à mão.

## D23 — Compilação por último, sem instaladores no fork (2026-12-15)
- **Contexto:** enquanto o código muda, cada executável fica velho logo, e não há assinatura digital.
- **Decisão do dono:** testar tudo pelo código-fonte e compilar só no fim. Tudo o que se refere a instaladores sai do repositório.
- **Alternativas recusadas:** manter os scripts sem uso; gerar builds intermediários.
- **Consequência:** para compilar, recuperar os arquivos do commit `5a3996df` ou do oficial. Merges do oficial vão acusar conflito nesses arquivos; a resolução é mantê-los removidos. `build/requirements` fica, porque lista as dependências de execução.

## D24 — Pesquisa, filtros numéricos e comentários (2026-12-16)
- **Contexto:** pacote 4A. Não havia busca nem comparação numérica, e os comentários só eram lidos no monitor.
- **Decisão, escolhida pelo dono:**
  - **Pesquisa:** campo fixo na barra superior; muda só a tabela, nunca contadores ou notificações.
  - **Filtros numéricos:** em *Settings → Filters*, com o mesmo alcance dos filtros atuais.
  - **Comentários:** coluna opcional, desligada por padrão, e janela sob demanda.
- **Alternativas recusadas:** pesquisa só após Ctrl+F; condições escritas no campo de pesquisa; só a janela, sem coluna.
- **Consequência:** a coluna ligada custa consultas a mais por coleta. "Menos de N tentativas" esconde também serviços com máximo menor que N; o guia do usuário avisa.

## D25 — Marcas locais, visões salvas e atalhos (2026-12-16)
- **Contexto:** pacote 4B. Não havia como silenciar sem agir no monitor, nem guardar filtros e arranjos da janela.
- **Decisão, escolhida pelo dono:**
  - **Snooze:** oculta e silencia, com contagem sempre visível na barra superior.
  - **Detalhes:** painel lateral opcional, sem janela extra.
- **Decisão técnica:**
  - **Marcas de alerta** (snooze e fixação) ficam em `alert_marks.json`, na pasta de configuração, pela identidade monitor, host e serviço. Arquivo ilegível nunca oculta alerta.
  - **Favoritos, workspaces e atalhos** ficam em `nagstamon.conf`, em chaves novas. Só entram chaves de uma lista fixa, sem credenciais nem conexões.
  - **Estado atual é o workspace ativo:** ele só é gravado ao sair dele, e o perfil antigo vira *Default*.
- **Alternativas recusadas:** só silenciar, com o alerta ainda na tabela; diálogo de detalhes separado.
- **Consequência:** o snooze também tira o alerta do Telegram e dos agentes de IA, que leem a mesma lista. Coleta que falha não encerra snooze. Ctrl+Alt é recusado nos atalhos, porque teclados brasileiros o usam como AltGr.

## D26 — Histórico local de alertas (2026-12-16)
- **Contexto:** pacote 5A. Só a contagem de ocorrências recentes era guardada.
- **Decisão, escolhida pelo dono:**
  - **Histórico:** ligado por padrão, só no perfil local, com opção de desligar e apagar.
  - **Retenção:** 90 dias por padrão, ajustável em *Settings*, com limite de tamanho.
  - **Mensagem alterada no mesmo estado:** registrada e marcada, sem notificar; notificar é opção desligada por padrão. Mudança só de números não conta.
- **Decisão técnica:**
  - **Banco próprio** (`alert_history.sqlite3`), separado do `alert_occurrences.sqlite3`, que não muda de formato.
  - **Comparação em memória, gravação em outra thread:** a coleta não espera o disco. Se a gravação falhar, a próxima coleta compara com o que está gravado.
  - **Só coleta bem-sucedida é comparada:** fonte fora do ar não resolve alerta. O intervalo sem observação aparece na timeline.
  - **Limites:** 200 MB, 4000 caracteres por mensagem e 50 revisões por incidente. Alerta ainda presente nunca é apagado pela limpeza.
- **Alternativas recusadas:** ampliar o banco de ocorrências; notificar toda mudança de mensagem.
- **Consequência:** um alerta que deixa de vir na coleta aparece como "Recovered or not reported anymore", porque a fonte não diz qual dos dois ocorreu. Pasta de configuração em rede fica sem histórico.

## D27 — Recorrência, prioridade, SLA e relatórios (2026-12-16)
- **Contexto:** pacotes 5B e 5C. O histórico do 5A guardava eventos, mas não quando os monitores foram observados.
- **Decisão, escolhida pelo dono:**
  - **Prioridade:** matriz fixa de impacto (regras por monitor, host e serviço; médio sem regra) e urgência (severidade).
  - **SLA:** sem prazos de fábrica. Cada prioridade conta 24x7 ou no horário de atendimento, que é um só para todas.
  - **Turno:** início e fim livres, com atalhos, sem cadastro de turnos.
- **Decisão técnica:**
  - **Caso:** é a unidade dos relatórios e do SLA. Um incidente vira vários casos quando o monitor relata um problema novo de mesmo nome.
  - **Tempo observado:** lacuna é o intervalo maior que 10 minutos ou que 2,5 coletas. O que aconteceu numa lacuna fica fora de médias e aparece como desconhecido no SLA. A limpeza do histórico também apaga a cobertura do período removido.
  - **SLA sem dado completo:** início desconhecido é marcado com `~`; resultado só é "cumprido" se houver certeza.
  - **Disponibilidade:** indisponível é DOWN, UNREACHABLE, DISASTER, CRITICAL ou HIGH. Downtime e UNKNOWN saem da conta.
  - **PDF:** gerado pelo Qt, sem dependência nova.
- **Alternativas recusadas:** regra que dá o P direto; prazos de exemplo já ligados; só 24x7; turnos cadastrados.
- **Consequência:** relatórios antigos usam as regras de hoje e o pior estado do alerta, enquanto a coluna usa o estado atual. Prioridade e SLA não geram notificação.

## D28 — Dashboard e heatmap (2026-12-16)
- **Contexto:** pacote 5D. Os indicadores estavam espalhados entre a tabela e os relatórios.
- **Decisão, escolhida pelo dono:**
  - **Atualização:** alertas ativos a cada coleta; histórico a cada 5 minutos e em *Refresh*.
  - **Clique:** lista dentro do dashboard, sem mexer na tabela principal.
  - **Heatmap:** alertas novos e reconhecimentos.
- **Decisão técnica:**
  - **Janela não modal:** fica aberta ao lado das outras e não conta como diálogo, para não impedir o popup de alertas.
  - **Fonte:** os ativos são as linhas da tabela, sem o efeito da pesquisa; snooze e filtros valem. Monitor sem nenhum dado válido mostra `?`, não zero.
  - **Períodos:** semanas inteiras, para cada dia da semana pesar igual.
- **Alternativas recusadas:** atualizar só ao clicar; filtrar a tabela principal; métrica de tempo em alerta.
- **Consequência:** monitor oculto por um workspace continua contado, como já ocorre na barra de estado.

## D29 — Token e problemas do Zabbix, arquivos de estado e simulação (2026-12-16)
- **Contexto:** o dono pediu de 4 a 6 atividades em sequência, ausente. As escolhas abaixo são conservadoras, feitas sem consulta, e podem ser revistas por ele.
- **Decisão técnica:**
  - **Token:** é *Authentication: Bearer*, sem adivinhar pelo formato. Token recusado não é enviado de novo até ser trocado ou passar o prazo de nova tentativa.
  - **Vários problemas da mesma trigger:** continua uma linha por trigger. Ela mostra o mais novo ainda não reconhecido e diz quantos outros há; reconhecer um revela o próximo.
  - **Trigger sem evento:** usa a severidade da própria trigger, e não mais DISASTER.
  - **Arquivos:** usam a mesma comparação do histórico, mas não dependem dele. Vão todos os alertas, com marca nos ocultos por filtro. Evento que não pôde ser gravado espera; número faltando em `cursor` significa perda.
  - **Simulação:** o `dry_run` geral prevalece, e uma regra não consegue desligá-lo.
- **Alternativas recusadas:** uma linha por problema no conector Zabbix, que mudaria a quantidade de alertas e já existe no problem based; mostrar "não classificado" sem perguntar.
- **Consequência:** o conector Zabbix faz uma consulta a mais a cada 200 triggers e uma a menos por coleta, a dos suprimidos.

## D30 — Execução governada e alertas instáveis (2026-12-16)
- **Contexto:** o dono pediu mais 5 ou 6 atividades já definidas que não dependessem dele. As escolhas abaixo são conservadoras, feitas sem consulta, e podem ser revistas por ele.
- **Decisão técnica:**
  - **Nada muda sozinho:** validação, recheck, pausa, limites por alvo e marca de instável são opcionais. Só o registro das execuções é automático, porque não altera o que é executado.
  - **Banco próprio:** `automation_runs.sqlite3` é separado do histórico de alertas, para um poder ser apagado sem o outro. Sem disco, os scripts continuam e a pausa vale só em memória.
  - **Recuperação:** conta apenas coleta iniciada depois do fim do script. Monitor sem resposta é "não verificável", e não falha nem êxito.
  - **Pausa:** alerta não recuperado conta como falha. Passado o prazo, uma tentativa; se falhar, pausa de novo.
  - **Transição durante a pausa:** não é executada depois; fica no `automation.log` como `paused`.
  - **Instável:** texto na mensagem, e não ícone, para não ser confundido com o flapping do monitor. A marca sai quando resta metade das mudanças. Mudança vista depois de lacuna não conta. Nada é gravado: após reiniciar, observa de novo.
- **Alternativas recusadas:** ligar a pausa por padrão, que pararia regras em uso; filtrar ou silenciar alertas instáveis; estimar tempo economizado.
- **Consequência:** scripts iniciados por regra seguem sem aprovação humana; isso é o B-108, do pacote 8A.

## D31 — Entregas, responsável e passagem de turno (2026-12-16)
- **Contexto:** o dono pediu as próximas atividades já definidas que não dependessem dele. As escolhas abaixo são conservadoras, feitas sem consulta, e podem ser revistas por ele.
- **Decisão técnica:**
  - **Uma fila para todos os canais:** `deliveries.sqlite3`, com uma thread por canal. A coleta nunca espera. Comando para monitor não passa por ela. Sem disco, envia e avisa que a pendência se perde ao fechar.
  - **Entrega:** ao menos uma vez, com ID estável para o destino descartar repetição. Recusa definitiva (HTTP 4xx, exceto 408, 425 e 429) não é repetida.
  - **Webhook:** um destino por perfil, só HTTPS, exceto no próprio computador. Não segue redirecionamento, valida sempre o certificado e ignora a resposta. O endereço pode conter chave, então vai para o keyring como o segredo e nunca aparece na fila.
  - **O que é contado:** o alerta visível e com estado notificado. Depois de contado, tudo sobre ele é enviado até o fim, mesmo que seja ocultado; ocultar não é recuperar. O que já existia na primeira coleta não gera aviso.
  - **Lembretes:** só por Telegram e webhook. Reconhecimento, downtime, ocultação e coleta com falha não geram lembrete.
  - **Agrupamento:** o primeiro aviso sai na hora; crítico ou pior também, levando junto o que esperava.
  - **Responsável:** texto livre, com o usuário do sistema sugerido. Termina com o alerta.
  - **Passagem de turno:** guardada em `handovers.json` (200 últimas), para a próxima começar do que foi combinado. Comentários das ações não entram no arquivo exportado.
- **Alternativas recusadas:** vários destinos de webhook com o mesmo segredo; repetir também a notificação da área de trabalho; gravar o responsável no monitor como comentário.
- **Consequência:** B-072 a B-077 e B-100 podem usar a mesma fila.

## D32 — Sistemas e incidentes (2026-12-17)
- **Contexto:** o dono pediu o máximo de demandas que não dependessem dele. As escolhas abaixo são conservadoras, feitas sem consulta, e podem ser revistas por ele.
- **Decisão técnica:**
  - **Catálogo:** um arquivo, `catalog.json`, validado inteiro antes de gravar. Conflito deixa o alerta sem sistema, porque a associação errada é pior que nenhuma. Contatos e donos ficam fora da exportação.
  - **Incidente:** uma só regra, o mesmo sistema com início próximo (15 minutos por padrão). Nada é deduzido por texto parecido. Coleta com falha nunca encerra incidente, e fechar não avisa o monitor.
  - **Estado próprio:** `incidents.json` (500 últimos), separado do histórico, que pode estar desligado. A comparação de coletas é a mesma.
  - **Espera pela causa:** só dependência verificada, do mesmo ambiente e com dado recente. Em dependência circular ninguém espera. Tabelas, sons e notificações da área de trabalho não mudam.
  - **Tempestade:** conta alertas novos por sistema em 5 minutos; o que existia na primeira coleta não conta.
  - **Comunicado:** os textos-modelo são em inglês, como a interface, e editáveis antes da aprovação.
- **Alternativas recusadas:** agrupar por semelhança de texto; esconder alertas secundários da tabela; usar as tags nas regras de prioridade, o que mudaria a prioridade de quem já as usa.
- **Consequência:** B-085, B-092, B-096 e B-101 podem partir do catálogo. A visualização do mapa (B-094) e os modelos de texto em português dependem de escolha do dono.

## D33 — Runbooks e entrada de alertas (2026-12-17)
- **Contexto:** o dono autorizou o lote, sem definir os detalhes. As escolhas abaixo são conservadoras e podem ser revistas por ele.
- **Decisão técnica:**
  - **Dois passos antes de agir:** liberar a versão do runbook e aprovar cada passo. A execução de passos vem desligada (`runbooks_access`).
  - **Aprovação no núcleo:** guardada só em memória, de uso único. Fechar o Nagstamon encerra todas. A janela não decide nada.
  - **Scripts:** só os das regras de automação, com os mesmos limites, e exigem `allowed_paths`. O runbook não traz comando próprio.
  - **Regras:** o arquivo YAML ou JSON continua sendo a fonte. O editor altera trechos dele, relê e compara antes de gravar.
  - **Entrada:** só 127.0.0.1, sem opção de abrir para a rede. Cada origem assina com a senha do seu monitor *External*, de 16 caracteres ou mais. Um segredo à parte serve para eventos.
  - **Alcance da entrada:** nada que chega reconhece, agenda ou executa. O alerta recebido pode iniciar uma regra de automação do usuário, como o de qualquer monitor.
  - **Silêncio da origem:** só é falha se ela prometeu um prazo (`next_within`). Os alertas conhecidos ficam, marcados como desatualizados.
- **Alternativas recusadas:** executar o runbook inteiro com uma aprovação; regravar o YAML, o que apagaria comentários; biblioteca nova para YAML; porta aberta para a rede; WebSocket sem fonte que o ofereça.
- **Consequência:** B-096 pode receber mudanças pela entrada, e B-109 parte dos passos do runbook. Receber de outros computadores exige um retransmissor do usuário ou a fase 10.

## D34 — Plantão, mapa, deploys e encadeamento (2026-12-17)
- **Contexto:** o dono autorizou o lote, sem definir os detalhes. As escolhas abaixo são conservadoras e podem ser revistas por ele.
- **Decisão técnica:**
  - **Aprovação do encadeamento:** revê a alternativa recusada na D33. Uma confirmação vale para vários passos, mas lista cada ação exata, e cada passo tem a própria aprovação, de uso único e conferida de novo antes de executar.
  - **Validade:** a soma das esperas dos passos, até 1 hora, mais 5 minutos. O passo avulso continua com 5 minutos.
  - **Conferência:** no encadeamento, o estado do alerta conferido é o status e o incidente, porque um passo anterior pode tê-lo reconhecido.
  - **Parada segura:** resultado desconhecido, prazo vencido ou conferência recusada para tudo, sem desfazer. Um passo manual encerra o encadeamento. Nada é retomado depois de fechar o Nagstamon.
  - **Desfazer:** só com um passo marcado para isso, na ordem inversa e só do que terminou bem.
  - **Escala só local:** fica em `oncall.json`. Vários Nagstamons abertos avisam várias vezes, porque não há autoridade compartilhada antes do B-126.
  - **Escalonamento:** três modos, desligado por padrão. Tempo com o Nagstamon fechado não conta, para não avisar em rajada na abertura. Sem ninguém alcançável no último nível, avisa os chats habituais.
  - **Deploys:** mesma porta local e mesmo segredo de eventos da D33. Guardados por 90 dias, até 1000.
  - **Mapa:** desenhado com o próprio Qt. O estado de um sistema nunca é herdado de outro.
- **Alternativas recusadas:** escalonar por webhook, que tem um só destino; iniciar encadeamento sozinho a partir de um alerta; biblioteca de grafos; chamar um deploy de causa.
- **Consequência:** B-114 pode partir do encadeamento. Escala compartilhada depende do B-126.

## D35 — Núcleo sem janela e API (2026-12-17)
- **Contexto:** o dono autorizou o lote, sem definir os detalhes. As escolhas abaixo são conservadoras e podem ser revistas por ele.
- **Decisão técnica:**
  - **Entrada separada:** `nagstamon_headless.py`, sem opção nova no `nagstamon.py`. Usa a mesma trava, então desktop e modo sem janela não dividem a pasta ao mesmo tempo.
  - **Mesmo núcleo:** a coleta é a de `get_status()`. Só o laço, que no desktop depende do Qt, foi refeito.
  - **API:** a existente foi estendida, sem segundo servidor, só em 127.0.0.1 e com porta e tokens novos a cada abertura.
  - **Compatibilidade:** `/v1` só cresce. Remoção ou mudança de sentido vira `/v2`, com as duas juntas. O que for sair é anunciado em `GET /v1` por pelo menos duas versões e 6 meses.
  - **Leitura e ação separadas:** dois tokens, em dois arquivos, com limites próprios.
  - **Paginação por posição:** o cursor guarda o último problema, não um número de linha, porque a lista muda a cada coleta.
- **Alternativas recusadas:** Qt sem tela (`offscreen`), que ainda exigiria o Qt; framework web; porta fixa ou aberta para a rede.
- **Consequência:** B-124 pode usar o token de leitura, e B-125 pode partir do modo sem janela. Acesso por outros computadores continua fora.

## D36 — Benchmark complementar (2026-12-17)
- **Contexto:** o dono pediu para estudar um projeto externo de painel NOC e registrar as melhorias NV01 a NV36 no roadmap, sem implementar.
- **Decisão técnica de planejamento** (revisável pelo dono):
  - **Três dimensões:** estado técnico, atendimento humano e chamado nunca se substituem. Reconhecer não é resolver, visualizar não é atender e fechar chamado não é recuperar.
  - **Contrato antes do adaptador:** GLPI, Jira e ServiceNow seguem o B-140.
  - **Gate de escrita:** o B-142 vem antes de qualquer escrita em ITSM, inclusive a criação manual.
  - **Interface:** continua em Qt. Nada que funcione localmente espera página web ou servidor central.
- **Não adotado da referência:** marcar como visto por tempo, tratar recurso ausente como recuperado, remover reconhecimento quando o chamado é fechado à mão, carregar OCR da internet e reenviar o estado inteiro a cada mudança.
- **Licença:** a referência usa Apache 2.0; o Nagstamon é distribuído sob GPL v2, e os cabeçalhos conferidos dizem "ou posterior". Segundo a Apache, o código dela cabe em GPL v3, mas não em GPL v2. Por isso a implementação é independente, sem copiar código, e a licença do fork não muda. Como o PyQt6 é GPL v3, a combinação distribuída já segue a GPL v3 ([licenças](SEGURANCA.md#conferência-do-código-2026-12-14)), mas isso não dispensa a análise. Incorporar código exigiria análise jurídica, autorização do dono e os avisos legais. Isto não é parecer jurídico.
- **Consequência:** pacotes novos 5E, 6F, 6G, 6H, 7E e 8E; itens novos em 6C, 10B e 10C. Nenhum está autorizado.

## D37 — Catálogo de sistemas de chamados (2026-12-18)
- **Contexto:** o dono quer o maior catálogo possível de sistemas de chamados, com cada integração feita no seu tempo, e entregou uma tabela de dez sistemas.
- **Decisão técnica de planejamento** (revisável pelo dono):
  - **Todos pelo mesmo contrato:** cada sistema é um adaptador do B-140 e escreve só pelo B-142. Jira, ServiceNow e GLPI mantêm os itens que já tinham; os outros sete ganham itens no pacote 6I.
  - **Um de cada vez:** cada adaptador é autorizado e entregue sozinho, quando houver conta e instância de teste.
  - **API oficial, não MCP:** o Nagstamon fala com a API REST do sistema. O servidor MCP do fabricante serve ao agente de IA do usuário, mas não entra no caminho de escrita, porque a marca, a releitura e o registro do B-142 precisam ficar no Nagstamon, e a credencial fica no keyring.
  - **Uma família, um adaptador:** OTRS, Znuny e OTOBO compartilham a *Generic Interface*, conferida por versão.
- **Consequência:** pacote novo 6I com B-158 a B-164; extensões em B-072, B-073 e B-141. Nenhum está autorizado.

## D38 — Triagem por regras separadas por efeito (2026-12-18)
- **Contexto:** o B-146 pede uma regra global para exibição, aviso, chamado e comando.
- **Decisão técnica** (revisável pelo dono):
  - **Um efeito por regra:** quem quer ocultar e silenciar cria duas regras, para que ocultar nunca silencie sem querer.
  - **Primeira que serve decide, por efeito;** *allow* acima abre exceção. Sem pontuação nem regra mais específica, porque a ordem visível é mais fácil de conferir.
  - **Só suprime:** nenhuma regra cria aviso, chamado ou comando, e nenhuma muda o monitor.
  - **Filtros antigos ficam como estão:** não são convertidos; a regra é aplicada depois deles.
  - **Falha segura:** arquivo quebrado ou condição sem dado não oculta nada.
- **Consequência:** `triage.py`, janela *Triage rules...*; o efeito de chamado passa a valer com o 6G.

## D50 — Marca como produto da Viva Impulso (2026-12-22)
- **Contexto:** o plano da marca previa verificar e talvez registrar um domínio próprio.
- **Decisão do dono:** o produto será da empresa dele, a Viva Impulso, no endereço `[marca].vivaimpulso.com.br`. Não haverá domínio próprio da marca.
- **Consequência:** o parecer do B-014 passa a tratar da empresa como possível titular e do uso comercial. A licença continua GPL v2, e o crédito ao Nagstamon é mantido. A adoção do nome segue bloqueada até o parecer.

## D49 — `ruff` para achar defeitos (2026-12-22)
- **Contexto:** o B-003 previa lint, e o `ruff` esperava a decisão do dono por ser dependência nova.
- **Decisão:** adotado, só como ferramenta de desenvolvimento e do CI; não vai no aplicativo. Licença MIT, versão fixa.
- **Escolha de implementação** (revisável pelo dono): só regras que apontam defeito (sintaxe, `F` e `B`). Estilo e formatação ficam de fora, e os arquivos herdados do oficial têm exceções no `ruff.toml` em vez de mudanças, para continuar recebendo atualizações sem conflito.
- **Consequência:** `ruff.toml` e o trabalho `lint` no `fork-ci`.

## D48 — Framework web no DashManage (2026-12-22)
- **Situação:** aceita pelo dono em 2026-12-22, com teste de cada biblioteca antes de adotar. Substitui, só no DashManage, a regra "sem framework web" da D47 e do B-046.
- **Contexto:** o dono aprovou as funções do DashManage, mas não o visual, e pediu uma interface operacional para plantões de 8 a 12 horas ([especificação](DASHMANAGE-UI.md)). A D47 escolheu HTML, CSS e JavaScript simples, sem dependência.
- **Decisão:** React, TypeScript, Vite e Tailwind, com componentes próprios no modelo do shadcn/ui sobre o Radix, compilados em arquivos locais e servidos pelo servidor atual. Os arquivos gerados ficam no repositório.
- **Visual escolhido:** moldura calma com vidro seletivo (proposta C) e tabela densa e sólida (proposta B).
- **Escolhas de implementação** (revisáveis pelo dono): nada com licença Apache 2.0, que não combina com a GPL v2; por isso o `class-variance-authority` ficou fora, e o ECharts não foi preciso. Lista suspensa e rolagem são as do navegador, porque as do Radix violam a política de conteúdo. O bloqueio de rolagem dos diálogos foi reescrito para respeitá-la.
- **Alternativas:** evoluir a página atual sem framework; Svelte ou Vue, com menos componentes prontos; Electron ou Tauri, que só trocam a moldura.
- **Benefícios:** componentes e temas reaproveitados; tabelas grandes, gráficos e mapas interativos sem escrever tudo do zero.
- **Impactos:** Node.js para desenvolver e no CI; dependências do npm para atualizar e auditar; arquivos gerados guardados no repositório, para quem roda pelo código-fonte sem Node.js.
- **Riscos:** cadeia de suprimentos maior; biblioteca que não respeita a política de conteúdo; duas páginas para manter durante a migração.
- **Migração:** piloto só com Alertas, ao lado da página atual; as demais depois da homologação, uma por vez.
- **Volta atrás:** a página anterior foi retirada em 2026-12-22, por decisão do dono. Para voltar, o commit `0c90e9fc` é o último que a contém; o servidor aceita as mesmas consultas.

## D47 — Central web DashManage (2026-12-21)
- **Contexto:** o menu tem muitas entradas, cada uma com a sua janela. O dono pediu uma página única. Isto muda a parte da D36 que mantinha a interface só em Qt.
- **Decisão do dono:** central web local, aberta por *Open DashManage*, em etapas; a primeira é só leitura.
- **Escolhas de implementação** (revisáveis pelo dono):
  - **Servidor próprio, separado da API local**, que recusa navegadores de propósito. Só 127.0.0.1, porta livre, ligado no primeiro uso do menu.
  - **Chave de uso único no link**, válida por um minuto e trocada por um cookie de sessão `HttpOnly`, `Secure` e `SameSite=Strict`; a página também manda um cabeçalho próprio.
  - **HTML, CSS e JavaScript simples**, sem framework, sem dependência nova e sem nada da internet.
  - **Mesmos alertas da janela**, lidos por ela e só enquanto há página aberta.
  - **As janelas atuais continuam no menu** até o dono aprovar cada página.
- **Ampliação (2026-12-21):** o dono aprovou a primeira etapa e autorizou levar todas as opções do menu. Escolhas de implementação, revisáveis por ele:
  - **Lista fixa do que a página pode fazer**, pelas mesmas funções das janelas e da API local; nenhum caminho novo até o monitor.
  - **Configurações lidas da própria janela** (nomes, limites e opções), para não haver duas listas de regras.
  - **Fora da página:** comandos, programas e arquivos. Assim, uma sessão roubada do navegador não passa a executar programas neste computador.
  - **Submenu *Windows*** para as janelas ainda não aprovadas como página; formulários grandes abrem a janela a partir da página.
- **Settings completo (2026-12-21):** o dono pediu todas as opções na página, inclusive as do fork. Escolhas de implementação, revisáveis por ele:
  - **Segredo só entra, nunca sai:** a página diz se há um guardado e permite trocar ou remover.
  - **Mudar o endereço exige digitar o segredo de novo**, para que ninguém o desvie para outro servidor.
  - **As perguntas das janelas também aparecem na página**, com o mesmo texto; a confirmação só vale para o texto que foi lido.

## D46 — Painel de turno como interface nova (2026-12-21)
- **Decisão do dono:** entre barra compacta, painel de turno e sala de controle, seguir com o painel de turno.
- **Escolhas de implementação** (revisáveis pelo dono):
  - janela própria ao lado da tabela, que continua sendo a tela principal;
  - *Take* define o responsável e passa *New* ou *Seen* para *Working on it*; etapas mais adiantadas não voltam;
  - nenhum comando ao monitor sai do painel; chamados abrem a janela que já existe, com a confirmação dela.

## D45 — Fechamento do ciclo de chamados, mTLS e catálogo (2026-12-20)
- **Decisões do dono:**
  - fechar, reabrir e abrir chamado relacionado só por proposta e clique confirmado;
  - certificado de cliente em PEM, com chave sem senha;
  - OIDC adiado, sem provedor de identidade para testar;
  - o Graph também dá o nome do operador.
- **Consequências:**
  - chamado fechado nunca é reaberto; o problema que volta pede um chamado novo, que cita o anterior;
  - o sistema de chamados manda no estado do chamado e o Nagstamon no vínculo; a sincronização não escreve, então não há laço;
  - os sete sistemas do catálogo entram juntos, experimentais, só com ler, procurar, criar e comentar.

## D44 — Resto do ITSM, canais, ciclo automático e Nagios XI (2026-12-20)
- **Decisões do dono:**
  - Slack por app com token de bot;
  - e-mail por SMTP ou Microsoft Graph, à escolha do usuário;
  - resolução por política só proposta, alguém confirma;
  - Nagios XI só leitura primeiro.
- **Consequências:**
  - uma só janela *Tickets...* para Jira, GLPI e ServiceNow; nomes `tickets.py` e `ticket_window.py` no lugar dos do Jira;
  - abertura automática desligada por padrão, começa como simulação, com teto por hora, e nunca com dado duvidoso;
  - nenhum fechamento automático; o GLPI resolve com clique confirmado, Jira e ServiceNow não resolvem daqui;
  - a sincronização só lê, nunca muda alerta e não copia comentários.

## D43 — Jira e Teams (2026-12-20)
- **Decisões do dono:** Jira Cloud com e-mail e token de API; Teams por fluxo do Workflows, já que o conector Office 365 foi aposentado.
- **Consequências:**
  - no Jira, só criar, vincular e comentar, sempre pela mão de alguém, com confirmação, e pelas escritas confirmadas do B-142, com a marca como *label*;
  - resolver e fechar ficam no Jira, porque os workflows variam por projeto;
  - no Teams, o mesmo caminho do webhook, com a fila de entregas e o endereço guardado como segredo.

## D42 — CMDB e jobs externos (2026-12-20)
- **Contexto:** o B-092 pede dados de ativos, e o B-114, delegar jobs a ferramentas corporativas.
- **Decisões do dono:** a CMDB é o GLPI, e os jobs entram como passo de runbook.
- **Consequência:**
  - a CMDB é só lida, fora da coleta, com cache e idade, e a falha nunca atrapalha o monitoramento;
  - um job só pode ser iniciado se estiver na lista das configurações e depois da mesma aprovação dos outros passos;
  - um início sem resposta nunca é repetido.

## D41 — Demonstração, painéis e execução contínua (2026-12-20)
- **Contexto:** o B-153, o B-124 e o B-125 pedem mostrar o produto sem risco, alimentar painéis e rodar sem sessão aberta.
- **Decisões:**
  - **Demonstração em processo próprio** (`nagstamon_demo.py`), com perfil descartável e bloqueio de rede externa, programas e navegador no próprio processo; a recusa é registrada sem derrubar a janela. O tipo de monitor sintético só existe nela.
  - **Painéis pela API local, decisão do dono:** porta fixa opcional e token próprio de painel, guardado no keyring, que só lê `/v1` e `/v1/grafana`. Continua só em 127.0.0.1.
  - **Execução contínua por tarefa agendada, decisão do dono:** sem serviço com `pywin32` e sem contêiner. O fork é focado em Windows, e no contêiner não haveria keyring para as senhas.
- **Consequência:** `demo.py`, `servers/Demo.py`, `/v1/grafana`, `agent_api_port`, `dashboard_token`, `docs/grafana/` e `tools/windows/headless-task.ps1`.

## D40 — Eventos da API local por Server-Sent Events numerados (2026-12-19)
- **Contexto:** o B-154 pede que programas locais saibam o que mudou sem consultar a API em laço.
- **Decisão técnica** (revisável pelo dono):
  - **SSE na mesma API local**, só 127.0.0.1 e com os mesmos tokens; nenhuma porta nova.
  - **Eventos numerados de mudança**, com snapshot inicial; quem volta recebe o que perdeu ou um snapshot novo, nunca uma lacuna silenciosa.
  - **Mudança é estado, texto, reconhecimento, downtime, escalada ou instabilidade**; tempo passando não gera evento.
  - **Cada conexão na sua thread**, lendo o estado no máximo uma vez por segundo; leitor lento cai sozinho.
- **Consequência:** `event_stream.py`, `/v1/events` em `agent_api.py` e no contrato.

## D39 — Relações dos monitores por host e só com aceite (2026-12-18)
- **Contexto:** o B-150 pede usar pai e filho dos monitores na correlação sem esconder aviso por relação errada.
- **Decisão técnica** (revisável pelo dono):
  - **Por host, separado do catálogo:** as relações ficam em `monitor_relations.json`, por monitor, e não viram dependências de sistema.
  - **Leitura opcional e espaçada:** chave desligada por padrão, uma leitura por hora por monitor, só leitura.
  - **Aceite explícito:** nenhuma relação segura aviso sem ser aceita; ciclo nunca conta.
  - **Mesmos limites da espera pela causa** (B-087).
- **Consequência:** `monitor_relations.py`, `inhibit_by_relations()` em `incidents.py`, janela *Relations...*.
