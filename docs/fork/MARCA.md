# Marca

**Situação:** nome escolhido pelo dono (decisão [D12](DECISOES.md)). Adoção pública **BLOQUEADA** até concluir o pacote BR-A do [roadmap](ROADMAP.md).

## Nome
| Uso | Forma |
|---|---|
| Nome | MEERONANCE |
| Texto corrido | Meeronance |
| Identificador técnico futuro (proposto) | `meeronance` |
| Nome operacional, em uso hoje | *Nagstamon Fork*, `nagstamon` |

**Origem:** neologismo que une MEER, fragmento de *meerkat* (suricato, *Suricata suricatta*), a ONANCE, adaptação criativa de *consonance* (consonância, harmonia) que também evoca *resonance* (ressonância). ONANCE não é uma raiz etimológica independente, e o neologismo não tem tradução literal.

**Metáfora:** vigilância cooperativa. Suricatos atuam como sentinelas e usam vocalizações para comunicar risco e urgência, o que permite respostas do grupo. A comparação é narrativa e não atribui capacidades computacionais ao animal.

Referências indicadas pelo dono, **ainda não conferidas**; verificar a bibliografia e o alcance das conclusões antes de qualquer publicação externa:
- <https://pubmed.ncbi.nlm.nih.gov/11703871/>
- <https://www.nature.com/articles/srep44436>

**Empresa e endereço** (decisão [D50](DECISOES.md)): será um produto da Viva Impulso, em um subdomínio dela: `[marca].vivaimpulso.com.br`. Não haverá domínio próprio da marca. O endereço só entra no ar depois da liberação.

## Mensagens
| | Inglês | Português |
|---|---|---|
| Principal | Many signals. One coordinated response. | Muitos sinais. Uma resposta coordenada. |
| Secundária | Observe. Understand. Orchestrate. | Observe. Compreenda. Orquestre. |

## Regras até a liberação
- Em material novo, usar "MEERONANCE — projeto em evolução a partir do Nagstamon" e distinguir nome planejado de nome operacional.
- Não trocar *Nagstamon* no README, na interface, nos cabeçalhos, nos pacotes nem em documentos históricos.
- Não declarar exclusividade, registro ou disponibilidade de marca, domínio ou pacote.
- Manter o crédito a Henri Wahl e colaboradores, os avisos autorais, o histórico do Git e a licença. A GPL cobre o código e não concede direito sobre marcas, nem sobre a do Nagstamon.

## Condições para liberar (fase BR)
1. Pesquisa de anterioridade nas classes e países relevantes. A pesquisa preliminar foi **inconclusiva**: há uso empresarial de nome semelhante em área próxima.
2. Validação por especialista em propriedade intelectual.
3. Verificação de namespaces (GitHub, PyPI, winget e outros). Domínio próprio deixou de ser necessário (D50).
4. Plano de migração de nomes técnicos que preserve a pasta de configuração e as chaves existentes.
5. Aprovação expressa do dono.

## Nomenclatura futura (proposta)
Nomes reservados para eventual uso, sem compromisso de criar produto, módulo ou repositório:

Desktop (interface), Core (eventos), Connect (integrações), Flow (automação), Insight (indicadores), Intelligence (IA/RAG), Agent (agentes), Server (modo centralizado), CLI e MCP. *Community* e *Enterprise* são só possibilidades de nome, sem compromisso de licenciamento, monetização ou edições.

## Roteiro da liberação (B-014)
Verificação técnica de domínios e de namespaces feita em 2026-12-22, só por leitura. O resultado foi entregue ao dono e não fica neste arquivo, que é público. Ela não substitui a pesquisa de marca, e a situação muda a qualquer dia.

**Não feito:** pesquisa em bases oficiais. O TMview respondeu com erro em 2026-12-22, e INPI, USPTO, EUIPO e WIPO não foram consultados.

O que pedir ao especialista:
1. Busca de anterioridade no Brasil (INPI) e nos países em que o projeto for divulgado, nas classes 9 (software) e 42 (serviços de tecnologia).
2. Busca por semelhança de som, escrita e significado, não só do nome exato: grafias com um ou dois "e", com "i" no lugar de "ee", e o radical de *meerkat*.
3. Avaliação do uso empresarial semelhante achado na pesquisa preliminar: risco de confusão e de oposição.
4. O nome será de um produto da empresa Viva Impulso: se ela deve ser a titular do pedido, em quais classes, e o que muda se houver venda de suporte, serviço ou versão paga.
5. O que a GPL v2 exige de um produto da empresa: quem recebe o programa recebe também o código e pode redistribuí-lo; os direitos dos autores do Nagstamon continuam deles.
6. Se citar "a partir do Nagstamon" é adequado, e como.

**Saída esperada:** parecer escrito, com data, e a decisão do dono em [DECISOES.md](DECISOES.md). Registrar conta ou marca é ato do dono. O subdomínio não substitui a pesquisa: usar o nome em um produto pode conflitar com marca de terceiros em qualquer endereço.

## Diretrizes visuais e verbais (B-128, proposta)
Nada disto está em uso. Sem logotipo nem tema nesta etapa.

**Símbolo (orientação para quem desenhar):** sentinela geométrica em alerta, com sinal de comunicação com o grupo. Legível em 16 px e em uma só cor. Sem animal realista, sem semelhança com o ícone do Nagstamon e sem usar vermelho.

**Paleta e contraste** (calculado pela fórmula da WCAG 2.2; o mínimo para texto é 4,5:1):

