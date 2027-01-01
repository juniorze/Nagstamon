# Visual novo do DashManage — especificação

> **Estado:** 11A, 11B e 11C feitos em 2026-12-22, autorizados pelo dono; 11D em andamento: a parte automática está feita, falta o roteiro do dono. Em 2027-01-01 ele relatou cerca de uma semana de uso da versão, por ele e pelo time, sem falhas apontadas. Do 11E, o B-172 levou as 20 páginas ao visual novo e o dono decidiu ficar só com ele; o B-173 segue proposto, sem autorização. Itens B-167 a B-173, pacotes em [PACOTES.md](PACOTES.md) e D48, aceita, em [DECISOES.md](DECISOES.md).
>
> As instruções do pedido, no fim deste arquivo, só valem para um pacote autorizado pelo dono. Onde elas divergem do projeto, vale a tabela de divergências abaixo e as regras do [FORK.md](../../FORK.md).

## Resumo
Interface calma e densa para plantões de 8 a 12 horas. Integridade, segurança e legibilidade vêm antes da estética. Base proposta: React, TypeScript, Vite, Tailwind e shadcn/ui, compilados para arquivos locais. Começa só pela página de Alertas, com a atual disponível para comparar e voltar.

| Fase do pedido | Pacote | Itens |
|---|---|---|
| 0 e 1 — diagnóstico e decisão visual | 11A | B-167 |
| 2 — Design System | 11B | B-168 |
| 3 — página piloto | 11C | B-169, B-170 |
| 4 — homologação | 11D | B-171 |
| 5 — expansão | 11E | B-172 |
| fora do pedido: mesma visão na janela | 11E | B-173 |

## Divergências entre o pedido e o projeto
Achadas por leitura do código em 2026-12-21; o 11A confirma.

| O pedido supõe | Como é hoje | Consequência |
|---|---|---|
| O DashManage usa SSE, que deve ser preservado | A página consulta `/api/status` a cada 5 segundos. O SSE existe só na API local (`/v1/events`), que recusa navegadores de propósito | Tempo real exigia mudar o servidor da página: feito no B-170, com `/api/stream` próprio. A página anterior continua perguntando a cada 5 segundos |
| Preferências no navegador | A porta muda a cada abertura, e o navegador separa os dados por porta; a regra atual proíbe `localStorage` | Preferências ficam no Nagstamon: feito no B-170 |
| Fontes locais empacotadas | A política de conteúdo não libera fontes (`default-src 'none'`, sem `font-src`) | Fonte do sistema no piloto; fonte própria exigiria `font-src 'self'`, a autorizar |
| Bibliotecas compatíveis com a política de conteúdo | `style-src 'self'` recusa blocos `<style>` e atributos `style` criados por HTML | Testar Motion, ECharts, React Flow e os componentes de base antes de adotar; trocar a que não funcionar |
| Arquivos gerados pelo Vite servidos direto | O servidor só entrega uma lista fixa de arquivos | A lista passa a vir do build, sem abrir a pasta inteira |
| Nada de Node.js para o usuário final | Hoje o aplicativo é usado pelo código-fonte, e o instalador é o último passo (D23) | Os arquivos gerados ficam no repositório, e o CI confere se correspondem ao código |
| Estados do Nagios | Há também os do Zabbix e outros: `DISASTER`, `HIGH`, `AVERAGE` e `INFORMATION` | Os tokens de severidade cobrem todos, sem converter um no outro |
| Totais de hosts e serviços monitorados | A página recebe os alertas abertos; contagens saudáveis dependem do inventário opcional e do conector (B-035) | Mostrar o total só quando existir; nunca estimar |
| 10 mil registros | Cada consulta devolve a lista completa; uma ação aceita até 200 alertas | Medir no 11A; o limite de ação continua |
| Skill ADAPT UI e sites de referência | A skill não está disponível, e os sites não foram consultados | Verificar no 11A; nada depende deles |
| Teste com Playwright | Não é dependência do projeto | Não foi preciso: um Chromium de teste, controlado direto pelo Node, bastou no 11D |
| "Sem framework web" pode ser revisto | Regra do B-046, da D47 e do roadmap | D48, só como proposta |

## Escolhas já indicadas pela análise
- **Dependências por necessidade:** o piloto precisa de React, TypeScript, Vite, Tailwind, shadcn/ui, ícones, tabela com virtualização e busca por comando. ECharts, React Flow, Motion e painéis arrastáveis esperam o B-172.
- **Uma biblioteca por função:** `react-grid-layout` ou `dnd-kit`, nunca as duas, e só se painéis arrastáveis fizerem falta.
- **Vidro:** fora de tabela, alerta, log e formulário. Se custar desempenho ou contraste, sai.
- **Piloto com dois temas,** claro e escuro, mais densidade e redução de efeitos. Night Shift e High Contrast ficam no B-172; contraste e redução de movimento valem desde o piloto.
- **Textos da tela em inglês,** como no resto do aplicativo.

## Resultado do 11A (2026-12-22)
**Escolha do dono:** moldura da proposta C (calma, com vidro seletivo) e tabela da proposta B (densa, sólida, uma linha por alerta).

Página atual, medida em 1440x900 com alertas fictícios, no Chromium do aplicativo e no servidor real:

| Alertas | Dados por consulta | Resposta | Montar a tela | CPU do Nagstamon, de um núcleo |
|---|---|---|---|---|
| 28 | 14 KB | 8 ms | 11 ms | menos de 1% |
| 1.002 | 480 KB | 42 ms | 62 ms | 1,3% |
| 10.002 | 4,8 MB | 223 ms | 50 ms, só 500 linhas | 4,3% |

**Diagnóstico:** velocidade não é o problema. Só 12 alertas cabem na tela; linhas críticas são todas vermelhas; o detalhe cobre a lista; só os 500 primeiros são listados; nada marca o que é novo; todas as linhas são refeitas a cada 5 segundos.

**Matriz** (notas de 1 a 5, avaliação de quem implementou, sem teste com operadores):

| Critério | Peso | A Evolução | B Minimalista | C Calma | C com tabela da B |
|---|---|---|---|---|---|
| Ergonomia | 25% | 3,5 | 4 | 4,5 | 4,5 |
| Produtividade | 20% | 3 | 5 | 4,5 | 5 |
| Legibilidade | 20% | 4 | 4 | 4 | 4 |
| Desempenho | 15% | 5 | 5 | 3,5 | 4 |
| Manutenção | 10% | 4 | 4 | 3,5 | 3,5 |
| Identidade | 10% | 2 | 3 | 5 | 4,5 |
| **Total** | | **3,6** | **4,3** | **4,2** | **4,3** |

**Metas para a homologação (11D):**
- pelo menos 20 alertas visíveis em 1440x900 e nenhum inacessível, até 10 mil;
- busca e seleção em até 100 ms;
- atualização sem mudança não refaz linhas nem tira o foco ou a seleção;
- contraste mínimo de 4,5:1 em todas as superfícies;
- 60 minutos aberta sem crescimento contínuo de memória;
- CPU do Nagstamon igual ou menor que a da tabela acima.

