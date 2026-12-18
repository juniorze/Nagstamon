# Catálogo de sistemas de chamados

Como funciona cada sistema de chamados (ITSM e *help desk*) que o fork pretende integrar, e como cada um se encaixa no contrato do B-140 e na escrita confirmada do B-142. Pedido do dono em 2026-12-18: **o maior catálogo possível, com cada integração implementada no seu tempo**. Nenhuma está autorizada ([PACOTES.md](PACOTES.md#6i--catálogo-de-sistemas-de-chamados)).

**Fonte e limite:** este texto resume a documentação pública de cada fabricante, como conhecida em 2026-12-18. Nada foi testado contra uma instância real. Endereços, limites, nomes de campos e recursos mudam entre planos e versões. Por isso, antes de implementar cada adaptador, é obrigatório conferir a documentação oficial atual e usar uma instância de teste autorizada. A coluna MCP da tabela do dono não foi conferida.

## Regras comuns a todos
- **Um adaptador por sistema**, seguindo `Nagstamon/itsm.py`. Ele declara o que sabe fazer: ler, procurar, criar, comentar, resolver, fechar, reabrir e relacionar. O que não declarar é recusado.
- **Toda escrita passa por `Writes.write()`** (`itsm_writes.py`): é gravada antes do envio, leva a marca `nagstamon-write-<id>` e só vale depois de relida. Sem um jeito de procurar a marca, uma resposta perdida fica como desconhecida até alguém decidir.
- **Nada é permitido por padrão.** A política libera cada operação por instância.
- **Credenciais no keyring**, nunca no arquivo de configuração, em log, em teste ou em mensagem. Conta própria do Nagstamon, com o menor privilégio possível.
- **Estado nativo sempre visível.** O mapeamento para o estado normalizado é por instância, porque quase todos os sistemas permitem estados próprios. Estado não mapeado fica como `unknown` e nunca conta como resolvido.
- **Comentário interno por padrão.** O alerta só vai para o cliente se a regra disser, e o texto é sanitizado.
- **Limite de requisições:** 429 com `Retry-After` vira "tentar depois", nunca falha definitiva (`ItsmError('unavailable')`).
- **Saúde:** cada instância aparece em *Integrations* pelo B-157.
- **MCP do fabricante não é caminho de escrita.** Ver [D37](DECISOES.md#d37--catálogo-de-sistemas-de-chamados-2026-12-18).

## Visão geral

| Sistema | Item | Onde roda | API usada | Autenticação | Onde guardar a marca | Busca da marca | Nota interna |
|---|---|---|---|---|---|---|---|
| Zendesk | B-158 | nuvem | REST v2 | token de API ou OAuth | `external_id` do ticket | exata, por filtro | sim |
| Freshdesk | B-159 | nuvem | REST v2 | chave de API (Basic) | campo personalizado | por consulta, com atraso a verificar | sim |
| Freshservice | B-160 | nuvem | REST v2 | chave de API (Basic) | campo personalizado | por filtro | sim |
| HubSpot Service Hub | B-161 | nuvem | CRM v3 | token de *private app* ou OAuth | propriedade de valor único | por busca CRM, com atraso | sim (notas) |
| Zoho Desk | B-162 | nuvem, por região | REST v1 | OAuth 2.0 | campo personalizado | por busca | sim |
| Jira Service Management | B-072 | nuvem e Data Center | REST v3 e Service Desk API | token de API, OAuth 2.0 ou PAT (Data Center) | propriedade da *issue* ou *label* | JQL, com atraso de índice | sim |
| ServiceNow | B-073 | nuvem por instância | Table API | Basic ou OAuth 2.0 | `correlation_id` | exata, por consulta | sim (`work_notes`) |
| GLPI | B-141 | servidor próprio ou nuvem | `apirest.php` ou v2 `api.php` | tokens com sessão, ou OAuth2 na v2 | texto do chamado | por busca | sim (privado) |
| Movidesk | B-163 | nuvem | REST v1 | token na URL | campo adicional | por filtro OData | sim |
| OTRS, Znuny, OTOBO | B-164 | servidor próprio | *Generic Interface* REST | usuário e senha ou sessão | campo dinâmico | `TicketSearch` | sim |

## Zendesk (B-158)
- **API:** `https://<conta>.zendesk.com/api/v2/`. O ticket é o objeto central; comentários entram como parte de uma atualização do ticket.
- **Autenticação:** token de API (e-mail do agente com `/token` e o token, em Basic) ou OAuth. Preferir OAuth ou um agente dedicado.
- **Estados:** `new`, `open`, `pending`, `hold`, `solved` e `closed`. `closed` é definitivo: um ticket fechado não reabre, e um novo contato vira *follow-up*. Contas com estados personalizados os agrupam nessas categorias.
- **Marca:** `external_id` aceita um valor do integrador e pode ser filtrado diretamente, o que torna a reconciliação exata. A criação também aceita um cabeçalho de idempotência (A VERIFICAR o nome e o prazo).
- **Comentário:** `public: false` cria nota interna.
- **Mapeamento:** resolver é `solved`; fechar não é pedido pelo Nagstamon, porque o próprio Zendesk fecha depois de um prazo; reabrir só vale até `solved`.
- **Eventos:** *webhooks* acionados por *triggers*. Ficam para o B-074.
- **Atenção:** a busca geral (`search`) tem atraso de índice e não serve para provar que algo não existe.

## Freshdesk (B-159)
- **API:** `https://<dominio>.freshdesk.com/api/v2/`.
- **Autenticação:** chave de API do agente como usuário em Basic, com senha qualquer. A chave tem os poderes do agente, então ele precisa ser dedicado e restrito.
- **Estados:** números: 2 aberto, 3 pendente, 4 resolvido, 5 fechado; estados personalizados ganham números próprios. Prioridade de 1 a 4.
- **Marca:** não há campo de integração; usar um campo personalizado de texto. A busca de tickets aceita só alguns tipos de campo e tem atraso: A VERIFICAR se o campo escolhido pode ser procurado.
- **Comentário:** notas com `private: true`.
- **Eventos:** *webhooks* por regras de automação.
- **Limite:** por minuto, conforme o plano, com 429 e `Retry-After`.

## Freshservice (B-160)
- **API:** `https://<dominio>.freshservice.com/api/v2/`. Mesmo fabricante e estilo do Freshdesk, mas voltado a ITSM: incidentes, requisições, problemas, mudanças e ativos.
- **Autenticação:** chave de API em Basic, como no Freshdesk.
- **Estados:** 2 aberto, 3 pendente, 4 resolvido, 5 fechado, mais personalizados. Contas novas têm *workspaces*, que entram na identidade da instância.
- **Marca:** campo personalizado, procurado pelo filtro de tickets (A VERIFICAR o atraso).
- **Comentário:** notas privadas.
- **Extra:** problemas e mudanças podem alimentar o B-095 (GMUD) depois; fora da primeira entrega.

## HubSpot Service Hub (B-161)
- **API:** CRM v3: tickets são objetos do CRM, em `/crm/v3/objects/tickets`. Notas são outro objeto, associado ao ticket.
- **Autenticação:** token de *private app*, com escopos só de tickets, ou OAuth com PKCE para um app público.
- **Estados:** não há lista fixa. O estado é a etapa (`hs_pipeline_stage`) de um *pipeline* (`hs_pipeline`), e os dois são números configurados pela conta. O mapeamento é obrigatório por *pipeline*; cada etapa tem uma marca de aberta ou fechada que ajuda.
- **Marca:** uma propriedade personalizada com valor único recusa a segunda criação com a mesma marca, o que dá idempotência no servidor. A busca CRM tem atraso de alguns segundos.
- **Comentário:** nota associada ao ticket; notas são internas.
- **Limite:** rajada por 10 segundos e cota diária, por conta.

## Zoho Desk (B-162)
- **API:** `https://desk.zoho.<região>/api/v1/`, com o cabeçalho `orgId`. A região (`.com`, `.eu`, `.in` e outras) define também o servidor de login.
- **Autenticação:** OAuth 2.0 da Zoho, com *refresh token* guardado no keyring e escopos só de tickets.
- **Estados:** nomes livres, cada um com um tipo: aberto, em espera ou fechado. O mapeamento usa o tipo.
- **Marca:** campo personalizado; busca de tickets (A VERIFICAR se o campo é procurável).
- **Comentário:** comentários com `isPublic: false`.
- **Limite:** créditos por dia, conforme a edição.

## Jira Service Management (B-072)
- **API:** Jira REST v3 para a *issue* e a Service Desk API (`/rest/servicedeskapi/`) para pedidos, filas e comentários de cliente. No Data Center as versões e endereços diferem.
- **Autenticação:** nuvem: token de API com e-mail (Basic) ou OAuth 2.0; Data Center: *personal access token*.
- **Estados:** definidos pelo *workflow*. Para mudar, o adaptador lista as transições disponíveis e usa a que leva ao estado pedido. Cada estado tem uma categoria (a fazer, em andamento, concluído), usada na normalização.
- **Marca:** propriedade da *issue* ou *label*, procurada por JQL. O índice tem atraso; um "não achei" logo depois da criação não prova nada, então a reconciliação espera.
- **Comentário:** pela Service Desk API, `public: false` é interno.
- **Atenção:** a busca JQL da nuvem mudou de endereço recentemente (A VERIFICAR o atual).

## ServiceNow (B-073)
- **API:** Table API (`/api/now/table/incident`), uma instância por cliente (`<nome>.service-now.com`). *Scripted REST* e *Import Set* existem, mas exigem desenvolvimento na instância.
- **Autenticação:** Basic com usuário de integração, ou OAuth 2.0. Papel mínimo, só na tabela de incidentes.
- **Estados:** inteiros: 1 novo, 2 em andamento, 3 em espera, 6 resolvido, 7 fechado e 8 cancelado, personalizáveis. Resolver costuma exigir código e nota de resolução.
- **Marca:** `correlation_id` existe para integrações e pode ser consultado com `sysparm_query`. A reconciliação é exata.
- **Comentário:** `work_notes` é interno; `comments` é visível ao solicitante.
- **Limite:** regras de taxa por instância, definidas pelo administrador.

## GLPI (B-141)
Já descrito no [B-141](BACKLOG.md#b-141--glpi): duas APIs (`apirest.php` com tokens e sessão; v2 `api.php` com OAuth2). Estados: novo, em atendimento atribuído, em atendimento planejado, pendente, solucionado e fechado, com *Approval* em algumas versões. Acompanhamentos podem ser privados. A marca vai no texto do chamado; a escolha da API depende da versão em uso.

## Movidesk (B-163)
- **API:** `https://api.movidesk.com/public/v1/tickets`, com filtros no estilo OData (`$filter`, `$select`).
- **Autenticação:** token passado **na URL** (`?token=`). Isso exige cuidado: o endereço completo nunca pode ir para log, diagnóstico ou mensagem, e o `log_sanitizer` precisa mascarar esse parâmetro antes da primeira requisição.
- **Estados:** nomes livres, cada um com um estado base: novo, em atendimento, parado, cancelado, resolvido e fechado. O mapeamento usa o estado base.
- **Marca:** campo adicional do ticket, procurado por filtro (A VERIFICAR).
- **Comentário:** ações do ticket do tipo interna.
- **Limite:** baixo e por minuto (A VERIFICAR o valor); o adaptador deve ser econômico.

## OTRS, Znuny e OTOBO (B-164)
- **Família:** o OTRS Community Edition acabou em 2020; Znuny e OTOBO são continuações livres. O OTRS atual é comercial. Um adaptador atende os três enquanto a interface for a mesma, conferida por versão.
- **API:** *Generic Interface*: o administrador cria um *web service* com transporte REST e as operações `TicketCreate`, `TicketGet`, `TicketSearch`, `TicketUpdate` e `SessionCreate`. O endereço contém o nome desse *web service*, então a configuração precisa dele.
- **Autenticação:** usuário e senha em cada chamada, ou sessão criada antes. Preferir sessão e usuário dedicado.
- **Estados:** configuráveis, cada um com um tipo: novo, aberto, fechado, pendente com lembrete, pendente automático, removido e mesclado. A normalização usa o tipo.
- **Marca:** campo dinâmico, procurado por `TicketSearch`.
- **Comentário:** artigo não visível ao cliente.
- **Atenção:** sem o *web service* configurado não há API; isso depende do administrador.

## O que fica fora
- Atendimento por chat, central telefônica, base de conhecimento e pesquisas de satisfação.
- Anexos, na primeira entrega de cada adaptador.
- Fechar alerta no monitor porque o chamado fechou (regra do B-074).
- Uso do servidor MCP do fabricante como caminho de escrita ([D37](DECISOES.md#d37--catálogo-de-sistemas-de-chamados-2026-12-18)).