| Cor | Valor | Uso | Contraste |
|---|---|---|---|
| Azul profundo | `#0F2A47` | fundo escuro; texto sobre claro | 14,6:1 com branco |
| Grafite | `#1E2530` | fundo escuro neutro; texto | 15,4:1 com branco |
| Ciano | `#5CC8E8` | destaque sobre escuro | 7,5:1 no azul; 8,0:1 no grafite |
| Turquesa | `#4FD1C0` | segundo destaque sobre escuro | 7,8:1 no azul; 8,2:1 no grafite |
| Ciano escuro | `#0B6A87` | destaque sobre claro | 6,1:1 com branco |
| Turquesa escuro | `#0B6E63` | segundo destaque sobre claro | 6,1:1 com branco |
| Claro | `#F4F7FA` | fundo claro | 5,7:1 ou mais com as escuras |

- Ciano e turquesa claros nunca são texto sobre fundo claro.
- As cores de estado (crítico, aviso, desconhecido e OK) não mudam com a marca, e as da marca nunca indicam estado.
- Ciano e turquesa são parecidos para parte das pessoas: nunca distinguir informação só por eles.

**Voz:** direta, calma e exata. Diz o que aconteceu, onde e o que fazer. Nunca promete o que não foi verificado ("enviado" não é "confirmado"). Sem alarmismo, humor em falha nem termo de propaganda. Interface em inglês; documentos internos em português.

## Plano de migração do nome (B-129, só plano)
**Tamanho em 2026-12-22:** 351 dos 492 arquivos versionados citam *Nagstamon*, e há 1.337 importações do pacote. Por isso não há substituição global: cada tipo de uso tem a sua regra.

| O que | Onde está | Plano |
|---|---|---|
| Nome exibido | `AppInfo.DISPLAY_NAME`, textos da janela e do DashManage | trocar primeiro, em um só lugar |
| Pacote e importações | `Nagstamon/`, `from Nagstamon...` | **não trocar**: mantém a atualização a partir do oficial e não aparece para quem usa |
| Pasta e arquivo de configuração | `~/.nagstamon`, `nagstamon.conf`, seção `[Nagstamon]` | **não trocar**; se um dia mudar, ler a antiga, copiar e nunca apagar |
| Senhas no cofre do sistema | serviço `Nagstamon` em `config.py` e `cookies.py` | **não trocar**: sem o nome exato, as senhas somem para o aplicativo |
| Marca nos chamados | `nagstamon-write-` em `itsm.py` | **não trocar**: é ela que evita chamado em dobro |
| Cabeçalhos HTTP | `X-Nagstamon-*` do webhook, dos eventos recebidos e da API | manter; nome novo só como adicional, em versão nova do contrato |
| Variáveis dos scripts | `NAGSTAMON_*` em `automation.py` | manter; nome novo só como adicional |
| Servidor MCP | `nagstamon` em `nagstamon_mcp.py` e na configuração dos clientes | aceitar os dois nomes por duas versões |
| Início automático e tarefa | `de.nagstamon` (macOS), *Nagstamon headless* (Windows) | remover o antigo só depois de criar o novo |
| Ícones, manual e atalho | `resources/nagstamon.*` | trocar com o logotipo aprovado |
| Atualização | consulta de versão em `nagstamon.de` | decidir antes: é do projeto oficial e não conhece as versões do fork |
| Instalador | não existe hoje (D23) | escolher o nome quando o 3B for feito |
| Créditos, licença e histórico | cabeçalhos, `COPYRIGHT`, `LICENSE`, Git | **nunca trocar** |

**Ordem, cada passo com o seu commit:** nome exibido e *About* com o crédito; apelidos novos ao lado dos antigos; ícones; repositório; e, depois de duas versões sem problema, avaliar a retirada dos apelidos.

**Prova antes de publicar**, com perfil descartável: perfil antigo abre na versão nova com senhas, histórico e regras; o mesmo perfil volta a abrir na anterior; webhook, MCP e chamado aberto antes da troca continuam funcionando.

**Volta atrás:** reverter o commit do passo. Como pasta, senhas e marca dos chamados não mudam, nenhum dado precisa ser convertido.

## Plano do repositório e da comunicação (B-130, só plano)
1. **Antes:** parecer favorável, decisão do dono, contas e marca em nome de quem o parecer indicar, o subdomínio `[marca].vivaimpulso.com.br` pronto, e a versão com o nome novo testada.
2. **Repositório:** renomear pelo GitHub, que redireciona os endereços antigos. Não criar outro repositório com o nome antigo, porque isso desfaz o redirecionamento. Conferir `AppInfo.FORK_REPOSITORY`, os links dos documentos, o CI e o `origin` de cada cópia local. O `upstream` não muda.
3. **README:** primeira linha com o nome novo e "evolução independente a partir do Nagstamon, de Henri Wahl e colaboradores", sem sugerir endosso.
4. **Notas da versão:** o que mudou de nome, o que não mudou (pasta, senhas e integrações) e como voltar.
5. **Aviso:** texto curto para quem usa. Avisar o projeto oficial por cortesia, se o dono quiser; o envio é dele.
6. **Depois:** conferir os links antigos e manter o nome anterior citado por pelo menos duas versões.

**Texto-base, a revisar com o parecer:** "Nagstamon Fork passa a se chamar Meeronance. É o mesmo aplicativo, com as mesmas configurações. Continua baseado no Nagstamon, de Henri Wahl e colaboradores, sob a GPL v2, e não é um produto oficial do projeto Nagstamon."