O teste das bibliotecas com a política de conteúdo está em [web/README.md](../../web/README.md).

## Resultado do piloto (B-169, 2026-12-22)
**Escolhas de quem implementou, para o dono confirmar no uso:**
- **Lista parada durante o uso:** por 8 segundos depois de mexer na tabela, e no máximo 30, nada muda de lugar. O alerta que acabou fica riscado como *Over*; os totais e o aviso de novidades continuam ao vivo.
- **Novidade:** *New* e *Worse* marcam só o que chegou ou piorou com a página aberta, até o operador olhar. A primeira resposta de um monitor não conta.
- **Ações:** as nove de hoje, sempre com confirmação e com os alvos listados. Um alerta que acabou antes do envio fica de fora, com aviso.
- **Bibliotecas:** só o `cmdk` (MIT) entrou. A ordenação e os grupos couberam em código próprio, sem TanStack Table.

Medido no Chromium do aplicativo, com 10.002 alertas fictícios, em 1440x900: 681 elementos na página, 22 alertas visíveis, busca de 11 a 68 ms, ordenar e agrupar em até 30 ms, nenhuma tarefa acima de 50 ms em 20 segundos de consultas. O Nagstamon usou 13% de um núcleo numa medição única de 20 segundos, feita durante os testes; os 4,3% da tabela acima vieram de outra ferramenta, então os números não se comparam. O 11D mede as duas páginas do mesmo jeito.

## Tempo real e preferências (B-170, 2026-12-22)
O fluxo usa `fetch`, não `EventSource`, que não consegue enviar o cabeçalho próprio exigido em todas as rotas. São no máximo 4 fluxos, porque o navegador abre 6 conexões por página; a quinta página visível consulta a cada 5 segundos. Aba escondida solta o fluxo e, ao voltar, recebe só o que perdeu.

Medido com 10.002 alertas fictícios, no mesmo computador, uma vez cada:

| | Consulta a cada 5 s | Fluxo |
|---|---|---|
| Alerta novo na tela | até 5 s | 0,1 a 0,7 s |
| Dados por mudança de um alerta | 4,9 MB, a lista toda | 465 bytes |
| Dados sem mudança | 4,9 MB a cada 5 s | 32 bytes a cada 10 s; a lista toda, no máximo a cada 30 s, se só os horários mudarem |
| CPU do Nagstamon, sem mudança (2,6% de um núcleo sem página) | 5,5% | 2,6% e 3,6% |

## Homologação (B-171, 2026-12-22)
Feita com alertas fictícios, pela janela real do Nagstamon (sem tela) e um Chromium de teste separado do navegador do usuário. **Não prova uso em plantão:** isso depende do roteiro abaixo.

### Página anterior e nova, nas mesmas condições
10.002 alertas sem mudança, 1440x900, duas rodadas de 20 segundos em ordem alternada. O computador estava ocupado com o teste longo, por isso os valores são maiores que os do 11A; vale a comparação entre as colunas.

| | Sem página | Anterior | Nova |
|---|---|---|---|
| CPU do Nagstamon, de um núcleo | 1,6% e 3,9% | 10,1% e 10,5% | 5,7% e 5,6% |
| CPU da página | — | 6,3% e 5,2% | 1,3% e 0,8% |
| Dados em 20 s | — | 19,6 MB | 0,0 MB |
| Memória da página | — | 4,3 MB, 500 alertas listados | 14,5 MB, todos listados |
| Elementos na página | — | 10.896 | 1.100 |
| Alertas visíveis | — | 12 | 22 |
| Busca, pior de 5 | — | 302 e 279 ms | 52 e 88 ms |

Com todos os alertas mudando a cada 5 segundos, a CPU variou mais entre rodadas iguais do que entre as páginas, então não há conclusão. O que foi contado: o fluxo lia a janela duas vezes por mudança. Corrigido; agora espera o segundo aviso e lê no máximo a cada 5 segundos quando a lista é grande, como a página anterior.

### Metas do 11A
| Meta | Resultado |
|---|---|
| 20 alertas visíveis em 1440x900 | Atendida: 22 |
| Busca em até 100 ms | Atendida: até 88 ms com 10 mil |
| Atualização não tira foco nem seleção | Atendida, também numa rajada de 2 mil mudanças durante busca, ordenação e troca de tema; o total final foi igual ao do Nagstamon |
| Contraste de 4,5:1 | Atendida: mínimo de 5,0:1, medido na imagem, nos dois temas, com lista, detalhe, busca e diálogo |
| 60 minutos sem crescimento contínuo de memória | Atendida: 60 minutos com 1.002 alertas mudando a cada 5 segundos e a página em uso; memória entre 5,6 e 6,8 MB desde o minuto 5 (média de 5,9 no começo e 6,2 no fim), elementos e ouvintes constantes, totais sempre iguais, nenhum erro. Rodou o código anterior às correções desta homologação e à expansão do 11E |
| CPU do Nagstamon igual ou menor | Atendida na comparação sem mudanças |

### Falhas achadas e corrigidas
- **Ampliação:** a 200%, a tabela sumia. Agora a página rola em janelas pequenas ou ampliadas, e a tabela tem ao menos 200 px até 400%.
- **Teclado:** fechar um diálogo perdia o foco. Agora volta ao botão, ou à lista quando o botão não existe mais.
- **Alto contraste do Windows:** a linha ativa e os botões ligados perdiam a marca. Agora têm contorno.
- **Leitura em dobro da janela**, descrita acima.

### Acessibilidade (WCAG 2.2 AA), conferência automática
Passaram: contraste, foco visível em todos os controles, caminho completo só por teclado, foco preso no diálogo e devolvido, nomes de todos os controles, um título principal, alvos de 24 px ou com esse espaço em volta, espaçamento maior de texto e largura de 320 px sem rolagem lateral da página (a tabela rola dentro dela). Isso não é uma certificação: nenhum leitor de tela foi usado.

### As dez heurísticas
| Heurística | Onde aparece |
|---|---|
| Estado do sistema | Conexão, idade da lista e monitores desatualizados sempre à vista |
| Linguagem do plantão | Estados e etapas com os nomes do monitor e do Nagstamon |
| Controle e liberdade | Pausar, limpar filtros, Esc fecha sem enviar, voltar ao padrão |
| Consistência | Mesmas ações, textos e recusas da página anterior, comparadas antes de ela sair |
| Prevenção de erros | Confirmação com os alvos, lista parada durante o uso, envio único |
| Reconhecer em vez de lembrar | Detalhe ao lado da lista, filtros visíveis, dica com o texto completo |
| Eficiência | Ctrl+K, teclado, seleção de vários. Do início ao diálogo de ACK: 5 teclas e o texto da busca |
| Minimalismo | Cor só para severidade; vidro só na moldura |
| Recuperação de erros | Recusa dita por inteiro e por alerta; queda avisada, lista mantida |
| Ajuda | Texto em cada diálogo e estado vazio; guia do usuário |

Avaliação de quem implementou, sem teste com operadores.

