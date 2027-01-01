# Histórico do fork

Mais recente primeiro. Commits em `feature/nagios-zabbix-automation`, salvo indicação.

## 2027-01-01

- **Canal de segurança (B-004):** o relato privado está ativo no GitHub, conferido pela API. Falta testar o envio.
- **Correção de 11 falhas achadas na revisão do projeto, a pedido do dono:**
  - **Chamado automático nunca era criado (B-143):** com a política ligada de verdade, o rascunho falhava com `AttributeError` e o alerta ficava marcado como já pedido. Agora o chamado é criado, e uma falha é tentada de novo enquanto o alerta durar: após 5 minutos e depois em intervalos maiores, até 4 horas. Cada tentativa conta no limite por hora. Um pedido interrompido pelo fim do Nagstamon também é retomado.
  - **Simulação dos chamados automáticos:** um alerta que só entraria no chamado do incidente na simulação agora entra de fato quando o modo real é ligado.
  - **Chamado recusado travava o alerta (B-142):** depois de uma recusa, um novo pedido usa outra chave. Sem resposta, a tentativa anterior é procurada antes, e o texto novo só é enviado se nada foi criado. Um chamado criado que não pôde ser lido é vinculado mesmo assim.
  - **Vínculos de chamados:** um `ticket_links.json` ilegível é guardado como `ticket_links.broken` em vez de ser sobrescrito. O arquivo é lido uma vez, e não a cada consulta.
  - **Telegram:** uma resposta cortada ou um comando com erro não encerra mais o recebimento de comandos. A saída do programa registra só o tipo do erro.
  - **Keyring:** um segredo que não pôde ser lido não é apagado ao salvar. Uma falha de leitura também não interrompe mais a carga dos outros monitores, que ficavam com o usuário ofuscado.
  - **Comandos no Windows:** scripts `.bat` e `.cmd` em pasta com espaços aceitam argumentos com espaços, e um serviço terminado em `\` não junta mais o argumento seguinte.
  - **Dados protegidos:** o log de depuração das ações não mostra `$PASSWORD$`, e as formas comuns de senha em comandos (`-pw`, `-p`, `/p:`, `curl -u`, `sshpass -p`) são mascaradas; o relatório copiado não leva fórmulas para a planilha; uma ação de URL só usa o login do monitor no host dele, e nunca por HTTP quando o monitor usa HTTPS.
  - **Validação:** cada falha tem teste que falhou antes da correção; suíte completa em 6 partes paralelas, com perfil descartável: 2043 aprovados, 1 pulado e nenhuma falha. Sem teste com sistema de chamados, Telegram ou monitor real.
- **Uso real, relatado pelo dono:** ele e o time usam esta versão há cerca de uma semana, sem falhas apontadas até agora. O relato não diz quais funções foram usadas; por isso os testes manuais do [roadmap](ROADMAP.md#pendências) continuam abertos.
  - **Validação:** suíte completa em 4 partes paralelas, com perfil descartável: 2016 aprovados, 1 pulado e nenhuma falha.

## 2026-12-27

- **DOWN em preto na tabela da janela, pedido do dono:** ícone preto com X branco e balão preto com DOWN branco em negrito, na largura do balão de CRITICAL. UNREACHABLE e CRITICAL continuam em vermelho, e uma cor escolhida em *Settings* ainda vale.
  - **Validação:** `tests/test_down_state.py` e imagem da janela com dados fictícios; suíte completa em partes com 2012 aprovados, 1 pulado e 2 falhas fora do que mudou, que passaram isoladas: disputa pelo mesmo arquivo `.pyc` entre partes paralelas e um teste de encerramento sensível à carga (sem os 2 casos de tempo da bateria).

## 2026-12-26

- **Correção: erro a cada coleta nos chamados automáticos (B-143 a B-145):** `TypeError: 'str' object is not callable` em toda coleta válida, desde 2026-12-20 (`345560a6`). O estado da fonte é uma propriedade e era chamado como função. O erro só ia para o log: alertas, contadores e notificações não foram afetados, mas a abertura automática, a simulação, a proposta de resolução e a volta do alerta à fila nunca funcionaram com um monitor.
  - **Validação:** teste novo que coleta com os quatro conectores principais e exige que nenhuma etapa registre erro (`tests/test_source_state.py`); suíte completa em partes com 2012 aprovados e 1 pulado (sem os 2 casos de tempo da bateria). Um teste de tempo do histórico passou do limite com a máquina cheia (0,66 s para 0,5 s) e passou nas cinco repetições isoladas. Falta ver com um monitor real.

## 2026-12-22

- **Aviso na janela quando o monitor não aceita uma ação (complemento do B-002), pedido do dono:** ACK, downtime, recheck ou resultado enviado que for recusado, não sair ou ficar sem confirmação aparece em uma faixa até ser fechada, com o motivo. O critério é o mesmo da API, do Telegram e da página. O histórico passa a dizer *failed* para o que foi recusado; antes dizia *sent*.
  - **Validação:** suíte completa em partes com 2009 aprovados e 1 pulado (sem os 2 casos de tempo da bateria). Dois deles passaram só depois de corrigir os próprios testes, repetidos à parte: um monitor falso incompleto e uma conferência que não esperava a coleta em andamento. Faixa conferida em imagem da janela, com monitor fictício. Falta ver uma recusa de um Nagios ou Zabbix real.
- **Pré-lançamento `fork-v1.0.0`:** publicado no GitHub no commit `6182a999`, só com o código-fonte, com autorização do dono.
- **Origem do alerta e hipóteses descartadas (B-174, B-175), a partir de um comentário no LinkedIn e a pedido do dono:** quando um alerta começa, a GMUD, a mudança ou o deploy daquele momento fica gravado no histórico dele (*From GMUD*, *From deploy*, texto escolhido pelo dono), sempre como coincidência no tempo. *Ruled out...* registra o que já foi descartado, na janela e na página. Os dois aparecem na passagem de turno e de novo quando o alerta volta. O banco do histórico não mudou de versão.
  - **Validação:** suíte completa em partes com 1995 aprovados e 1 pulado (sem os 2 casos de tempo da bateria); um teste de comentários, sensível a tempo, falhou uma vez com a máquina cheia e passou nas repetições. 46 testes da página e conferência no navegador com dados fictícios. Falta conferir com GMUD, catálogo e deploys reais.
- **Apresentação pública do repositório, a pedido do dono:** README com título descritivo, problemas e soluções, comparação com o original e perguntas frequentes; `README.pt-BR.md`, `llms.txt` e três casos de uso em `docs/use-cases/`. O nome em uso não mudou. O código do original foi consultado no commit `c4580e92` para a comparação.
- **`ruff` adotado (B-003):** aponta defeitos no código a cada envio, em um trabalho novo do CI. Nenhum defeito foi achado no aplicativo; saíram importações sem uso em arquivos do fork e um teste deixou de reaproveitar o nome de uma importação.
  - **Validação:** suíte completa com 1980 aprovados e 1 pulado (sem os 2 casos de tempo da bateria).
- **Marca (B-014, B-128 a B-130), só documentos:** roteiro para o especialista, diretrizes visuais e verbais, inventário e plano de migração e plano de comunicação em [MARCA.md](MARCA.md). Nada foi renomeado, registrado nem publicado com o nome novo; a adoção segue bloqueada até o parecer.
- **Página anterior do DashManage retirada, por decisão do dono:** fica só o visual novo, no endereço principal. Saíram os seis arquivos antigos e os links entre as duas. Os testes que comparavam as páginas agora conferem a página com o servidor. Última versão com a anterior: commit `0c90e9fc`.
  - **Validação:** suíte completa com 1980 aprovados e 1 pulado (sem os 2 casos de tempo da bateria), 46 testes da página e as funções repetidas no navegador com dados fictícios.
- **Desenhos, gráfico e temas no DashManage (11E: segunda parte do B-172):** *Systems* e *Maps* desenhados na página, árvore de alertas que abre e fecha, novos alertas e ACKs por dia no *Dashboard* e os temas *Night shift* e *High contrast*. Sem biblioteca nova. Três leituras novas no servidor, sem gravação. Detalhes em [DASHMANAGE-UI.md](DASHMANAGE-UI.md).
  - **Validação:** suíte completa com 1982 aprovados e 1 pulado (sem os 2 casos de tempo da bateria), 46 testes da página, contraste medido nos quatro temas. Falta conferir com o catálogo e os mapas reais.
- **Todas as páginas do DashManage no visual novo (11E: B-172), a pedido do dono:** as 20 páginas do menu, com os mesmos formulários, confirmações e recusas. *Open DashManage* abre o visual novo, e a página anterior continua em *Former look*. *Settings* ganhou busca. Corrigidos no caminho: alerta de *History* que não abria e opção da janela em *Custom actions* que não podia ser salva. Detalhes em [DASHMANAGE-UI.md](DASHMANAGE-UI.md).
  - **Validação:** suíte completa com 1973 aprovados e 1 pulado (sem os 2 casos de tempo da bateria), 38 testes da página e conferência item por item com a página anterior. Faltam gráficos interativos, os dois temas extras e o uso real.
- **Homologação do visual novo (11D: B-171), autorizada pelo dono, parte automática:** a página nova foi comparada com a anterior nas mesmas condições, e quatro falhas foram achadas e corrigidas: tabela sumia a 200% de ampliação, foco perdido ao fechar diálogos, marcas sem efeito no alto contraste do Windows e janela lida duas vezes a cada mudança. Relatório e roteiro do dono em [DASHMANAGE-UI.md](DASHMANAGE-UI.md).
  - **Validação:** suíte completa com 1970 aprovados e 1 pulado (sem os 2 casos de tempo da bateria), 27 testes da página. Atendida: 60 minutos com 1.002 alertas mudando a cada 5 segundos e a página em uso; memória entre 5,6 e 6,8 MB desde o minuto 5 (média de 5,9 no começo e 6,2 no fim), elementos e ouvintes constantes, totais sempre iguais, nenhum erro. Rodou o código anterior às correções desta homologação e à expansão do 11E. Falta o uso real, então o item fica parcial.
- **Tempo real e preferências na página nova (11C: B-170), autorizados pelo dono depois de testar o piloto:** o servidor do DashManage envia as mudanças por um fluxo próprio, só as diferenças, com volta ao ponto perdido e cópia completa quando não der. Se o fluxo falhar, a página volta sozinha à consulta a cada 5 segundos. Tema, densidade, colunas, ordem e grupo ficam em `dashmanage_view`, chave nova na configuração; busca e filtros nunca são guardados.
  - **Diferença em relação ao pedido:** sem `EventSource`, que não envia o cabeçalho exigido pela página; o formato dos eventos é o mesmo.
  - **Validação:** suíte completa com 1968 aprovados e 1 pulado (sem os 2 casos de tempo da bateria) e 27 testes da página. No navegador, pela janela real e com dados fictícios: alerta novo em 0,1 a 0,7 s, janela bloqueada por 35 s, Nagstamon encerrado com a página aberta e preferências mantidas ao recarregar. Sem monitor real nem suspensão do computador.
- **Página piloto de Alertas no visual novo (11C: B-169), pedida pelo dono:** *Alerts, new look* no DashManage abre resumo, filtros, tabela com ordem, grupos e colunas à escolha, detalhe ao lado, seleção de vários, busca por Ctrl+K, pausa e estado da conexão e de cada monitor. A página anterior continua sendo a padrão. O servidor não mudou: mesma sessão, mesmas rotas e mesmas recusas.
  - **Falha achada na validação e corrigida antes do commit:** a barra de seleção aparecia acima da tabela e empurrava as linhas, e o clique seguinte podia cair em outro alerta. Agora fica embaixo.
  - **Texto corrigido na página anterior:** *Take over* dizia que a etapa vira "In progress"; o nome dela é "Working on it".
  - **Validação:** suíte completa com 1933 aprovados e 1 pulado (sem os 2 casos de tempo da bateria), 16 testes da página e nenhuma vulnerabilidade conhecida no npm. Conferida no navegador pelo servidor real, com 42 e 10.002 alertas fictícios. Sem monitor real, leitor de tela, zoom, Firefox nem teste prolongado.
- **Três correções, autorizadas pelo dono:**
  - **Piscar de alerta novo:** com a janela aberta, cada consulta com novidade somava mais um ciclo de piscar, até acabar o limite do Windows (16 temporizadores precisos por programa), com avisos `Failed to create a precise timer` no terminal. Agora a barra de status, o ícone da bandeja e a verificação do mouse têm um temporizador cada, que recomeça. O defeito vinha do Nagstamon original.
  - **Recheck de alerta que acabou de sair da lista:** falhava com `KeyError` e não era enviado. Agora é enviado, porque o monitor ainda conhece o serviço.
  - **Regras de triagem e catálogo:** duas gravações no mesmo instante, com arquivo do mesmo tamanho, deixavam a versão antiga em uso. Gravar agora descarta a cópia em memória. Foi reproduzido com data e tamanho iguais; é a causa provável de uma falha isolada do CI em `test_triage_rule`.
  - **Validação:** quatro testes novos, vistos falhando antes da correção; suíte completa com 1931 aprovados e 1 pulado (sem os 2 casos de tempo da bateria). Sem recheck em monitor real.
- **Base do visual novo do DashManage (11B: B-168), com a D48 aceita pelo dono:** pasta `web/` com React, TypeScript, Vite e Tailwind; temas claro e escuro, três densidades e menos efeitos; tabela que só desenha as linhas visíveis; diálogo, menu, estados e indicadores. Uma amostra com dados fictícios abre em `/next/`. Nenhuma página atual mudou, e usar o Nagstamon não exige Node.js.
  - **Segurança:** política de conteúdo igual; só quatro arquivos novos na lista fixa do servidor; bibliotecas testadas com a política real antes de adotar; licenças, procedência e contraste conferidos por teste; o CI audita o npm e recusa arquivo gerado que não corresponda ao código.
  - **Validação:** suíte completa com 1927 aprovados e 1 pulado (sem os 2 casos de tempo da bateria). Na primeira execução, uma das oito partes travou em `test_ended_session_is_renewed`, do Zabbix, que este pacote não toca; repetida, passou, e a trava não voltou em cinco execuções. A causa não foi achada. Amostra conferida no navegador pelo servidor real, sem violação da política: 10 mil alertas, teclado, foco do diálogo, texto malicioso, tema claro e tela estreita. Trabalho do CI simulado numa cópia limpa, com arquivos idênticos. Sem Firefox, leitor de tela nem monitor real.
- **Diagnóstico e escolha visual (11A: B-167), autorizados pelo dono:** página atual medida com até 10 mil alertas, três propostas navegáveis e matriz. O dono escolheu a moldura calma com vidro seletivo e a tabela densa. Nada do produto mudou.

## 2026-12-21

- **Visual novo do DashManage no roadmap, a pedido do dono:** pedido analisado contra o código e registrado como fase 11 (B-167 a B-173), com a D48 como proposta. Só documentação; nada implementado nem autorizado.
- **DashManage, Settings completo e cadastros (8E: B-166), a pedido do dono:** as opções do fork em Settings (colunas, atalhos, histórico, prioridade e SLA, integrações, automação, GMUD e os campos novos das abas antigas) não estavam na página. Agora todas as abas estão, com monitores, ações e os cadastros das demais janelas. Ficam só na janela comandos, programas e o que depende de arquivos deste computador.
  - **Falhas achadas na validação e corrigidas antes do commit:** salvar pela página sem nunca ter aberto Settings apagaria as GMUDs e a regra de downtime automático; monitor novo era recusado por causa da senha de fábrica. Há teste para as duas.
  - **Validação:** suíte completa com 1920 aprovados e 1 pulado (sem os 2 casos de tempo da bateria). Um teste antigo travou nela e foi corrigido; ele e os testes da página foram repetidos depois das últimas correções. Todas as abas e todos os formulários abertos no navegador com dados fictícios. Sem monitor nem integração real.
- **DashManage, demais opções do menu (8E: B-166), autorizadas pelo dono:** ações nos alertas com confirmação, History, Reports, Incidents, Systems, Tree, Maps, On call, Runbooks, Triage rules, Automation runs, Sent notifications, monitores e sete abas de Settings na página. O menu do botão direito ficou com poucas entradas; as demais janelas estão em *Windows*. Os cadastros foram completados no item acima.
  - **Falha achada na validação e corrigida antes do commit:** ao refazer o menu depois de salvar configurações, a primeira versão dos submenus apagava a ação interna do próprio menu e o aplicativo fechava; há teste para isso.
  - **Validação:** página conferida no navegador com dados fictícios, inclusive recusa do monitor, configuração salva e recusada, troca do modo de exibição e tela estreita. Sem monitor real.
- **DashManage, etapa 1 (8E: B-166), pedida pelo dono:** *Open DashManage* no menu abre uma página no navegador com alertas (busca, filtros e detalhes), Dashboard e Shift panel, só leitura. As janelas atuais continuam no menu.
  - **Validação:** suíte completa com 1882 aprovados e 1 pulado (sem os 2 casos de tempo da bateria); página conferida no navegador com dados fictícios, inclusive texto malicioso, tela estreita e Nagstamon fechado; desktop aberto com pasta descartável. Sem monitor real.
- **Tabela de alertas (4B, B-044)** — A quebra de mensagens longas limita as medições de largura aos prefixos próximos da largura disponível. Na captura de 300 alertas com 10 mil caracteres sem espaços, uma medição local com profiler antes e depois passou de 1,80 s para 0,58 s no NOC e de 1,93 s para 0,92 s no Classic. O limite do teste continua em 3 s.
  - **Validação** — 25 testes específicos aprovados e resultados iguais aos anteriores em 5 mil casos de quebra de texto. Suíte completa em Windows com perfil descartável e Qt offscreen, 1.866 aprovados, 1 pulado por permissões de perfil específicas da plataforma e 20 avisos de TLS nos testes locais. Sem teste manual em monitor real ou build.
- **Dependências atualizadas, a pedido do dono:** PyQt6 e Qt 6.12.1, PyQt6-WebEngine 6.140.1 (numeração própria a partir desta versão; Chromium 140), PyQt6-sip 13.13.2, PyYAML 6.0.5, soupsieve 4.1.6 e urllib3 2.8.1. As demais já estavam na versão mais nova. No CI, `setup-python` v7; no CodeQL, `checkout` v7 e `codeql-action` v4, fixados por commit.
  - **Compatibilidade:** no macOS, o PyQt6 6.12 exige a versão 14 ou mais nova. Linux e Windows não mudam.
  - **Validação:** em ambiente separado, suíte com 1859 aprovados e 1 pulado (sem os 2 casos de tempo da bateria), nenhuma vulnerabilidade conhecida no `pip-audit`, página e cookie lidos no WebEngine e desktop aberto com pasta descartável. Linux e macOS não foram testados.
- **Painel de turno (8E: B-165), interface escolhida pelo dono:** *Shift panel...* mostra os alertas abertos como fila, por etapa, incidente, prioridade, SLA, responsável e chamado, com assumir, responsável, etapa, chamados e histórico.
  - **Validação:** suíte completa com 1859 aprovados e 1 pulado (sem os 2 casos de tempo da bateria); tela conferida em imagem com dados fictícios; desktop aberto com pasta descartável.
- **Chamados na Timeline (5A: B-051), que fecha o 5A:** vínculos, mudanças feitas no Nagstamon e mudanças de estado ou responsável lidas do sistema de chamados aparecem na linha do tempo do alerta. O que o sistema de chamados informa não conta como ação da equipe.
  - **Validação:** suíte completa com 1852 aprovados e 1 pulado (sem os 2 casos de tempo da bateria); desktop aberto com pasta descartável.

## 2026-12-20

- **CI e abertura automática (6G: B-143, já autorizado); fecha o 6G:**
  - **CI:** os dois últimos pushes falharam no mesmo teste de tempo (2,03 s contra 2 s num runner lento). O teste agora prende os scripts durante a coleta e aceita até 15 s; uma coleta que esperasse por eles levaria uns 120 s.
  - **Chamados automáticos:** filtro por cliente, alerta de incidente entra no chamado já aberto, e comentários com resultado de automação, reconhecimento e downtime.
  - **Validação:** suíte completa com 1850 aprovados e 1 pulado, já com o teste de tempo corrigido.

- **Ciclo de chamados, mTLS e catálogo de chamados (6C: B-074, B-156; 6G: B-143, B-144; 8E: B-145; 6D: B-079; 6I: B-158 a B-164), autorizado pelo dono; fecha o 6C e o 6I:**
  - **Chamados:** *Tickets...* propõe e faz com confirmação: resolver, fechar, reabrir e abrir chamado novo ligado ao anterior. Chamado fechado nunca é reaberto. Alerta que volta com o chamado encerrado volta para a fila.
  - **Abertura automática:** regra por prioridade e um comentário quando o alerta piora.
  - **Graph:** nome do operador no lugar do login, opcional.
  - **mTLS:** certificado de cliente PEM por monitor, conferido antes de usar.
  - **Catálogo:** Zendesk, Freshdesk, Freshservice, HubSpot, Zoho Desk, Movidesk e OTRS/Znuny/OTOBO, experimentais.
  - **Adiado pelo dono:** B-078 (OIDC).
  - **Validação:** suíte completa com 1846 aprovados e 1 pulado (sem os 3 testes de tempo da bateria); desktop aberto com pasta descartável. Não executados: Graph e os sete sistemas reais.

- **Chamados, canais, ciclo automático e Nagios XI (6F: B-141; 6C: B-073, B-074, B-076, B-077; 6G: B-143, B-144; 6H: B-147), autorizado pelo dono; fecha o 6F:**
  - **Chamados:** *Jira...* virou *Tickets...*, para Jira, GLPI e ServiceNow, sempre com confirmação e sem chamado duplicado. Os estados dos chamados vinculados são relidos e aparecem nos detalhes.
  - **Canais:** Slack por app com token de bot; e-mail por SMTP com TLS ou Microsoft Graph, com destinatários permitidos.
  - **Ciclo automático:** abertura por regras, desligada e em simulação até alguém ligar, com teto por hora; resolução só proposta, com clique confirmado.
  - **Nagios XI:** tipo experimental, só leitura.
  - **Validação:** suíte completa com 1809 aprovados e 1 pulado (sem os 3 testes de tempo da bateria); desktop aberto com pasta descartável. Não executados: GLPI, ServiceNow, Slack, servidor de e-mail, Graph e Nagios XI reais.

- **Jira e Teams (6C: B-072 e B-075), autorizado pelo dono:**
  - **Jira:** *Jira...* no menu do alerta cria uma issue com título e texto prontos, vincula uma existente e comenta, sempre com confirmação. Uma resposta perdida nunca cria uma segunda issue, e o vínculo aparece no painel de detalhes.
  - **Teams:** cada mudança de alerta vira um cartão no canal, pelo fluxo do Workflows, com a mesma fila do webhook.
  - **Validação:** suíte completa com 1759 aprovados e 1 pulado (sem os 3 testes de tempo da bateria), mais a janela do Jira aberta de verdade, sem configuração, sem poder escrever; desktop aberto com pasta descartável. Não executados: Jira e Teams reais.

- **Dynatrace, CMDB e jobs (6A: B-012; 7C: B-092; 8B: B-114), autorizado pelo dono; fecha o 6A, o 7C e o 8B:**
  - **Dynatrace:** *Close in Dynatrace...* fecha o problema, com mensagem e segunda confirmação.
  - **CMDB:** o GLPI é lido de hora em hora, só leitura, e o painel de detalhes mostra serial, estado, local e responsáveis, com o dado velho marcado.
  - **Jobs:** o passo `job` dos runbooks inicia um job permitido do Rundeck ou do AWX depois da aprovação, consulta o resultado e cancela com **Stop**.
  - **Validação:** suíte completa com 1737 aprovados e 1 pulado (sem os 3 testes de tempo da bateria), depois de ajustar a descrição do Dynatrace ao teste de contrato; desktop aberto com pasta descartável. Não executados: Dynatrace, GLPI, Rundeck e AWX reais.

- **Demonstração, Grafana e execução contínua (5E: B-153; 10B: B-124 e B-125), autorizado pelo dono; fecha o 5E e o 10B:**
  - **Demonstração:** `nagstamon_demo.py` abre com dois monitores sintéticos num perfil descartável, com a marca *DEMONSTRATION* fixa no topo. Nada sai do computador, nenhum programa é iniciado, o perfil real não é lido e sair apaga o perfil.
  - **Grafana:** `/v1/grafana` dá uma linha por monitor com a idade dos dados e o erro. Porta fixa e token de painel opcionais, só de leitura dessa tabela, e um painel de exemplo em `docs/grafana/`.
  - **Execução contínua:** `tools/windows/headless-task.ps1` registra o modo sem janela como tarefa do Windows, desde o início do computador, sem sessão aberta e com reinício automático. Sem contêiner, por decisão do dono.
  - **Validação:** suíte completa com 1713 aprovados e 1 pulado (sem os 3 testes de tempo da bateria), incluindo a demonstração aberta de verdade por 25 s sem erro nem tentativa de sair do computador; desktop aberto com pasta descartável. Não executados: Grafana real, registro da tarefa com reinício do computador e a demonstração clicada à mão.

## 2026-12-19

- **Copiar relatório (pedido do dono):**
  - **O quê:** botão *Copy* ao lado de *Export...* na janela *Reports*. Copia o relatório inteiro, não só as linhas mostradas, como tabela (HTML) e como texto separado por tabulação, que serve para planilhas e chats. Tabulação ou quebra de linha dentro de uma célula não desalinha as colunas.
  - **Validação:** suíte completa com 1698 aprovados e 1 pulado; desktop aberto com pasta descartável. Não executado: colar na tela do dono.

- **Painel de detalhes esmagado com poucos alertas (correção relatada pelo dono):**
  - **Causa:** com o painel aberto, a janela usava uma altura fixa de 420 px, menor do que o painel pede para todas as linhas, a mensagem, a linha do tempo e os botões (cerca de 700 px). Com poucos alertas, a tabela não completava a diferença.
  - **Correção:** a altura da janela passa a respeitar a altura pedida pelo painel, limitada pela tela.
  - **Validação:** suíte completa com 1697 aprovados e 1 pulado, com um teste novo que reproduzia o problema (464 px dados contra 712 px pedidos); desktop aberto com pasta descartável. Não executado: conferência na tela do dono.

- **Métricas, sala de controle e eventos (4C: B-061; 5E: B-152; 10B: B-154), autorizado pelo dono:**
  - **Métricas:** *Metrics...* no menu do alerta mostra as séries do Zabbix dos itens da trigger, lidas só quando pedidas, com fonte, unidade, fuso e lacunas. Nada é guardado; o Nagios diz que não tem séries.
  - **Sala de controle:** *Control room...* abre um quadro em tela cheia, só leitura, que gira entre clientes, incidentes críticos, integrações e monitores e para na primeira visão quando chega um crítico novo. Dado velho é sempre dito.
  - **Eventos:** a API local ganhou `/v1/events`, com snapshot inicial, eventos numerados, retomada sem lacuna silenciosa, heartbeat e limite de conexões.
  - **Validação:** suíte completa com 1695 aprovados e 1 pulado; as 2 falhas do contrato dos conectores (métodos do módulo comum de séries) foram corrigidas e o arquivo passou sozinho (15 aprovados); desktop aberto com pasta descartável. Não executados: leitura de séries contra Zabbix real, quadro num monitor de parede e muitos clientes de eventos por longo tempo.
- **Lista do que está bem (4C: resto do B-035), autorizado pelo dono:**
  - **Lista:** o botão *List what is fine...* da árvore pede a um monitor, só quando clicado, os hosts UP e serviços OK (Nagios 4) ou as triggers OK (Zabbix). A leitura roda em segundo plano e mostra até 5000 itens, avisando o corte.
  - **Validação:** suíte completa com 1671 aprovados e 1 pulado (sem os 3 testes de tempo da bateria); desktop aberto com pasta descartável. Não executados: a janela conferida na tela e a leitura contra Nagios ou Zabbix reais.

## 2026-12-18

- **Visões opcionais (4C: B-090 e parte do B-035), autorizado pelo dono:**
  - **Árvore:** *Tree of alerts...* mostra os alertas por cliente, ambiente, sistema, host e serviço, com o pior estado e a contagem em cada nível. O que não está no catálogo fica num ramo próprio; monitor com dado velho aparece como UNKNOWN.
  - **O que está bem:** com a chave nova ligada (desligada por padrão), a árvore mostra quantos hosts e serviços estão bem segundo o próprio monitor (Nagios 4) ou quantos triggers estão OK (Zabbix), no máximo a cada 15 minutos. Nada conta como bom por falta de alerta.
  - **Limites:** só números, sem a lista dos itens bons; B-061 não iniciado.
  - **Validação:** suíte completa com 1667 aprovados e 1 pulado (sem os 3 testes de tempo da bateria), com as leituras novas registradas em `CONECTORES.md`. Desktop aberto com pasta descartável. Não executados: a janela *Tree of alerts* conferida na tela e as contagens contra Nagios ou Zabbix reais.
- **Hipóteses de causa raiz (7D: B-085) e ligação manual nos mapas (7E: parte do B-148):**
  - **Hipóteses:** a aba *Context* do incidente lista causas possíveis por regras fixas, cada uma com sinais e o que pesa contra, e diz o que falta saber. Nada é feito por elas. O analista marca *Right* ou *Wrong*, com nota; a recusada vai para o fim.
  - **Mapas:** *Link...* liga um elemento ao host ou serviço como o monitor o chama, guardando o nome original do NagVis.
  - **Validação:** suíte completa com 1657 aprovados e 1 pulado (sem os 3 testes de tempo da bateria). Desktop aberto com pasta descartável. Não executados: as janelas *Maps*, *Relations...* e a aba *Context* conferidas na tela, e mapas NagVis reais.
- **Mapas do NagVis e relações no mapa (7E: B-148 e B-150, em parte):**
  - **Importação:** *Maps...* no menu importa o `.cfg` do NagVis com fundo PNG ou JPG da mesma pasta. O arquivo é lido como texto; a imagem é conferida pelos bytes, tamanho e dimensões; caminho fora da pasta é recusado; o que não é reconhecido aparece no resumo e no rodapé.
  - **Uso:** estados atuais em cada elemento (cor e sinal), atualizados a cada 10 segundos; mapa que contém mapa abre com caminho de volta; ciclo entre mapas é marcado.
  - **Mapa de sistemas:** relação aceita dos monitores liga os sistemas dos dois hosts com linha pontilhada e a origem.
  - **Limites:** sem SVG (decisão do dono), sem ligação manual, grupos sem estado. A topologia do Dynatrace não foi feita: os nomes das relações não estão confirmados na documentação e não há token para conferir.
  - **Validação:** suíte completa com 1657 aprovados e 1 pulado (sem os 3 testes de tempo da bateria). Desktop aberto com pasta descartável. Não executados: as janelas *Maps*, *Relations...* e a aba *Context* conferidas na tela, e mapas NagVis reais.
- **Relações informadas pelos monitores (7E: parte do B-150):**
  - **Leitura:** pai e filho do Nagios 4 (`objectjson.cgi`) e dependências de trigger do Zabbix, só leitura, no máximo uma vez por hora. Chave nova nas configurações, desligada por padrão.
  - **Segurança:** falha na leitura mantém as relações anteriores e mostra o erro e a idade; ciclo é listado e nunca usado.
  - **Aceite:** só a relação aceita em *Incidents > Relations...* segura o aviso do filho quando o pai está fora do ar, com os limites de hoje (nunca P1, no máximo 1 hora, liberado se piorar) e o motivo no alerta.
  - **Limites:** a relação não aparece no mapa de sistemas; Dynatrace fica de fora. Decisões do dono: B-149 (OCR) adiado; ordem B-150 e depois B-148; mapas NagVis com fundo PNG/JPG, sem SVG nesta rodada.
  - **Validação:** suíte completa com 1643 aprovados e 1 pulado (sem os 3 testes de tempo da bateria), depois de registrar as leituras novas em `CONECTORES.md`; 7 testes novos. Desktop aberto com pasta descartável. Não executados: leitura contra Nagios ou Zabbix reais e a janela *Relations...* conferida na tela.
- **Etapa por incidente (8E: parte do B-145):** decisão do dono: a etapa fica ao lado dos estados do incidente (*in treatment*, *closed*), sem substituí-los nem mudar as etapas dos alertas. Coluna *Stage* e seletor na janela *Incidents*; incidentes antigos começam em *New*. Validação: 30 testes de incidentes, suíte completa e desktop aberto com pasta descartável. Não executado: conferência da janela na tela.
- **Etapas por monitor (8E: parte do B-145):** com mais de um monitor, o dashboard mostra quantos alertas cada um tem em cada etapa, por exemplo *New 3 (zbx 2, nag 1)*. Validação: 17 testes do arquivo e suíte completa.
- **Alertas sem atendimento (8E: parte do B-145):** o dashboard mostra, por prioridade, quantos alertas seguem na etapa nova sem reconhecimento nem downtime, e há quanto tempo está o mais antigo, pela duração informada pelo monitor. Validação: 16 testes do arquivo e suíte completa. A etapa por incidente aguarda decisão do dono.
- **Regras globais de triagem (8E: B-146):**
  - **Uma lista só:** *Triage rules...* no menu. Cada regra tem um efeito: ocultar na tabela, não avisar, não abrir chamado automático ou não rodar script automático. Um efeito nunca traz outro, e nada vai para o monitor.
  - **Ordem previsível:** lida de cima para baixo; a primeira que serve decide, e uma regra *allow* acima abre exceção. Cada regra exige motivo, guarda autor e pode ter fim; regra vencida não faz nada e é listada.
  - **Condições:** cliente, ambiente, monitor, grupo, host, serviço, estados, prioridade e duração mínima. O que não se sabe nunca serve.
  - **Transparência:** prévia com os alertas atuais, sem mudar nada; motivo no painel de detalhes; total oculto na barra superior e no dashboard. Arquivo quebrado não oculta nada.
  - **Limites:** o efeito de chamado fica guardado até existir abertura automática (6G). A prévia não usa o histórico.
  - **Validação:** suíte completa com 1632 aprovados, 1 pulado e as mesmas 3 falhas de tempo do commit anterior, com o notebook na bateria. 13 testes novos. Desktop aberto com pasta descartável. Não executados: a janela *Triage rules* conferida na tela, teste do efeito de aviso pelo Telegram real e Linux.
- **Clientes e etapas de atendimento (8E: B-151, B-145 em parte):**
  - **Clientes:** aba *Customers* em *Systems*. Um sistema pode pertencer a um cliente, e um cliente pode ficar com monitores inteiros. Nome igual em clientes diferentes não se junta; o id não muda quando o nome muda. Alerta com cliente duvidoso fica sem cliente, com o motivo. Catálogos antigos abrem sem mudança.
  - **Etapas:** *Stage...* no menu do alerta: novo, visto, em atendimento, aguardando, em validação e concluído. Guarda quem viu primeiro e quando. Voltar a novo exige motivo. Nada vai para o monitor, nada é reconhecido, e concluído não encerra o problema; a próxima ocorrência volta como nova.
  - **Onde aparece:** colunas *Stage* e *Customer* (ocultas por padrão), painel de detalhes, pesquisa, timeline, `agent_actions.log` e contagens no dashboard.
  - **Fica para depois:** regras globais de triagem (B-146) e o restante do B-145 (etapa por incidente e tempo sem atendimento).
  - **Validação:** suíte completa com 1617 aprovados, 1 pulado e 3 falhas de tempo, com o notebook na bateria; as mesmas 3 falham no commit anterior. 15 testes novos. Desktop aberto com pasta descartável. Não executados: a janela *Stage* e a aba *Customers* conferidas na tela, Linux e uso prolongado.
- **Catálogo de sistemas de chamados (só documentação):** dez sistemas descritos em [ITSM-CATALOGO.md](ITSM-CATALOGO.md): API, autenticação, estados, onde guardar a marca, nota interna e cuidados. Sete itens novos (B-158 a B-164, pacote 6I) e extensões em B-072, B-073 e B-141 ([D37](DECISOES.md#d37--catálogo-de-sistemas-de-chamados-2026-12-18)). Nenhum código mudou e nenhum adaptador foi autorizado.

## 2026-12-17

- **Contrato ITSM, escrita confirmada e saúde das integrações (6F: B-140, B-142, B-157):**
  - **Contrato:** base comum para qualquer sistema de chamados, com capacidades declaradas, chamado identificado por plataforma, instância e ID, estado normalizado ao lado do nativo e nada permitido por padrão. Estado nativo desconhecido nunca conta como resolvido.
  - **Escrita confirmada:** cada escrita é gravada antes do envio, leva uma marca e só vale depois de relida. Resposta perdida é procurada antes de qualquer nova tentativa; recusa nunca é repetida.
  - **Saúde das integrações:** canais, armazenamento, serviços locais e ITSM com último sucesso, latência e erro sanitizado. Aparece em `GET /v1/health` (API 1.2), no `heartbeat.json`, em *Settings* e no dashboard. Integração desligada não conta como falha.
  - **Sem adaptador real:** nenhum sistema de chamados é usado ainda; tudo foi testado com sistema simulado. O GLPI (B-141) depende da versão e da instância de teste.
  - **Validação:** suíte completa com 1604 aprovados e 1 pulado; 27 testes novos. Não executados: sistema de chamados real, Linux e uso prolongado.
- **Benchmark complementar (só documentação):** as 36 melhorias NV01 a NV36 foram comparadas com o backlog e ligadas a 18 itens novos (B-140 a B-157) e a extensões de itens existentes ([matriz](RASTREABILIDADE.md#nv--benchmark-complementar), [D36](DECISOES.md#d36--benchmark-complementar-2026-12-17)). Nenhum código mudou e nenhum pacote foi autorizado.
- **Revisão geral (só documentação):** Git, CI, estados e textos conferidos contra o código do commit `64c35e2c`. Corrigidas informações antigas em arquitetura, roadmap, pacotes, rastreabilidade, segurança e guia do usuário, que agora instala as versões testadas.
- **Núcleo sem janela e API (B-122, B-123):**
  - **Sem janela:** `python nagstamon_headless.py [pasta]` coleta e mantém API, Telegram, webhook, automação e avisos, sem Qt. O desktop não mudou e não depende dele.
  - **API local:** contrato publicado em OpenAPI, saúde, paginação, erros com código e limites declarados.
  - **Token só de leitura:** em `agent_api_read.json`, para programas que nunca devem agir.
  - **Correção:** durante uma coleta, a API e o Telegram podiam ler uma lista incompleta de problemas; agora leem sempre a última completa.
  - **Filtro inválido:** `min_severity` desconhecido devolvia tudo; agora é recusado.
  - **Validação:** suíte completa com 1571 aprovados, 1 pulado e 3 falhas de limite de tempo, com o notebook na bateria: dois testes de mensagens longas falham igual no commit anterior, e os três tinham passado na execução anterior. Desktop aberto com pasta descartável. Não executados: monitores reais, Linux e uso prolongado. O CI do commit `64c35e2c` passou: 1574 aprovados e 1 pulado.
- **Plantão, mapa, deploys e encadeamento (B-094, B-096, B-100, B-101, B-109):**
  - **Plantão:** janela *On call* com calendário de 14 dias, escalas, pessoas, ausências e substituições. Trata fuso, horário de verão, feriados e reserva; as lacunas aparecem em negrito.
  - **Escalonamento:** avisa níveis pelo Telegram quando ninguém assume o alerta no prazo. Para com reconhecimento, responsável ou downtime. Desligado por padrão, com modo de simulação.
  - **Passos encadeados:** *Approve from here on...* mostra todas as ações e, depois de uma confirmação, executa uma após a outra. Para em falha ou resultado desconhecido; só desfaz o que o runbook disser como.
  - **Parâmetros com tipo:** texto, número ou sim/não.
  - **Mapa:** aba *Map* em *Systems*, com zoom, foco em um sistema e ciclos tratados.
  - **Deploys:** um programa do mesmo computador informa serviço, versão e ambiente. Aparecem na timeline e no incidente, sem apontar causa.
  - **Compatibilidade:** runbooks já liberados continuam liberados.
  - **Validação:** suíte completa (1545 aprovados, 1 pulado). Monitor, relógio e emissor simulados; capturas nos temas NOC e clássico. Não executados: teste manual do dono, bot real do Telegram, CI/CD real e ações em monitor real.
- **Runbooks e entrada de alertas (B-069 a B-071, B-106 a B-108, B-115):**
  - **Runbooks:** janela *Runbooks*, no menu e em cada alerta. Procedimentos com versões, parâmetros e ações permitidas; importa e exporta JSON. Abrir, importar ou escolher nunca executa.
  - **Aprovação:** cada passo mostra exatamente o que será feito e vale uma vez, por 5 minutos. Se o alerta, o script ou a versão mudar, é recusada. Por padrão os runbooks só são lidos.
  - **Diagnóstico:** reúne estado, host, comentários, histórico e sistema, só com leitura, e fica guardado no incidente.
  - **Editor de regras:** *Settings → Automation → Edit automation rules*. Muda só o que foi alterado, mantém comentários e mostra quais alertas a regra pegaria. Novo gatilho `manual`, só para runbooks.
  - **Entrada de alertas:** tipo de monitor *External*, que recebe alertas assinados de outros programas do mesmo computador. Desligada por padrão.
  - **Eventos:** um programa pode pedir a coleta antecipada de um monitor, sem substituir a periódica.
  - **Coleta:** pedido feito durante uma coleta em andamento se perdia; agora outra começa em seguida.
  - **Validação:** suíte completa (1464 aprovados, 1 pulado). Emissor local simulado e capturas nos temas NOC e clássico. Não executados: teste manual do dono, emissor real e ações em monitor real.
- **Autor na barra superior:** `by: José Wilson` antes da pesquisa, com link para o repositório do fork. Some primeiro quando a janela é estreita.
- **Sistemas e incidentes (B-083, B-084, B-086, B-087, B-089, B-091, B-093 a B-095, B-097, B-098, B-103 a B-105):**
  - **Catálogo:** janela *Systems* com sistemas, ambientes, donos, tags, processos, dependências, contatos, mudanças e checklists; importa e exporta JSON. A aba *Check* mostra conflitos e alertas sem sistema.
  - **Incidentes:** janela *Incidents* junta alertas do mesmo sistema, de vários monitores, e diz o motivo. Dá para unir, separar, marcar em tratamento e fechar. As tabelas de alertas não mudam.
  - **Contexto:** contatos, dependências, processos afetados, mudanças no mesmo horário e incidentes parecidos.
  - **Tempestade e espera pela causa:** avisos de Telegram e webhook são agrupados, ou esperam até 1 hora quando o sistema do qual dependem não funciona. Desligados por padrão; P1 nunca espera.
  - **Documentos:** checklist com evidência, revisão pós-incidente com versões e comunicado que só sai depois de aprovado.
  - **Colunas:** *System* e *Tags*, ocultas. Com *Tags* visível, a consulta `trigger.get` do Zabbix pede também as tags.
  - **Tema NOC:** caixas de seleção dentro de tabelas ganham borda; desmarcadas, não apareciam.
  - **Validação:** suíte completa (1339 aprovados, 1 pulado). Capturas nos temas NOC e clássico. Não executados: teste manual do dono, Telegram e monitores reais.

## 2026-12-16

- **Entregas, responsável e passagem de turno (B-010, B-066 a B-068, B-099, B-102):**
  - **Fila de notificações:** mensagens do Telegram e do webhook ficam em `deliveries.sqlite3` até serem entregues. Falha é tentada de novo, com espera crescente, até 8 vezes ou 60 minutos. Antes, a mensagem do Telegram que falhava se perdia. Janela *Sent notifications* no menu.
  - **Webhook:** cada mudança de alerta sai como JSON por HTTPS, com ID, horário e assinatura opcional. Desligado por padrão, com teste em *Integrations*.
  - **Lembretes:** repetem o aviso de quem não foi reconhecido, por prioridade, com intervalo e teto. Desligados.
  - **Agrupamento:** uma rajada vira um grupo; crítico ou pior nunca espera. Desligado.
  - **Responsável:** assumir e repassar alertas, só neste computador, com registro.
  - **Passagem de turno:** a partir do relatório de turno, todos os alertas abertos com responsável, última ação, próximo passo e prazo, exportados em CSV, JSON ou PDF.
  - **Configurações:** a aba *Integrations* passa a rolar, para caber em telas pequenas.
  - **Validação:** suíte completa (1272 aprovados, 1 pulado). Webhook conferido contra servidor local simulado. Capturas nos temas NOC e clássico. Não executados: teste manual do dono, destino real de webhook, bot real do Telegram e monitores reais.
- **Automação governada e alertas instáveis (B-110 a B-113, B-062, B-088):**
  - **Execuções:** cada script tem ID, origem, comando, etapas, saída mascarada e vínculo com o incidente. Janela *Automation runs* no menu. O que estava em andamento quando o Nagstamon fechou vira "desconhecido".
  - **O alerta acabou?** `verify_seconds` espera o monitor confirmar; saída zero com o alerta ainda aberto aparece como não resolvido. `recheck_after` pede a nova checagem pelo mesmo caminho das outras ações.
  - **Pausa após falhas:** `breaker_failures` pausa a regra só para aquele alerta. Depois do prazo, uma única tentativa decide. *End pause* encerra antes e fica registrado.
  - **Limites:** por monitor, por alerta e por tempo de espera na fila.
  - **Indicadores:** linha no dashboard, separando script que funcionou de alerta recuperado.
  - **Alertas instáveis:** marca própria para alertas que vão e voltam, em qualquer monitor. Opção em *Display*, desligada.
  - **Regras existentes:** nada muda sem as novas opções; só o registro das execuções é automático.
  - **Validação:** suíte completa (1214 aprovados, 1 pulado). Capturas nos temas NOC e clássico. Não executados: teste manual do dono, monitores reais e recheck após script em monitor real.
- **Seis itens sem dependência do dono (B-011, B-063, B-064, B-065, B-009, B-132):**
  - **Simulação de regras:** `dry_run`, por regra ou geral, grava o comando no `automation.log` e não inicia nada.
  - **Token do Zabbix:** campo *API token* com ajuda. Token inválido, vencido, ausente, sem permissão ou em Zabbix antigo têm mensagens próprias. O conector problem based passa a aceitar token.
  - **Severidade e problemas do Zabbix:** fechar o último de vários problemas da mesma trigger escondia os outros; corrigido. O mesmo vale para reconhecer só o último.
  - **Sessão encerrada:** o problem based não voltava a coletar quando o Zabbix encerrava a sessão; agora entra de novo.
  - **Volume:** lotes por endpoint; o problem based deixa de fazer uma consulta por trigger. Falha no meio mantém a coleta anterior.
  - **Arquivos para outros programas:** `status.json` e `events.jsonl`, desligados por padrão.
  - **Contratos:** [CONECTORES.md](CONECTORES.md), conferido contra o código por teste.
  - **Correção no diálogo do servidor:** usuário e senha reapareciam com Kerberos e Bearer.
  - **Validação:** suíte completa (1162 aprovados, 1 pulado). Os dois conectores conferidos em Zabbix 7.0.32 e 7.4.16 de laboratório. Capturas nos temas NOC e clássico. Não executados: teste manual do dono, monitores reais, Zabbix anterior ao 7.0 em servidor real e disco realmente cheio.
- **Pacote 5D (B-060, B-056):**
  - **Dashboard:** janela separada, aberta pelo menu, que não bloqueia as outras. Mostra os alertas ativos por prioridade, severidade e monitor, ao vivo. O clique num número lista os alertas dele, e o clique no alerta abre os eventos.
  - **Histórico:** volume, tempos de resposta, recorrência e percentual observado, recalculados a cada 5 minutos. Os números vêm das mesmas funções dos relatórios.
  - **Heatmap:** alertas novos ou reconhecimentos por dia da semana e hora, em hora local ou UTC. Hora não observada é hachurada, nunca zero; o que chegou numa lacuna é contado à parte.
  - **Validação:** suíte completa (1071 aprovados, 1 pulado). Capturas nos temas NOC e clássico. Com 5 mil alertas, a parte ao vivo leva cerca de 30 ms; com 30 mil incidentes simulados, 12 semanas de histórico levam 6 segundos, fora da thread da janela. Não executados: teste manual do dono e monitores reais.
- **Pacote 5B (B-055):**
  - **Recorrência:** ranking por alerta, host, serviço e monitor. Conta reaparições, nunca coletas, mudanças de estado ou mensagens; alerta que já existia quando a observação começou fica de fora, com aviso. O clique no host abre os eventos.
  - **Cobertura:** o histórico passa a guardar quando cada monitor foi observado. Todo relatório mostra o percentual e as lacunas. O banco migra sozinho, com cópia; o tempo anterior à migração conta como não observado.
- **Pacote 5C (B-052 a B-054, B-057 a B-059):**
  - **Prioridade:** coluna opcional P1 a P5, por impacto (regras do usuário) e urgência (severidade). Ajuste manual com justificativa obrigatória, até o alerta acabar. A severidade não muda, nem as notificações.
  - **SLA:** coluna opcional com o tempo restante para reconhecer e resolver, por prioridade, 24x7 ou no horário de atendimento, com feriados. Sem prazo definido, não há contagem. Downtime só pausa por opção.
  - **Relatórios:** janela *Reports* com turno, recorrência, tempos de resposta (média e mediana) e disponibilidade, em período livre. Exporta CSV, JSON e PDF, sem mensagens nem comentários.
  - **Validação:** suíte completa (1056 aprovados, 1 pulado). Com 30 mil incidentes simulados em 90 dias, cada relatório leva de 2 a 7 segundos, fora da thread da janela. Capturas nos temas NOC e clássico e um PDF conferidos. Não executados: teste manual do dono e monitores reais.
- **Primeira execução do CI:** auditoria aprovada e 1 falha em 988 testes. A causa era o teste `test_search_dialog`, que não esperava a gravação num disco lento; reproduzida e corrigida no teste.
- **Pacote 5A (B-048 a B-051):**
  - **Histórico:** banco local com início, mudanças, reconhecimento, downtime, ações e fim de cada alerta. Continua após reiniciar, sem duplicar; arquivo corrompido é separado e recriado, com aviso.
  - **Timeline:** seção no painel de detalhes, com o horário do monitor e o da observação, autor e resultado das ações e intervalos não observados. Tratativas e chamados ainda não existem no aplicativo.
  - **Pesquisa:** janela *History*, por texto, monitor e período, em páginas de 100.
  - **Mensagem alterada:** marca na tabela por 1 hora; notificar é opcional. O *Recheck all* não entra na timeline.
  - **Configurações:** aba *History* com retenção, tamanho, cópia, restauração e exclusão.
  - **Validação:** suíte completa (985 aprovados, 1 pulado e 2 falhas) e capturas nos temas NOC e clássico. As 2 falhas são o limite de 3 s de `test_lines_per_message` e ocorrem igual no commit anterior, na mesma máquina; a causa da lentidão não foi investigada. Não executados: teste manual do dono, monitores reais, disco realmente cheio (simulado por erro do SQLite) e unidade de rede mapeada.
- **Pacote 4B (B-007, B-038 a B-042, B-044, B-045):**
  - **Detalhes:** painel lateral opcional, desligado por padrão, que segue o alerta selecionado e não consulta a rede. Com ele aberto, o clique esquerdo só seleciona; o menu fica no botão direito.
  - **Snooze:** oculta e silencia um alerta por até 7 dias, só neste Nagstamon. Volta ao vencer, ao agravar ou como problema novo após se resolver. A barra superior, a tela *OK* e a barra de estado dizem quantos há.
  - **Fixar:** alerta no topo da tabela do monitor, com marca nos dois temas.
  - **Favoritos e workspaces:** filtros e arranjos da janela com nome. Monitor oculto por um workspace continua sendo consultado, contado e notificado.
  - **Atalhos:** aba *Shortcuts*, com detecção de conflito; o recheck por tecla pede confirmação.
  - **Mensagens longas:** de 1 a 5 linhas por alerta. O tooltip mostra o texto como veio, sem interpretar HTML, e cortado em 1500 caracteres; o painel mostra tudo.
  - **Correção achada no caminho:** a tela de configurações só lia os filtros ao iniciar o programa; agora lê cada vez que abre, e campos alterados e cancelados não voltam.
  - **Validação:** suíte completa (927 aprovados, 1 pulado e 1 falha num teste novo de largura; corrigido só o teste, o arquivo dele passou inteiro) e capturas nos temas NOC e clássico. Não executados: teste manual do dono, monitores reais e bandeja real.
- **Pacote 4A (B-034, B-036, B-037, B-043, B-046):**
  - **Pesquisa:** campo na barra superior para todos os monitores (Ctrl+F), com a quantidade de alertas ocultos sempre visível. Com 5 mil linhas, cerca de 10 ms; as colunas e a janela não mudam de tamanho enquanto se digita.
  - **Filtros:** ocultar por duração e por tentativas, com operador e unidade, em hosts e serviços. Alerta sem valor legível nunca é oculto; o de tentativas ignora Zabbix e Dynatrace, que não as têm.
  - **Comentários:** coluna opcional, desligada por padrão, e janela com a lista completa, em Nagios, Zabbix e Zabbix (problem based). A tabela aparece antes; "sem comentário", "indisponível" e "sem suporte" são distintos.
  - **Seleção e foco:** seguem o alerta, não a linha. Com o menu aberto, a tabela espera; antes, o clique podia cair em outro alerta.
  - **Validação:** suíte completa (821 aprovados, 1 pulado), capturas nos temas NOC e clássico comparadas com a base e comentários lidos em Nagios 4.5.11 e 4.5.15 e Zabbix 7.0 e 7.4 do laboratório. Não executados: teste manual do dono, Zabbix anterior ao 7.0 e bandeja real.

## 2026-12-15

- **Pacote 2E, verificação (B-006):** laboratório local com Nagios 4.5.11 e 4.5.15 e Zabbix 7.0 e 7.4. Cinco falhas viraram os itens B-134 a B-138; a [matriz](BASELINE.md#compatibilidade-com-versões-dos-monitores) tem o resultado por versão. Pendentes: Telegram com bot real (B-013) e Nagios XI.
- **Pacote 2E, correções (B-134 a B-138):**
  - **Nagios 4.5.12 ou mais novo:** reconhecimento, downtime, recheck e envio de resultado devolvem o cookie exigido; a falta dele aparece como recusa, não como "desconhecido".
  - **Zabbix:** downtime com o ID do host no formato de cada versão; agentes e Telegram agem pelo nome listado; trigger sem itens não derruba a coleta.
  - **Zabbix (problem based):** volta a coletar no 7.4.
  - **Validação:** laboratório local com as quatro versões e suíte completa (748 aprovados, 1 pulado). Não executados: build, janela clicada à mão e monitores de produção.
  - **Downtime no Zabbix (B-139):** vale só para o problema escolhido, começa na hora e termina no fim pedido. A tabela marca como em downtime só o que o Zabbix suprimiu. Exige Zabbix 6.2 ou mais novo.
- **Pacote 3A (B-003, B-032, B-033):**
  - **CI do fork:** `fork-ci.yml` roda no Windows a mesma suíte local, com as mesmas versões, e audita as dependências. Só tem permissão de leitura.
  - **Workflows herdados:** os de build do projeto oficial foram removidos; publicariam no registro de lá.
  - **Dependências:** versões testadas fixadas em `windows-lock.txt`; Dependabot mensal.
- **Instaladores removidos (pedido do dono, D23):** scripts de build, arquivos de empacotamento de todas as plataformas, `setup.py` e PyInstaller. O fork roda pelo código-fonte, e o pacote 3B passou para o fim.
- **Tela de downtime (pedido do dono):** editar a data de fim atualiza a duração, e a duração continua atualizando o fim. Mudar o início desloca o fim e mantém a duração. O formato de data do Zabbix, sem segundos, passou a ser reconhecido; antes, a duração era ignorada nele, inclusive por agentes e Telegram.

## 2026-12-14

- **Pacote 2D (B-022, B-027, B-028):**
  - **Comando sem resposta:** um reconhecimento ou downtime cujo resultado ficou desconhecido não é reenviado por agente, Telegram ou downtime automático. A coleta seguinte confere no monitor e registra no log se foi aplicado. Comandos para o mesmo alvo saem um de cada vez.
  - **Heartbeat:** opção nova em *Integrations*, *Health*, desligada por padrão: `heartbeat.json` mostra se o processo vive e se cada servidor coleta.
  - **Watchdog:** coleta parada por 5 min é recriada sem travar a janela, até 3 vezes com espera crescente; depois fica só o aviso. Desligável na mesma aba.
  - Testes: 713 passaram e 1 foi pulado, em duas rodadas completas. Em 2026-12-14, o dono ligou o heartbeat com Nagios real pelo código-fonte, e o arquivo mostrou a coleta em dia. Não executados: build, watchdog e comando sem resposta em uso real, e lint.
- **Pacote 2C (B-025, B-026):**
  - **Sair:** todas as tarefas recebem o aviso juntas e têm 3 segundos no total. Com 20 monitores presos, a saída caiu de 60 s para menos de 4,5 s. O processo não trava mais ao terminar no Windows. A API dos agentes apaga o arquivo de acesso; comandos e scripts em andamento podem terminar e ser registrados.
  - **Reconfigurar:** editar ou remover um monitor preso, ou mudar o modo de exibição, não congela mais a janela. O monitor editado volta a atualizar o ícone da bandeja, e remover o último limpa o erro.
  - **Sem crash:** um comando da janela que falha mostra *Action failed* em vez de derrubar o aplicativo. Notificação de monitor recém-removido também não derruba mais.
  - Testes: 695 passaram e 1 foi pulado (só Linux e macOS), em três rodadas completas, sem a trava intermitente de antes. Em 2026-12-14, o dono testou pelo código-fonte com Nagios real: editar o monitor e sair funcionaram. Não executados: build e lint.
- **Pacote 2B (B-023, B-133):**
  - **Isolamento:** o conector *Zabbix (problem based)* ganhou tempo limite; antes podia esperar para sempre. Um erro inesperado não encerra mais a coleta daquele monitor, e falha ao processar os dados mantém os últimos alertas válidos. *Recheck all* para na primeira falha de conexão.
  - **Espera em falha:** o intervalo dobra a cada falha seguida, até 5 minutos, e volta ao normal no primeiro sucesso. *Refresh* consulta na hora. `Retry-After` é respeitado até 15 minutos.
  - **Login recusado:** a senha salva é tentada de novo a cada 15 minutos, para recuperar sozinho sem bloquear a conta. Erro do servidor (5xx) não pede mais senha.
  - **Conexões:** resposta limitada a 64 MB e 120 segundos. **Atenção:** monitor que redireciona para outro nome de servidor passa a dar erro; é preciso configurar o endereço final. Login web, ECP e Kerberos continuam seguindo o redirecionamento.
  - Testes: 681 passaram, 1 pulado (só Linux e macOS), em duas rodadas completas. Depois, o dono testou pelo código-fonte com um Nagios real e confirmou o funcionamento. Não executados: build, Zabbix e Dynatrace reais, login único real e lint.
- **Pacote 1D (B-002, B-005, B-021):**
  - **Crítico durante o downtime noturno:** quando um serviço em downtime automático por `WARNING` vira `CRITICAL`, o alerta aparece marcado na tabela, mesmo com o filtro de manutenção ligado, e o aplicativo notifica (inclusive no Telegram). O downtime no Nagios não muda. Crítico coberto por GMUD continua silenciado.
  - **Resultado das ações:** API, MCP e Telegram diferenciam confirmada, recusada, desconhecida e cancelada. Antes, qualquer envio aparecia como sucesso. Ação que o conector não oferece é recusada, como recheck no Zabbix.
  - **Downtime automático e GMUD:** falha antes do envio não faz mais perder a janela; há até 3 tentativas. Comando enviado nunca é repetido. O término respeita a virada de horário de verão.
  - **Aba GMUD:** lista os alertas atuais que seriam atingidos e pede confirmação para GMUD acima de 7 dias.
  - Testes: 594 passaram, 1 pulado (só Linux e macOS). Os 3 de `test_modal_dialogs.py` passam isolados, mas na suíte completa às vezes travam ao encerrar; ocorre também no commit de partida (B-025). Não executados: build, monitores reais, bot real e lint.
- **Pacote 1C (B-001, B-017, B-018, B-019, B-020; B-004 parcial):**
  - **Agentes de IA:** *Integrations* permite escolher entre só leitura e leitura com ações. O padrão continua com ações. Pedidos repetidos, em excesso ou vindos de páginas web são recusados. **Atenção:** reinicie o cliente MCP depois de atualizar; o antigo só consegue ler.
  - **Telegram:** é possível limitar quem envia comandos. Só quem pediu a ação pode confirmá-la, e o registro mostra o usuário.
  - **Senhas:** o keyring só é gravado quando algo muda, e as senhas de monitores removidos são apagadas dele. Se o keyring recusar uma senha, o aplicativo não fecha mais: guarda a senha ofuscada e avisa.
  - **Ações e scripts:** o texto de um alerta não consegue mais virar comando. Regras de automação com valor inválido são recusadas, e o tempo limite encerra também os programas abertos pelo script. **Atenção:** nos comandos, caracteres especiais do shell vindos do alerta viram `_`.
  - **Canal de segurança:** o `SECURITY.md` passa a indicar o relato privado do GitHub. Ainda precisa ser ativado no repositório e testado.
  - Conferência do código contra os [requisitos de segurança](SEGURANCA.md#conferência-do-código-2026-12-14).
  - Testes: 554 passaram em duas execuções seguidas e 1 foi pulado (permissões de arquivo, que só se aplica a Linux e macOS). Não executados: build, monitores reais, bot real, cofre real e lint.
- **Pacote 2A (B-024):** quando um monitor não responde, os últimos alertas continuam na tela com o horário da última coleta válida. Antes da primeira coleta o ícone não fica verde, e o erro de um monitor não é mais escondido pela resposta de outro. Resposta inesperada é tratada como erro, não como lista vazia. API local, MCP e Telegram informam o estado e recusam ações em estado incerto.
- **Pacote 1B (B-016):** todas as conexões com os monitores seguem a mesma política de certificado, inclusive o login. A CA personalizada vale também para o Zabbix (problem based), que agora oferece *Fix error* em erro de certificado. CA personalizada sem arquivo usa a validação padrão. A exceção de um monitor não vale para a consulta de versões. A opção de ignorar certificado mostra um aviso ao ser marcada. **Atenção:** monitor com certificado inválido e sem essa opção marcada pode parar de conectar.
- **Pacote 1A (B-015):** senhas, tokens, cookies e cabeçalhos de autenticação são mascarados com `***` em todos os logs, num único ponto (`log_sanitizer.py`). Os dados enviados aos monitores não mudam.
- **Pacote 0A (B-131):** [baseline](BASELINE.md) em `417bd3e1`. São 222 testes, sem falha constante; 3 testes de janela são instáveis, porque o processo às vezes trava ao encerrar. Sem mudança no aplicativo.
- **Auditoria de cobertura e pacotes (só documentação):** os IDs de origem foram comparados por significado, prioridade e critério de aceite, com ajustes registrados na [rastreabilidade](RASTREABILIDADE.md#auditoria-de-cobertura-2026-12-14). As fases foram divididas em [pacotes autorizáveis](PACOTES.md), e o `FORK.md` ganhou a regra de continuidade.
- **Catálogo consolidado (só documentação):** os 139 IDs de origem do dono (forks e PRs, benchmark, complementos técnicos e marca) foram reunidos em 132 itens no [backlog](BACKLOG.md), com [matriz de cobertura e referências](RASTREABILIDADE.md). O [roadmap](ROADMAP.md) ganhou subfases, ordem e gates. Nenhuma implementação, teste ou validação.

## 2026-12-13

- **Planejamento (só documentação):** [visão](VISAO.md), [marca](MARCA.md), [arquitetura](ARQUITETURA.md), [requisitos de segurança](SEGURANCA.md) e [backlog](BACKLOG.md). O roadmap ganhou fases, gates e estados. Inventário por leitura do código em `417bd3e1`, sem mudança no aplicativo.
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