### Roteiro do dono
Escolha *Open DashManage* e anote o que atrapalhar. As ações valem no monitor real.
1. **Um plantão inteiro** com a página aberta. No fim, veja se ainda diz *Live* e se o total bate com o da janela do Nagstamon.
2. **Achar e tratar** cinco alertas do começo ao fim. O que atrasou?
3. **Suspender o computador** por alguns minutos com a página aberta. Ao voltar, ela deve dizer *Live* sozinha.
4. **Firefox**, se alguém da equipe usa: abrir, buscar, selecionar, abrir uma ação e cancelar.
5. **Leitor de tela**, se alguém da equipe usa: percorrer a lista e ouvir o detalhe.
6. **Ampliar a 150% e 200%** no seu monitor.

**Decisão do dono em 2026-12-22:** ficar só com o visual novo. O roteiro continua útil para achar o que ajustar.

### Não testado
Firefox, leitor de tela, monitor real, suspensão, 8 a 12 horas e tempo de operadores para achar um incidente.

## Expansão (B-172, 2026-12-22)
O dono pediu a migração de todos os menus e itens de uma vez, antes de aprovar o 11D. *Open DashManage* agora abre o visual novo. No mesmo dia, o dono mandou retirar a página anterior; a última versão com ela é o commit `0c90e9fc`. O endereço da página voltou a ser a raiz, sem `/next/`.

- **Conteúdo:** as 20 páginas do menu. O servidor é o mesmo, então recusas, confirmações, senhas nunca mostradas e registro das ações não mudaram.
- **Novo na tela:** busca em todas as opções de *Settings*, com marca nas abas que têm algo por salvar; o que foi escolhido em *History*, *Reports* e *Settings* fica ao trocar de página.
- **Conferido num Chromium de teste, com dados fictícios:** as 13 páginas de listas têm as mesmas linhas, avisos e botões da anterior; 376 entradas de *Settings* e 12 formulários comparados com o que o Nagstamon informa; criar, editar, excluir, cancelar, salvar, desfazer, padrões, histórico, exportação, passagem de turno, turno e incidentes; sessão perdida e aberta de novo pelo menu; larguras de 320 a 1920 px; contraste mínimo de 5,7:1 nos dois temas; nenhum controle sem nome.
- **Falhas antigas corrigidas:** abrir um alerta em *History* esperava para sempre desde o B-170, porque o fluxo usava o mesmo endereço (agora `/api/stream`); em *Custom actions*, fechar ou manter a janela depois da ação chegava errado e não podia ser salvo.
- **Não testado:** envio real a monitor, Telegram, e-mail e chamados, e os casos da homologação acima.

### Desenhos, gráfico e temas (segunda parte)
Feitos em código próprio, com SVG e HTML. **O ECharts não foi preciso**, então a dúvida sobre a licença deixou de existir; nenhuma biblioteca entrou e a política de conteúdo é a mesma.

- **Systems:** desenho do que cada sistema precisa, como na janela, com o estado dos próprios alertas. Clicar mostra só o que está em volta. Linha tracejada é só sugerida; linhas longas passam pelos vãos, para não parecerem ligar sistemas do caminho.
- **Maps:** o mapa importado com a imagem de fundo, os estados e a navegação entre mapas com volta. Importar e ligar elementos continua na janela.
- **Tree of alerts:** ramos abrem e fecham. Tudo começa aberto.
- **Dashboard:** novos alertas e ACKs por dia, ou por hora nas últimas 24 horas. Período não observado aparece hachurado, nunca como zero, e o que não tem dia conhecido é dito em texto.
- **Tabela equivalente** em todos os desenhos e no gráfico, e uso completo por teclado.
- **Temas:** *Night shift*, com menos luz e sem transparência, e *High contrast*, com texto de 7:1 e bordas de 3:1.
- **No servidor, só leitura:** `/api/map`, `/api/map/picture` e `/api/systems`, com as mesmas conferências das outras, e a contagem por dia em `/api/overview`. A imagem é conferida de novo a cada leitura e só sai da pasta do mapa.
- **Medido num Chromium de teste, com dados fictícios:** contraste mínimo de 5,4:1 no *Night shift* e 11:1 no *High contrast*, em cinco páginas; nada mais largo que a tela em 320 e 720 px; nenhum erro. **Não testado:** mapas e catálogo reais da equipe.

## O que falta decidir
| Decisão | Quando |
|---|---|
| Levar a mesma visão à janela (B-173) | depois da homologação |

## Pedido original do dono
Texto integral, sem alterações.

~~~text
DASHMANAGE — OPERATIONAL CALM UI & FRONTEND ENGINEERING
1. Papel e objetivo
Atue como uma equipe multidisciplinar de especialistas em:

* Principal Frontend Architecture.
* Senior React Engineering.
* UI/UX Design.
* Human Factors Engineering.
* Design Systems.
* Data Visualization.
* Accessibility Engineering.
* Web Performance.
* Application Security.
* NOC, SRE, AIOps e Observabilidade.
* Engenharia de interfaces de missão crítica.

Sua missão é analisar e modernizar a camada visual do DashManage, integrante do fork do Nagstamon, transformando-o em uma plataforma moderna de monitoramento operacional.
A interface será utilizada por profissionais que acompanham ambientes de produção durante plantões prolongados, potencialmente de 8 a 12 horas.
O objetivo não é simplesmente criar uma interface bonita.
O objetivo é construir uma interface operacional capaz de apresentar grandes volumes de informações com clareza, reduzir o esforço cognitivo, preservar a atenção do operador, facilitar a identificação de incidentes e oferecer uma experiência visual confortável durante períodos prolongados.
Adote como direção conceitual:

* Operational Calm UI.
* Enterprise Command Center.
* Low Distraction Design.
* Human-centered Observability.
* Subtle Glassmorphism.
* Selective Liquid Glass.
* High-density Operational Dashboard.

A estética deve servir à operação, nunca o contrário.
2. Ordem obrigatória de prioridades
Considere a seguinte ordem de importância:

1. Integridade das informações.
2. Segurança operacional.
3. Identificação de incidentes.
4. Legibilidade.
5. Ergonomia visual.
6. Produtividade do operador.
7. Acessibilidade.
8. Performance.
9. Consistência e manutenção.
10. Sofisticação estética.

Qualquer recurso visual que comprometa uma prioridade superior deve ser simplificado ou descartado.
Não sacrifique funcionalidades para reproduzir tendências de design.
3. Pesquisa e diagnóstico inicial
Antes de implementar, analise:

* AGENTS.md e instruções do repositório.
* Arquitetura atual do Nagstamon.
* Estrutura do DashManage.
* Servidor HTTP interno em Python.
* Endpoints existentes.
* Contratos de dados.
* Comunicação SSE.
* Ciclo de atualização dos alertas.
* Recursos de autenticação e autorização existentes.
* Sistemas de monitoramento suportados.
* Estrutura de hosts, serviços e estados.
* Componentes visuais existentes.
* Dependências atuais.
* Processo de build, distribuição e empacotamento.

Utilize a skill ADAPT UI, quando disponível, para complementar a análise e a seleção de componentes.
Consulte, quando acessíveis, referências públicas relacionadas a dashboard, navegação, botões, tabelas, gráficos, interações e superfícies de vidro:

* https://codexrui.com/components
* https://topmate.io/code_xr
* Nielsen Norman Group.
* W3C WCAG 2.2.
* Apple Human Interface Guidelines.
* Grafana Design System.
* IBM Carbon Design System.
* Microsoft Fluent Design.
* Google Material Design.
* Laws of UX.

Utilize essas fontes como inspiração conceitual. Não reproduza literalmente interfaces proprietárias.
Caso as referências externas estejam indisponíveis, continue utilizando a documentação local da ADAPT UI e os padrões técnicos conhecidos.
Não torne o funcionamento do DashManage dependente dessas fontes.
4. Contexto arquitetural e restrições críticas
A proposta tecnológica é:

* React.
* TypeScript.
* Vite.
* Tailwind CSS.
* shadcn/ui.
* Lucide React.
* TanStack Table.
* TanStack Virtual.
* Apache ECharts.
* React Flow.
* cmdk.
* Motion.
* dnd-kit ou react-grid-layout.

Utilize somente as dependências efetivamente necessárias.
Não instale simultaneamente bibliotecas que desempenhem a mesma responsabilidade sem justificativa técnica.
Build estático e offline
O frontend deverá ser compilado utilizando o Vite e servido pelo servidor HTTP interno em Python do Nagstamon.
Requisitos:

* Node.js necessário somente para desenvolvimento e build.
* Nenhuma necessidade de Node.js no computador do usuário final.
* Nenhuma dependência de CDN.
* Nenhuma fonte carregada da internet.
* Nenhuma imagem remota obrigatória.
* Nenhuma importação de JavaScript remoto.
* Nenhuma telemetria externa adicionada automaticamente.
* Nenhum serviço de terceiros necessário para renderizar a interface.
* Assets, fontes, ícones, CSS e JavaScript empacotados localmente.
* Compatibilidade com o processo de distribuição existente do Nagstamon.
* Suporte ao caminho base efetivamente utilizado pelo servidor interno.
* Funcionamento da interface mesmo sem acesso à internet pública.

A ausência de internet não significa que fontes de monitoramento externas continuarão acessíveis. Diferencie disponibilidade do frontend e disponibilidade dos servidores monitorados.
Valide o build final servido pelo servidor Python real, e não somente pelo servidor de desenvolvimento do Vite.
Backend e contratos
Preserve:

* Endpoints existentes.
* Fluxo de integração.
* Comunicação SSE.
* Tratamento dos estados.
* Autenticação.
* Autorização.
* Regras de negócio.
* Configurações existentes.
* Integrações com sistemas de monitoramento.
* Fluxos operacionais do Nagstamon.

Não transforme o frontend em fonte autoritativa dos estados dos hosts ou serviços.
Caso alguma alteração no backend seja indispensável, documente a necessidade e solicite autorização.
Mudança arquitetural
A existência de uma decisão anterior estabelecendo que o projeto não utiliza frameworks web deverá ser considerada.
Não substitua silenciosamente essa decisão.
Registre uma Architecture Decision Record, contendo:

* Contexto.
* Decisão proposta.
* Alternativas.
* Benefícios.
* Impactos.
* Riscos.
* Estratégia de migração.
* Estratégia de rollback.

Preserve a interface atual durante a implementação inicial da página piloto.
5. Human Factors Engineering e ergonomia operacional
Projete a interface considerando o uso contínuo durante plantões prolongados.
Priorize:

* Baixa carga cognitiva.
* Estabilidade visual.
* Baixa distração.
* Contraste confortável e suficiente.
* Leitura rápida de informações.
* Redução de deslocamentos desnecessários do olhar.
* Hierarquia visual consistente.
* Reconhecimento de padrões.
* Agrupamento lógico.
* Navegação previsível.
* Acesso rápido às ações operacionais.

Evite:

* Grandes regiões de cores saturadas.
* Fundos animados.
* Partículas.
* Gradientes em movimento.
* Efeitos de cursor em toda a aplicação.
* Animações infinitas.
* Pulsação constante de componentes.
* Mudanças bruscas de luminosidade.
* Reflexos excessivos.
* Informações que mudam continuamente de posição.
* Excesso de transparência.
* Elementos decorativos que competem com alertas.

O dashboard deverá permanecer visualmente calmo quando o ambiente estiver saudável.
Somente eventos relevantes deverão receber destaque adicional.
Não prometa eliminar fadiga visual. Construa mecanismos para reduzir estímulos desnecessários e permita ajustes de acordo com as preferências do operador e o ambiente de trabalho.
6. Leis de UI/UX obrigatórias
Aplique os princípios abaixo de maneira contextualizada.
Lei de Hick
Reduza a complexidade das decisões.

* Apresente ações primárias claras.
* Agrupe ações secundárias em menus contextuais.
* Evite excesso de botões simultâneos.
* Simplifique filtros.
* Evite árvores de navegação desnecessariamente profundas.
* Não esconda ações frequentes apenas para reduzir sua quantidade visual.

Lei de Fitts
Facilite o acesso aos elementos interativos.

* Utilize áreas de interação adequadas.
* Posicione ações frequentes próximas aos dados relacionados.
* Evite alvos pequenos e de difícil seleção.
* Reduza deslocamentos desnecessários do mouse.
* Preserve alternativas por teclado.
* Não modifique a área clicável para produzir efeitos de hover.

Lei de Jakob
Preserve padrões conhecidos de interação.

* Utilize navegação familiar.
* Mantenha convenções de tabelas e filtros.
* Preserve atalhos existentes.
* Utilize ícones reconhecíveis.
* Não reinvente componentes convencionais sem benefício comprovado.

Efeito Von Restorff
Elementos visualmente distintos tendem a receber maior atenção.
Reserve destaques para:

* Novos incidentes relevantes.
* Mudanças de severidade.
* Alertas críticos não reconhecidos.
* Falhas de comunicação com fontes de monitoramento.
* Informações operacionais que exigem ação imediata.

Se todos os componentes possuírem brilho, cores fortes e animações, nenhum deles possuirá destaque efetivo.
Princípios da Gestalt
Aplique:

* Proximidade.
* Similaridade.
* Continuidade.
* Região comum.
* Figura e fundo.
* Fechamento.
* Simplicidade.

Agrupe informações relacionadas por host, serviço, origem, severidade e contexto, utilizando espaçamento, alinhamento e componentes consistentes.
Lei de Tesler
O sistema deve absorver complexidade sempre que possível.
Não transfira ao operador tarefas de interpretação que possam ser apresentadas de forma clara e contextualizada.
Entretanto, preserve o acesso aos dados técnicos originais.
Limiar de Doherty
Forneça feedback visual rápido para interações.
Use aproximadamente 400 ms como referência de responsividade percebida, não como limite universal ou garantia.
Diferencie:

* Ação recebida.
* Processamento.
* Aguardando resposta.
* Operação concluída.
* Operação rejeitada.
* Estado desconhecido.

Nunca simule sucesso antes de receber confirmação real.
Carga cognitiva e reconhecimento
Priorize reconhecimento em vez de memorização.

* Exiba informações necessárias no contexto da tarefa.
* Preserve filtros utilizados.
* Permita consultar detalhes sem trocar de página.
* Não obrigue o operador a memorizar códigos, estados ou posições.
* Utilize nomes e rótulos consistentes.
* Não imponha limites artificiais de itens apenas com base na Lei de Miller.

Progressive Disclosure
Apresente inicialmente as informações necessárias para triagem.
Disponibilize detalhes técnicos adicionais mediante expansão, painel lateral ou navegação contextual.
Não esconda informações essenciais à decisão operacional.
7. Heurísticas de usabilidade de Nielsen
Aplique as dez heurísticas ao DashManage.

1. Visibilidade do estado do sistema.
2. Correspondência entre sistema e contexto operacional real.
3. Controle e liberdade do usuário.
4. Consistência e padronização.
5. Prevenção de erros.
6. Reconhecimento em vez de memorização.
7. Flexibilidade e eficiência.
8. Design estético e minimalista.
9. Identificação, diagnóstico e recuperação de erros.
10. Ajuda e documentação contextual.

Durante a homologação, apresente evidências de como cada heurística foi aplicada às jornadas relevantes.
8. Direção visual — Operational Calm UI
Crie uma identidade visual autoral que combine uma central moderna de operações com materiais discretamente translúcidos.
Utilize três níveis de superfície.
Nível 1 — Operational Surface
Superfícies sólidas ou predominantemente opacas.
Aplicar em:

* Tabelas.
* Logs.
* Alertas.
* Detalhes técnicos.
* Informações críticas.
* Topologias.
* Formulários densos.

Priorize contraste, estabilidade e legibilidade.
Nível 2 — Frosted Glass
Vidro fosco moderado.
Aplicar, quando apropriado, em:

* Shell da aplicação.
* Cards de resumo.
* Painéis de baixa densidade.
* Cabeçalhos.
* Containers de filtros.
* Painéis laterais.
* Modais.

Utilize:

* Backdrop blur moderado.
* Transparência controlada.
* Tint para estabilidade do contraste.
* Bordas suaves.
* Sombras internas discretas.
* Gradientes estáticos pouco perceptíveis.

Nível 3 — Selective Liquid Glass
Aplicar somente quando proporcionar diferenciação visual sem prejudicar a operação.
Considere:

* Barra superior.
* Command palette.
* Seletores de contexto.
* Indicador de navegação ativa.
* Controles secundários.
* Modais específicos.

Utilize reflexos especulares, efeitos de lente e bordas iluminadas discretamente.
Filtros SVG, feDisplacementMap e feSpecularLighting são possibilidades técnicas, não requisitos obrigatórios. Valide o comportamento real nos navegadores suportados; não presuma que reproduzam refração do conteúdo de fundo corretamente.
Descarte o efeito se houver custo excessivo, incompatibilidade ou perda de contraste.
Não utilize Liquid Glass refrativo em linhas de alerta, logs, textos críticos ou grandes superfícies atualizadas continuamente.
9. Sistema cromático para monitoramento
Crie uma paleta de baixa saturação para superfícies comuns.
Evite preto absoluto e branco puro como padrão indiscriminado. Priorize superfícies neutras e diferenças moderadas entre camadas, mantendo contraste suficiente.
Separe rigorosamente:

* Cores de identidade visual.
* Cores decorativas.
* Cores semânticas de severidade.
* Cores de interação.
* Cores de visualização de dados.

Preserve a semântica real dos estados existentes no Nagstamon.
Considere, conforme os contratos efetivos:
Serviços

* OK.
* WARNING.
* CRITICAL.
* UNKNOWN.
* PENDING, quando suportado.

Hosts

* UP.
* DOWN.
* UNREACHABLE.
* PENDING, quando suportado.

Diferencie também, quando disponíveis:

* Acknowledged.
* Scheduled Downtime.
* Unhandled.
* Flapping.
* Stale.
* Disconnected.
* Estados de processamento de ações.

Não confunda UNKNOWN do monitoramento com indisponibilidade da comunicação do frontend.
Não altere estados originais para adequá-los ao design.
Regras de severidade

* CRITICAL: destaque persistente, proporcional à urgência.
* WARNING: destaque intermediário.
* UNKNOWN: estado claramente distinguível.
* OK: apresentação discreta.
* Alertas reconhecidos: indicação visual distinta sem apagar a severidade.
* Downtime: indicação contextual sem simular normalidade.
* Dados desatualizados: sinalização explícita da perda de confiabilidade.

Não utilizar exclusivamente cores para transmitir estados.
Combine cor, rótulo, ícone, padrão visual e contexto.
Evite grandes superfícies vermelhas ou verdes repetidas em milhares de linhas.
Utilize indicadores compactos, marcadores laterais, badges legíveis e pequenas áreas semânticas.
10. Temas e modos de operação
Implemente um Design System capaz de suportar os seguintes modos, conforme viabilidade e aprovação.
Operational Dark
Tema principal sugerido para operações em ambientes de baixa iluminação.

* Background em tons grafite ou slate.
* Superfícies ligeiramente mais claras que o fundo.
* Textos claros sem luminosidade visual excessiva.
* Cores semânticas controladas.
* Vidro discreto.

Soft Light
Tema para ambientes iluminados.

* Fundos cinza-claro ou off-white.
* Superfícies neutras.
* Contraste adequado.
* Evitar grandes áreas excessivamente brilhantes.
* Sombras discretas.

Night Shift
Modo operacional de baixa distração.

* Menor intensidade de elementos decorativos.
* Saturação reduzida nas superfícies não semânticas.
* Transparência reduzida ou configurável.
* Desativação de animações não essenciais.
* Foco nos incidentes relevantes.
* Preservação do contraste e da identificação de severidade.

Não aplique filtros que alterem indiscriminadamente as cores semânticas dos alertas.
High Contrast
Modo voltado à acessibilidade.

* Superfícies predominantemente sólidas.
* Bordas mais definidas.
* Foco visível.
* Redução ou eliminação de transparência.
* Contraste de texto e componentes reforçado.

Permita ajuste independente, quando apropriado, de:

* Tamanho da fonte.
* Densidade das linhas.
* Transparência.
* Animações.
* Intensidade dos efeitos de vidro.
* Preferência de tema.

Não torne todos esses modos requisitos da primeira página piloto.
11. Tipografia e densidade informacional
Priorize fontes locais ou fontes do sistema.
Considere:

* System UI.
* Inter, empacotada localmente.
* Segoe UI, quando disponível.
* Fontes monoespaçadas locais para informações técnicas.

Utilize números tabulares para:

* Contadores.
* Horários.
* Durações.
* Latências.
* Percentuais.
* Métricas.
* Valores comparativos.

Evite fontes ultrafinas e pesos de fonte de difícil leitura.
Utilize como ponto de partida, ajustável após validação:

* Texto principal: 14 a 15 px.
* Texto de tabelas: 13 a 14 px.
* Informações secundárias: 12 a 13 px.
* Títulos de painéis: 15 a 18 px.
* KPIs: 24 a 32 px.

Não trate esses tamanhos como valores absolutos.
Permita densidades:

* Compact.
* Comfortable.
* Expanded.

Não desperdice espaço com cards excessivamente grandes ou cabeçalhos desproporcionais.
Garanta que valores críticos não sejam truncados sem alternativa acessível.
12. Layout operacional
Organize o dashboard priorizando percepção rápida da situação.
Considere a seguinte arquitetura visual:
Barra superior

* Estado geral do sistema.
* Identificação das fontes monitoradas.
* Estado da comunicação.
* Horário da última atualização.
* Busca global.
* Preferências.
* Ações rápidas realmente disponíveis.

Resumo operacional

* Hosts e serviços monitorados.
* Incidentes por severidade.
* Incidentes não reconhecidos.
* Alertas reconhecidos.
* Downtimes.
* Indicadores adicionais disponíveis no backend.

Área principal

* Tabela de incidentes.
* Filtros.
* Ordenação.
* Agrupamento.
* Navegação por teclado.
* Seleção de registros.
* Ações contextuais.

A tabela deverá receber a maior parte da área útil quando a finalidade da página for triagem.
Painel contextual
Ao selecionar um alerta, apresente os detalhes existentes sem retirar o operador da lista principal.
Considere:

* Host.
* Serviço.
* Severidade.
* Origem.
* Última atualização.
* Duração.
* Output do monitoramento.
* Histórico, se disponível.
* Informações de acknowledgment.
* Downtime.
* Ações autorizadas.

Layout adaptável
Suporte resoluções comuns de notebooks, desktops, monitores Full HD, QHD, 4K e ultrawide.
Em telas menores, preserve as jornadas essenciais, mesmo quando painéis secundários precisarem ser recolhidos.
13. Engenharia da tabela de alertas
Utilize TanStack Table e TanStack Virtual quando a quantidade de registros justificar virtualização.
Considere:

* Ordenação estável.
* Agrupamento por origem, host, serviço ou severidade.
* Colunas configuráveis.
* Cabeçalhos fixos.
* Colunas essenciais fixas.
* Filtros combinados.
* Ajuste de largura.
* Densidade configurável.
* Navegação por teclado.
* Seleção individual e múltipla.
* Ações contextuais.
* Preservação da posição de rolagem.

Não aplique backdrop-filter em cada linha.
Não aplique filtros SVG individuais.
Não aplique animações de entrada e saída indiscriminadamente em registros virtualizados.
Atualizações SSE não devem roubar foco, interromper seleção ou mover uma linha no exato momento em que o operador tenta interagir com ela.
Implemente estratégias para evitar layout jumping durante atualizações.
Quando houver reorganização automática, permita compreender as mudanças sem perder o contexto.
Considere uma opção de congelamento da apresentação ou agrupamento das atualizações, sem interromper a recepção de eventos.
Caso a visão esteja congelada:

* Exiba indicação explícita de pausa.
* Informe a existência de atualizações pendentes.
* Permita restaurar a atualização em tempo real.
* Não apresente dados congelados como se estivessem atualizados.

A virtualização deverá preservar a experiência de teclado, foco e acesso aos dados. Não assuma que uma tabela virtualizada seja automaticamente acessível.
14. Alert Fatigue e gestão da atenção
Projete a interface para minimizar fadiga de alertas.
Diferencie claramente:

* Novo incidente.
* Incidente existente.
* Mudança de severidade.
* Recuperação.
* Alerta reconhecido.
* Downtime.
* Falha de comunicação.
* Atualização rotineira de dados.

Não transforme cada atualização de métricas em uma nova notificação.
Evite:

* Piscar constantemente.
* Pulsação contínua.
* Toasts repetitivos.
* Sons repetitivos.
* Mudanças de cor em elementos que não sofreram mudança real.
* Animações disparadas a cada evento SSE.

Se um novo alerta relevante receber destaque temporário, a animação deverá ser breve e não essencial para seu reconhecimento.
Após a transição, mantenha a indicação persistente apropriada.
Não silencie, descarte, agrupe ou esconda informações críticas com base em regras estéticas.
Qualquer mecanismo de correlação, deduplicação ou supressão deve preservar os dados originais e respeitar as regras existentes.
15. Engenharia de tempo real — SSE
Preserve o fluxo SSE existente.
Analise o contrato real antes de implementar event batching ou reconexão.
Diferencie:

* Conectado.
* Reconectando.
* Desconectado.
* Dados desatualizados.
* Erro de processamento.
* Estado desconhecido.

Uma conexão HTTP aberta não significa necessariamente que todas as fontes de monitoramento estejam saudáveis.
Quando suportado pela infraestrutura existente, considere:

* Reconexão controlada.
* Backoff.
* Heartbeat.
* Identificação de eventos.
* Recuperação de eventos perdidos.
* Ressincronização por snapshot.
* Proteção contra duplicação.
* Tratamento de eventos fora de ordem.

Não invente mecanismos de recuperação que o backend não suporte.
Otimize a renderização do React mediante:

* Atualização seletiva.
* Estado normalizado por identificadores estáveis.
* Memoização quando justificada.
* Agrupamento controlado de renderizações.
* Preservação do estado local da interface.
* Evitar renderizações completas do dashboard a cada evento.
* Descarte apropriado de listeners e subscriptions.

Não descarte transições relevantes de estado para melhorar FPS.
A apresentação pode agrupar atualizações visuais, mas não pode perder eventos necessários à operação.
16. Visualização de dados e Apache ECharts
Utilize gráficos para responder perguntas operacionais reais.
Considere, quando houver dados:

* Evolução dos incidentes.
* Distribuição por severidade.
* Incidentes por origem.
* Hosts e serviços indisponíveis.
* Tendências de disponibilidade.
* Mapas de calor.
* Séries temporais.
* Distribuição de duração.
* Indicadores operacionais existentes.

Não invente métricas que o Nagstamon não disponibiliza.
Utilize:

* Grid lines discretas.
* Eixos legíveis.
* Unidades explícitas.
* Tooltips objetivos.
* Legendas consistentes.
* Paleta de séries distinguíveis.
* Destaques somente quando relevantes.

Não utilize gráficos 3D decorativos.
Não execute animações completas de gráficos a cada evento SSE.
Utilize agregação ou redução de pontos quando necessário, preservando picos, lacunas e informações críticas.
Considere renderização Canvas ou SVG de acordo com o volume, acessibilidade e desempenho medidos.
Garanta alternativas textuais ou tabulares para informações essenciais.
17. Topologia e React Flow
Caso existam dados confiáveis de relacionamento entre hosts, serviços e aplicações, considere visualizações topológicas.
Implemente:

* Pan e zoom.
* Navegação previsível.
* Nós semânticos.
* Seleção de elementos.
* Informações contextuais.
* Busca.
* Agrupamento.
* Identificação de dependências.

Não invente relacionamentos entre sistemas.
Evite:

* Animações permanentes nas conexões.
* Sombras pesadas por nó.
* Backdrop-filter individual.
* Filtros SVG complexos por elemento.
* Atualização completa da topologia a cada evento.
* Layout que reorganize continuamente os nós durante investigação.

Ofereça alternativa textual ou tabular sempre que informações da topologia forem essenciais à operação.
18. Navegação, botões e microinterações
Utilize componentes reutilizáveis do Design System.
Considere:

* Sidebar retrátil.
* Header compacto.
* Navegação contextual.
* Command Palette.
* Tabs.
* Dropdowns.
* Tooltips.
* Dialogs.
* Painéis laterais.
* Botões primários, secundários e destrutivos.
* Controles de filtros.
* Seletores de densidade e tema.

Utilize cmdk para busca rápida, desde que suas funcionalidades correspondam a ações existentes.
O atalho Ctrl+K ou Cmd+K deverá possuir alternativa de acesso pela interface.
A Command Palette poderá pesquisar, conforme disponibilidade e permissão:

* Hosts.
* Serviços.
* Alertas.
* Páginas.
* Configurações.
* Ações operacionais.

Não permita que a busca global contorne verificações de autorização.
Regras de animação
Utilize Motion ou CSS somente quando agregar feedback ou melhorar a compreensão.
Referências iniciais:

* Feedback de interação: 100 a 180 ms.
* Transições locais: 150 a 250 ms.
* Painéis e modais: 200 a 300 ms.

Não atrase artificialmente ações para completar animações.
Evite efeitos magnéticos, alterações agressivas de escala e deslocamentos em controles operacionais.
Não faça elementos informativos parecerem clicáveis quando não forem.
19. Design System
Crie tokens semânticos centralizados para:

* Background.
* Surface.
* Surface Raised.
* Surface Overlay.
* Glass Surface.
* Text Primary.
* Text Secondary.
* Border.
* Divider.
* Focus Ring.
* Accent.
* Host Status.
* Service Status.
* Notification.
* Typography.
* Spacing.
* Radius.
* Shadow.
* Blur.
* Opacity.
* Motion.
* Density.
* Chart Series.
* Z-index.

Considere os seguintes componentes reutilizáveis, conforme necessidade:

* OperationalShell.
* OperationalHeader.
* OperationalSidebar.
* ConnectionStatus.
* GlassPanel.
* SolidPanel.
* LiquidGlassSurface.
* LiquidGlassFilter.
* StatusBadge.
* SeverityIndicator.
* AlertRow.
* AlertTable.
* KPIWidget.
* ChartContainer.
* TopologyContainer.
* CommandPalette.
* FilterBar.
* ContextPanel.
* IncidentDetail.
* ThemeSelector.
* DensitySelector.
* ActionDialog.
* LoadingState.
* EmptyState.
* ErrorState.
* StaleDataIndicator.

Não crie abstrações sem necessidade real.
As variantes deverão utilizar tokens semânticos em vez de valores cromáticos espalhados pelos componentes.
20. Acessibilidade obrigatória
Utilize WCAG 2.2 nível AA como objetivo mínimo.
Não utilize a expressão WCAG AA+ como se fosse um nível oficial.
Garanta:

* Contraste mínimo de 4,5:1 para textos comuns, observadas as exceções aplicáveis.
* Contraste mínimo de 3:1 para textos grandes.
* Contraste não textual conforme os critérios aplicáveis.
* Foco visível.
* Navegação por teclado.
* Semântica HTML adequada.
* Labels acessíveis.
* Compatibilidade com leitores de tela.
* Áreas de interação adequadas.
* Identificação de estados sem depender exclusivamente de cores.
* Suporte a zoom e ampliação de texto.
* Controle sobre atualizações visuais não essenciais.
* Respeito a prefers-reduced-motion.
* Respeito a prefers-reduced-transparency quando suportado.
* Modo de redução manual de efeitos.

Avalie o contraste sobre a superfície efetivamente renderizada, considerando o fundo, a transparência, os gradientes e os estados interativos.
Não anuncie continuamente todos os eventos SSE por regiões aria-live.
Reserve anúncios acessíveis para mudanças relevantes, feedback das ações e informações necessárias à interação.
21. Performance e estabilidade de longa duração
O DashManage deverá ser otimizado para permanecer aberto durante períodos prolongados.
Priorize:

* Baixo consumo de CPU em repouso.
* Baixo consumo de GPU.
* Consumo de memória estável.
* Renderizações seletivas.
* Baixa latência de interação.
* Carregamento sob demanda.
* Virtualização.
* Limpeza de timers.
* Limpeza de listeners.
* Descarte de recursos gráficos.
* Encerramento correto de subscriptions.

Proíba:

* Backdrop-filter individual em linhas virtualizadas.
* Filtros SVG pesados por alerta.
* Filtros pesados por nó de topologia.
* Animações contínuas desnecessárias.
* Polling adicional sem justificativa.
* Criação repetitiva de instâncias de gráficos.
* Manutenção ilimitada de eventos em memória.
* Crescimento indefinido de caches.
* Recriação completa de componentes a cada evento.

Utilize fallback sólido quando backdrop-filter não estiver disponível.
Defina orçamentos de performance após medir a versão atual.
Registre:

* Tempo de carregamento.
* Latência de interação.
* CPU em repouso.
* CPU durante rajadas de eventos.
* Memória inicial.
* Evolução da memória.
* Quantidade de renders.
* Frame rate durante interações relevantes.
* Tamanho do bundle.
* Estabilidade das conexões SSE.

Não declare ganhos de performance sem medições comparáveis.
22. Segurança, CSP e cadeia de suprimentos
Preserve a Content Security Policy existente.
Não introduza:

* eval().
* new Function() sem justificativa e autorização.
* unsafe-eval.
* Redução indevida das restrições CSP.
* Scripts externos.
* Fontes remotas.
* Assets externos obrigatórios.
* Exposição de credenciais.
* Tokens em armazenamento inseguro.
* Telemetria não autorizada.

Analise especialmente:

* style-src.
* style-src-attr.
* style-src-elem.
* script-src.
* connect-src.
* font-src.
* img-src.

Verifique a compatibilidade real das bibliotecas com a política aplicada pelo servidor Python.
Motion, ECharts, React Flow, virtualização e bibliotecas de layout podem utilizar atualização dinâmica de estilos ou outras técnicas que precisam ser verificadas no navegador real.
Não enfraqueça a CSP simplesmente para permitir uma biblioteca.
Utilize nonce, hash ou outras soluções compatíveis somente quando tecnicamente adequadas e autorizadas. Se uma dependência não puder funcionar dentro das restrições, avalie uma alternativa.
Trate outputs de plugins, nomes de hosts, mensagens de serviços e informações externas como conteúdo não confiável.
Não renderize HTML arbitrário sem proteção contra XSS.
Audite:

* Dependências diretas.
* Dependências transitivas.
* CVEs.
* Licenciamento.
* Compatibilidade.
* Impacto no bundle.
* Integridade do lockfile.

Preserve licenças e avisos exigidos pelas dependências redistribuídas com o Nagstamon.
23. Persistência de preferências
Permita persistência, quando compatível com a arquitetura existente, de preferências não sensíveis:

* Tema.
* Densidade.
* Colunas.
* Ordenação.
* Filtros não sensíveis.
* Organização dos painéis.
* Intensidade dos efeitos.
* Preferências de acessibilidade.

Não utilize localStorage ou sessionStorage para credenciais, tokens, secrets ou informações sensíveis de monitoramento.
Não introduza novas estruturas de persistência no backend sem autorização.
Disponibilize mecanismos para restaurar configurações visuais padrão.
24. Testes funcionais e visuais
Utilize Playwright ou ferramentas equivalentes para validar a aplicação efetivamente servida pelo Nagstamon.
Teste:

* Carregamento offline.
* Caminhos dos assets estáticos.
* CSP.
* Navegação.
* Busca.
* Filtros.
* Ordenação.
* Seleção de alertas.
* Ações existentes.
* Atualizações SSE.
* Desconexão.
* Reconexão.
* Dados desatualizados.
* Erros.
* Tema claro.
* Tema escuro.
* Redução de movimento.
* Navegação por teclado.
* Zoom.
* Diferentes resoluções.

Execute cenários de carga representativos com dados sintéticos, claramente identificados como dados de teste.
Considere, conforme a capacidade real do projeto:

* 100 registros.
* 1.000 registros.
* 10.000 registros.
* Rajadas de atualizações.
* Atualização contínua.
* Filtros durante atualizações.
* Ordenação durante atualizações.
* Seleção de incidentes durante rajadas.
* Alternância de tema em execução.

Realize testes de estabilidade prolongada.
Inicialmente, considere um teste de pelo menos 60 minutos. Na homologação final, planeje um teste de operação contínua de 8 a 12 horas, se houver ambiente e tempo suficientes.
Não declare que um teste prolongado foi executado se apenas realizou uma simulação curta.
Avalie crescimento de memória, CPU, estabilidade, perdas de contexto e vazamento de recursos.
25. Critérios de aceitação operacional
A solução deverá permitir que o operador:

* Compreenda rapidamente o estado geral do ambiente.
* Identifique incidentes que exigem atenção.
* Diferencie alertas novos de alertas existentes.
* Reconheça dados desatualizados.
* Encontre hosts e serviços.
* Consulte detalhes sem perder o contexto.
* Execute ações autorizadas.
* Trabalhe com grandes volumes de alertas.
* Mantenha filtros e seleção durante atualizações.
* Utilize a interface com teclado.
* Reduza efeitos visuais conforme preferência.
* Trabalhe por períodos prolongados sem estímulos visuais desnecessários.

Além disso, a solução deverá preservar:

* Segurança.
* Contratos.
* Funcionalidades.
* Precisão dos estados.
* Integrações.
* Distribuição offline.
* Estabilidade.
* Reversibilidade da migração.

26. Metodologia de implementação
Fase 0 — Diagnóstico
Não altere arquivos nesta fase.

* Analise o repositório.
* Identifique restrições arquiteturais.
* Execute a interface existente, quando possível.
* Registre screenshots da baseline.
* Identifique problemas de usabilidade.
* Identifique oportunidades de redução de carga cognitiva.
* Meça a performance atual.
* Documente os riscos.

Fase 1 — Decisão visual
Compare pelo menos três propostas:
A. Evolução do dashboard atual.
B. Operational Command Center minimalista.
C. Operational Calm UI com Glassmorphism seletivo.
Utilize a seguinte matriz:

* Ergonomia e uso prolongado: 25%.
* Produtividade operacional: 20%.
* Legibilidade e acessibilidade: 20%.
* Performance e estabilidade: 15%.
* Manutenção e compatibilidade: 10%.
* Identidade visual: 10%.

Segurança, integridade dos dados, funcionamento offline e preservação das funcionalidades são critérios eliminatórios.
Nenhuma proposta poderá ser escolhida apenas por apresentar uma pontuação estética superior.
Apresente a recomendação antes de iniciar a implementação.
Fase 2 — Design System
Após autorização:

* Configure a estrutura frontend.
* Crie Design Tokens.
* Defina os temas iniciais.
* Implemente os componentes essenciais.
* Configure o build estático.
* Valide a CSP.
* Valide a integração com o servidor Python.

Fase 3 — Página piloto
Implemente inicialmente apenas a página de Alertas.
Inclua:

* Header.
* Resumo operacional.
* Tabela.
* Filtros.
* Painel contextual.
* Status de conexão.
* Integração SSE.
* Tema inicial.
* Ajuste de densidade.
* Redução de efeitos.

Preserve a interface anterior para comparação e rollback.
Fase 4 — Homologação
Compare a versão anterior e a nova versão com condições equivalentes.
Avalie:

* Tempo para localizar um incidente.
* Quantidade de ações necessárias para consultar detalhes.
* Tempo de resposta.
* Erros de interação.
* Legibilidade.
* Estabilidade.
* Consumo de recursos.
* Acessibilidade.
* Funcionamento offline.

Fase 5 — Expansão
Somente após aprovação da página piloto, aplique o Design System às demais páginas.
Não introduza mudanças amplas fora do escopo autorizado.
27. Entregáveis esperados
Entregue, conforme a fase autorizada:

1. Diagnóstico arquitetural e visual.
2. Matriz de decisão de design.
3. Architecture Decision Record.
4. Design System.
5. Design Tokens.
6. Paletas semânticas.
7. Componentes reutilizáveis.
8. Utilitários CSS e Tailwind.
9. Variantes de vidro e superfícies sólidas.
10. Implementação da página piloto de Alertas.
11. Integração validada com SSE.
12. Build estático offline.
13. Validação CSP.
14. Screenshots antes e depois.
15. Testes funcionais.
16. Testes de acessibilidade.
17. Testes de performance.
18. Relatório de estabilidade.
19. Inventário de dependências e licenças.
20. Estratégia de rollback.
21. Documentação técnica.

28. Restrições finais
Não crie funcionalidades fictícias.
Não invente métricas.
Não esconda incidentes para deixar a interface visualmente mais limpa.
Não utilize Liquid Glass como efeito obrigatório em todos os componentes.
Não substitua ergonomia por estética.
Não enfraqueça a segurança.
Não modifique semânticas de monitoramento.
Não altere o backend sem autorização.
Não declare resultados de testes inexistentes.
Não publique alterações em produção sem aprovação.
Utilize até três subagentes especializados, quando suportado e necessário:

* Arquitetura e integração.
* Design System e experiência operacional.
* Performance, segurança e qualidade.

Evite duplicação de leituras e desperdício de tokens.
29. Instrução de início
Comece pelas fases 0 e 1.
Analise o DashManage atual, as restrições do Nagstamon e as necessidades de um operador de NOC.
Determine a melhor implementação de Operational Calm UI para este produto.
Apresente:

* Diagnóstico.
* Riscos.
* Propostas visuais.
* Matriz de decisão.
* Arquitetura recomendada.
* Estratégia de redução de fadiga visual.
* Plano de implementação.
* Critérios objetivos de homologação.

Não modifique arquivos nesta primeira etapa.
Aguarde autorização explícita para adotar React, TypeScript, Vite e o novo Design System.
O resultado esperado é um console de monitoramento moderno, autoral, discreto, eficiente, seguro e adequado ao acompanhamento contínuo de ambientes de produção.
~~~
