# Rastreabilidade

Liga cada ID de origem do catálogo do dono (2026-12-13) ao item canônico do [BACKLOG.md](BACKLOG.md). Os IDs de origem são chaves de rastreio, não recursos únicos. Planejamento apenas: nada aqui foi implementado, validado ou autorizado por esta consolidação.

Atenção à grafia: `B12` é origem (benchmark); `B-012` é item do backlog.

## Matriz de cobertura

### F — Achados de forks e PRs
| Origem | Item canônico | Fase | Estado | Observação |
|---|---|---|---|---|
| F01 | B-015 Sanitização central de logs | 1A | IMPLEMENTADO |  |
| F02 | B-016 TLS consistente em todos os caminhos | 1B | IMPLEMENTADO |  |
| F03 | B-023 Contrato de polling e isolamento de conectores | 2B | IMPLEMENTADO |  |
| F04 | B-024 Saúde da fonte e proteção contra falso OK | 2A | IMPLEMENTADO | saúde do backend (T11) no mesmo item |
| F05 | B-063 Token de API do Zabbix | 6A | IMPLEMENTADO | campo, ajuda e mensagens próprias |
| F06 | B-034 Comentários e histórico do monitor | 4A | IMPLEMENTADO |  |
| F07 | B-122 Execução headless | 10A | IMPLEMENTADO |  |
| F08 | B-025 Encerramento com prazo global | 2C | IMPLEMENTADO | F22 é o mesmo encerramento |
| F09 | B-029 Build Windows independente | 3B | PARCIAL |  |
| F10 | B-078 SSO, OIDC e auxiliar de autenticação | 6D | PARCIAL | T25 acrescenta o contrato de autenticação |
| F11 | B-032 Política de dependências | 3A | IMPLEMENTADO |  |
| F12 | B-124 Grafana | 10B | IMPLEMENTADO |  |
| F13 | B-033 Promoção entre branches | 3A | PARCIAL |  |
| F14 | B-079 Certificado de cliente (mTLS) | 6D | IMPLEMENTADO | T25 acrescenta o contrato de autenticação |
| F15 | B-035 Visão de itens saudáveis | 4C | IMPLEMENTADO |  |
| F16 | B-036 Filtros por duração, tentativas e grupos | 4A | IMPLEMENTADO |  |
| F17 | B-069 Atualização orientada a evento | 6B | IMPLEMENTADO |  |
| F18 | B-064 Semântica do Zabbix: severidade, nomes e IDs | 6A | IMPLEMENTADO | falta decidir sobre "não classificado" |
| F19 | B-050 Revisão de conteúdo do alerta | 5A | IMPLEMENTADO |  |
| F20 | B-043 Estabilidade de seleção e foco na atualização | 4A | IMPLEMENTADO |  |
| F21 | B-044 Mensagens longas legíveis | 4B | IMPLEMENTADO |  |
| F22 | B-025 Encerramento com prazo global | 2C | IMPLEMENTADO | consolidado com F08 |
| F23 | B-017 Segredos em repouso e gravação no keyring | 1C | IMPLEMENTADO | consolidado com T02 |
| F24 | B-065 Paginação do Zabbix | 6A | IMPLEMENTADO | lotes por endpoint |
| F25 | B-031 Instalador Windows rápido e seguro | 3B | PARCIAL | encerramento único já na base; falta medir a compressão |
| F26 | B-026 Inicialização e reconfiguração sem condição de corrida | 2C | IMPLEMENTADO |  |
| F27 | B-080 Viabilidade: SolarWinds Orion | 6E | A VERIFICAR |  |
| F28 | B-081 Viabilidade: MikroTik The Dude | 6E | A VERIFICAR |  |

### B — Benchmark
| Origem | Item canônico | Fase | Estado | Observação |
|---|---|---|---|---|
| B01 | B-083 Motor de incidentes e correlação | 7B | IMPLEMENTADO | T26 detalha o motor |
| B02 | B-084 Deduplicação por ciclo de vida | 7B | IMPLEMENTADO |  |
| B03 | B-085 Hipóteses de causa raiz | 7D | IMPLEMENTADO |  |
| B04 | B-086 Detecção de tempestade de alertas | 7B | IMPLEMENTADO |  |
| B05 | B-087 Inibição por dependência | 7C | IMPLEMENTADO |  |
| B06 | B-088 Detecção própria de flapping | 7A | IMPLEMENTADO |  |
| B07 | B-089 Incidentes semelhantes | 7D | IMPLEMENTADO |  |
| B08 | B-037 Pesquisa global | 4A | IMPLEMENTADO |  |
| B09 | B-038 Filtros favoritos | 4B | IMPLEMENTADO |  |
| B10 | B-039 Workspaces locais | 4B | IMPLEMENTADO |  |
| B11 | B-040 Fixar alertas | 4B | IMPLEMENTADO |  |
| B12 | B-041 Snooze local | 4B | IMPLEMENTADO |  |
| B13 | B-099 Responsável pelo incidente | 8C | IMPLEMENTADO |  |
| B14 | B-052 Prioridade operacional P1–P5 | 5C | IMPLEMENTADO |  |
| B15 | B-053 Contagem regressiva de SLA | 5C | IMPLEMENTADO |  |
| B16 | B-042 Painel de detalhes do alerta | 4B | IMPLEMENTADO |  |
| B17 | B-090 Árvore de serviços | 4C | IMPLEMENTADO | nível de sistema depende de B-091 |
| B18 | B-061 Comparação de métricas sob demanda | 4C | IMPLEMENTADO |  |
| B19 | B-045 Atalhos configuráveis | 4B | IMPLEMENTADO |  |
| B20 | B-049 Histórico local persistente | 5A | IMPLEMENTADO | T20 detalha o armazenamento |
| B21 | B-051 Timeline do incidente | 5A | IMPLEMENTADO |  |
| B22 | B-054 MTTA e MTTR | 5C | IMPLEMENTADO | MTTA e MTTR num só item |
| B23 | B-054 MTTA e MTTR | 5C | IMPLEMENTADO | MTTA e MTTR num só item |
| B24 | B-055 Ranking de recorrência | 5B | IMPLEMENTADO |  |
| B25 | B-056 Heatmap de ocorrências | 5D | IMPLEMENTADO |  |
| B26 | B-057 Relatório de turno | 5C | IMPLEMENTADO |  |
| B27 | B-058 Exportação CSV, JSON e PDF | 5C | IMPLEMENTADO |  |
| B28 | B-059 Disponibilidade por serviço | 5C | IMPLEMENTADO |  |
| B29 | B-062 Indicadores de automação | 8B | IMPLEMENTADO | depende do histórico de execução |
| B30 | B-072 Jira | 6C | IMPLEMENTADO | Jira Cloud, token de API |
| B31 | B-073 ServiceNow | 6C | IMPLEMENTADO | sem resolver |
| B32 | B-074 Sincronização com ITSM | 6C | IMPLEMENTADO | o sistema de chamados manda no estado |
| B33 | B-100 Escalonamento N1, N2 e N3 | 8D | IMPLEMENTADO |  |
| B34 | B-101 Plantão | 8D | IMPLEMENTADO |  |
| B35 | B-102 Passagem de turno | 8C | IMPLEMENTADO |  |
| B36 | B-103 Checklist por tipo de incidente | 8C | IMPLEMENTADO |  |
| B37 | B-104 Pós-incidente | 8C | IMPLEMENTADO |  |
| B38 | B-105 Comunicado de indisponibilidade | 8C | IMPLEMENTADO |  |
| B39 | B-127 Status page | 10C | PROPOSTO |  |
| B40 | B-091 Catálogo de sistemas | 7A | IMPLEMENTADO |  |
| B41 | B-092 Consulta à CMDB | 7C | IMPLEMENTADO | GLPI |
| B42 | B-093 Tags locais e nativas | 7A | IMPLEMENTADO |  |
| B43 | B-094 Mapa de dependências | 7C | IMPLEMENTADO |  |
| B44 | B-095 Correlação com GMUD | 7C | IMPLEMENTADO |  |
| B45 | B-096 Correlação com deploys | 7C | IMPLEMENTADO |  |
| B46 | B-097 Impacto de negócio | 7C | IMPLEMENTADO |  |
| B47 | B-098 Contatos por serviço | 7C | IMPLEMENTADO |  |
| B48 | B-106 Biblioteca de runbooks | 8A | IMPLEMENTADO |  |
| B49 | B-107 Editor visual de regras | 8A | IMPLEMENTADO |  |
| B50 | B-108 Aprovação vinculada à ação | 8A | IMPLEMENTADO |  |
| B51 | B-109 Encadeamento de passos | 8B | IMPLEMENTADO |  |
| B52 | B-110 Histórico de execução | 8B | IMPLEMENTADO |  |
| B53 | B-111 Validação após automação | 8B | IMPLEMENTADO |  |
| B54 | B-112 Circuit breaker | 8B | IMPLEMENTADO |  |
| B55 | B-113 Concorrência e travas | 8B | IMPLEMENTADO |  |
| B56 | B-114 Rundeck e AWX | 8B | IMPLEMENTADO | passo de runbook |
| B57 | B-116 Assistente de IA no desktop | 9B | PROPOSTO |  |
| B58 | B-117 Base de conhecimento local (RAG) | 9A | PROPOSTO | T31 detalha a curadoria |
| B59 | B-118 Sugestão de tratativa | 9B | PROPOSTO |  |
| B60 | B-119 Análise preventiva | 9D | PROPOSTO |  |
| B61 | B-075 Microsoft Teams | 6C | IMPLEMENTADO | fluxo do Workflows |
| B62 | B-076 Slack | 6C | IMPLEMENTADO | app com token de bot |
| B63 | B-077 E-mail | 6C | IMPLEMENTADO | SMTP ou Graph, à escolha |
| B64 | B-067 Renotificação de não atendidos | 6B | IMPLEMENTADO |  |
| B65 | B-068 Agrupamento de notificações | 6B | IMPLEMENTADO |  |
| B66 | B-066 Fila persistente de notificações | 6B | IMPLEMENTADO |  |
| B67 | B-027 Heartbeat do aplicativo e dos conectores | 2D | IMPLEMENTADO |  |
| B68 | B-028 Watchdog de progresso | 2D | IMPLEMENTADO |  |
| B69 | B-070 Webhook de entrada | 6B | IMPLEMENTADO |  |
| B70 | B-071 API genérica de alertas | 6B | IMPLEMENTADO |  |

### T — Complementos técnicos
| Origem | Item canônico | Fase | Estado | Observação |
|---|---|---|---|---|
| T01 | B-131 Baseline verificável | 0A | VALIDADO |  |
| T02 | B-017 Segredos em repouso e gravação no keyring | 1C | IMPLEMENTADO |  |
| T03 | B-018 Autorização por capacidade na API local e no MCP | 1C | IMPLEMENTADO |  |
| T04 | B-019 Segurança das ações pelo Telegram | 1C | IMPLEMENTADO |  |
| T05 | B-020 Execução segura de scripts e ações | 1C | IMPLEMENTADO |  |
| T06 | B-001 Conferir o código contra os requisitos de segurança | 1C | IMPLEMENTADO |  |
| T07 | B-005 Downtime automático e escalada para CRITICAL | 1D | IMPLEMENTADO |  |
| T08 | B-021 Segurança do downtime por GMUD | 1D | IMPLEMENTADO |  |
| T09 | B-022 Ações idempotentes com reconciliação | 2D | IMPLEMENTADO | resultado das ações em B-002 |
| T10 | B-023 Contrato de polling e isolamento de conectores | 2B | IMPLEMENTADO |  |
| T11 | B-024 Saúde da fonte e proteção contra falso OK | 2A | IMPLEMENTADO |  |
| T12 | B-006 Compatibilidade com versões dos monitores | 2E | PARCIAL | falhas corrigidas em B-134 a B-139 |
| T13 | B-064 Semântica do Zabbix: severidade, nomes e IDs | 6A | IMPLEMENTADO | nomes sem cortes |
| T14 | B-012 Dynatrace: ciclo de vida e ações | 6A | IMPLEMENTADO | fechamento com confirmação |
| T15 | B-008 Empacotamento Qt e som no executável | 3B | A VERIFICAR |  |
| T16 | B-003 CI executar os testes do fork | 3A | PARCIAL |  |
| T17 | B-030 Distribuição rastreável e rollback | 3B | PROPOSTO |  |
| T18 | B-046 Padrão de UX incremental | 4A | IMPLEMENTADO |  |
| T19 | B-048 Modelo canônico mínimo de eventos | 5A | IMPLEMENTADO |  |
| T20 | B-049 Histórico local persistente | 5A | IMPLEMENTADO |  |
| T21 | B-060 Dashboard operacional opcional | 5D | IMPLEMENTADO |  |
| T22 | B-009 Arquivos `status.json` e `events.jsonl` | 6B | IMPLEMENTADO |  |
| T23 | B-010 Webhook de transições | 6B | IMPLEMENTADO |  |
| T24 | B-082 Viabilidade: outros conectores | 6E | A VERIFICAR |  |
| T25 | B-078 SSO, OIDC e auxiliar de autenticação<br>B-079 Certificado de cliente (mTLS) | 6D | PARCIAL, IMPLEMENTADO | sem item próprio: dividido entre OIDC e mTLS |
| T26 | B-083 Motor de incidentes e correlação | 7B | IMPLEMENTADO |  |
| T27 | B-011 `dry_run` nas regras de automação | 8A | IMPLEMENTADO |  |
| T28 | B-115 Diagnóstico somente leitura | 8A | IMPLEMENTADO |  |
| T29 | B-120 Modelos locais e provedores externos | 9A | PROPOSTO | entregue em duas partes |
| T30 | B-121 Governança de agentes | 9A | PARCIAL | entregue em duas partes |
| T31 | B-117 Base de conhecimento local (RAG) | 9A | PROPOSTO |  |
| T32 | B-123 API REST versionada | 10A | IMPLEMENTADO |  |
| T33 | B-125 Serviço Windows e contêiner | 10B | IMPLEMENTADO | tarefa agendada; sem contêiner, por decisão do dono |
| T34 | B-126 Operação centralizada e multiusuário | 10C | PROPOSTO |  |
| T35 | B-047 Preservação dos recursos atuais | Transversal | JÁ EXISTENTE | recursos confirmados por leitura; regressão não executada |
| T36 | B-132 Contrato e governança por conector | Transversal | IMPLEMENTADO | `CONECTORES.md` |

### BR — Marca
| Origem | Item canônico | Fase | Estado | Observação |
|---|---|---|---|---|
| BR01 | [D12](DECISOES.md) | BR | Decisão registrada | decisão D12 e MARCA.md; registro documental, sem item de backlog |
| BR02 | B-014 Liberação jurídica da marca | BR-A | BLOQUEADO | nome escolhido não é marca liberada |
| BR03 | B-128 Plano visual e verbal da marca | BR-B | BLOQUEADO |  |
| BR04 | B-129 Migração técnica do nome | BR-B | BLOQUEADO | plano em BR-B e execução em BR-C |
| BR05 | B-130 Repositório e comunicação da marca | BR-C | BLOQUEADO |  |

### NV — Benchmark complementar
Catálogo complementar do dono, de 2026-12-17. A referência é um projeto externo de painel NOC, de código aberto; a identificação fica com o dono, fora do repositório. Foram lidos como texto o README, o histórico, a instalação, o backend, parte dos testes e, na página, o tratamento de mapas; nada foi executado nem copiado. *Extensão* não muda o estado do item existente; tudo aqui está PROPOSTO.

| Origem | Item canônico | Pacote | Tipo | Observação |
|---|---|---|---|---|
| NV01 Fluxo operacional de atendimento | B-145 | 8E | Novo |  |
| NV02 Visualizado sem ACK | B-145 | 8E | Novo | só por ação do operador |
| NV03 Assumir atendimento | B-099, B-126 | 8E, 10C | Extensão | assumir já existe localmente; faltam equipe e conflito central |
| NV04 Contadores por etapa | B-145 | 8E | Novo | exibidos no dashboard do B-060 |
| NV05 Tempo sem atendimento | B-054 | 8E | Extensão | MTTA e MTTR já existem |
| NV06 Retorno à fila | B-145 | 8E | Novo | ACK nunca removido sem autorização |
| NV07 Regras globais de triagem | B-146 | 8E | Novo | filtros, snooze e automação já existem, separados |
| NV08 Contrato genérico ITSM | B-140 | 6F | Novo | vale também para B-072 e B-073 |
| NV09 GLPI | B-141 | 6F | Novo |  |
| NV10 Abertura manual | B-141, B-072, B-073 | 6F, 6C | Novo + existente | o requisito já existia para Jira e ServiceNow |
| NV11 Abertura automática | B-143 | 6G | Novo | desligada por padrão |
| NV12 Visibilidade dos chamados | B-141, B-074 | 6F, 6C | Novo + extensão | no painel do B-042 |
| NV13 Follow-ups automáticos | B-143 | 6G | Novo |  |
| NV14 Resolução após recuperação estável | B-144 | 6G | Novo | apoia-se no B-024 |
| NV15 Fechamento controlado | B-144 | 6G | Novo |  |
| NV16 Reabertura | B-144 | 6G | Novo |  |
| NV17 Novo chamado relacionado | B-144 | 6G | Novo |  |
| NV18 Reconciliação externa | B-074 | 6C (GLPI antes do 6G) | Extensão | autoridade por campo já era critério |
| NV19 Chamado inacessível ou removido | B-074 | 6C (GLPI antes do 6G) | Extensão |  |
| NV20 Confirmação de escrita | B-142 | 6F | Novo | gate; mesma ideia do B-022 para monitores |
| NV21 Idempotência ITSM | B-142 | 6F | Novo | gate; reúne NV20 |
| NV22 Importação NagVis | B-148 | 7E | Novo |  |
| NV23 Importação de diagramas | B-148 | 7E | Novo |  |
| NV24 Associação de elementos | B-148 | 7E | Novo |  |
| NV25 OCR opcional | B-149 | 7E | Novo | depende de auditoria da dependência |
| NV26 Mapas aninhados | B-148, B-090 | 7E, 4C | Novo + extensão | mapa do B-094 preservado |
| NV27 Dependências nativas | B-150 | 7E | Novo | alimenta B-083, B-087 e B-094 |
| NV28 Identidade de cliente | B-151 | 8E | Novo | amplia o catálogo do B-091 |
| NV29 Indicadores por cliente | B-060, B-126 | 8E, 10C | Extensão | isolamento só no modo central |
| NV30 Control Room | B-152 | 5E | Novo |  |
| NV31 SSE | B-154 | 10B | Novo | parte do B-123 |
| NV32 Modo demonstração | B-153 | 5E | Novo |  |
| NV33 Autenticação corporativa da plataforma | B-155 | 10C | Novo | B-078 trata dos monitores |
| NV34 Nagios XI REST | B-147 | 6H | Novo | B-006 confere o conector atual |
| NV35 Microsoft Graph | B-156 | 6C | Novo | complementa B-075, B-077 e B-078 |
| NV36 Integration Health | B-157 | 6F | Novo | amplia B-027, B-028 e B-123 |

**Cobertura:** 36 de 36, sem descarte: 18 itens novos (B-140 a B-157) e extensões em 13 itens existentes.

**Duplicidades evitadas:** NV20 e NV21 são um só item, porque a releitura faz parte da idempotência. NV14 a NV17 são o mesmo ciclo. NV01, NV02, NV04 e NV06 são estados da mesma fila. NV22 a NV24 são uma só importação. NV03, NV05, NV18, NV19 e NV29 ampliam itens existentes, sem ID novo.

**Conferidos, sem mudança de estado:** B-024, B-027, B-028, B-060, B-083, B-084, B-094, B-099, B-100, B-122 e B-123 estão IMPLEMENTADOS. B-078 está PARCIAL. B-072 a B-077, B-079, B-090 e B-126 estão PROPOSTOS.

### CT — Catálogo de sistemas de chamados
Tabela do dono, de 2026-12-18, com dez sistemas. O funcionamento de cada um está em [ITSM-CATALOGO.md](ITSM-CATALOGO.md). A coluna de suporte MCP da tabela não foi conferida e não muda o plano ([D37](DECISOES.md#d37--catálogo-de-sistemas-de-chamados-2026-12-18)).

| Origem | Item canônico | Pacote | Tipo | Observação |
|---|---|---|---|---|
| CT01 Zendesk | B-158 | 6I | Novo |  |
| CT02 Freshdesk | B-159 | 6I | Novo |  |
| CT03 Freshservice | B-160 | 6I | Novo |  |
| CT04 HubSpot Service Hub | B-161 | 6I | Novo |  |
| CT05 Zoho Desk | B-162 | 6I | Novo |  |
| CT06 Jira Service Management | B-072 | 6C | Existente | extensão: alvo é o JSM |
| CT07 ServiceNow | B-073 | 6C | Existente | extensão |
| CT08 GLPI | B-141 | 6F | Existente | extensão |
| CT09 Movidesk | B-163 | 6I | Novo | token na URL |
| CT10 OTRS, Znuny e OTOBO | B-164 | 6I | Novo | um adaptador para os três |

**Cobertura:** 10 de 10: 7 itens novos e 3 extensões.

### Itens sem origem no catálogo
Vêm do roadmap anterior ou da inspeção do código: B-002 (Resultado confiável das ações), B-004 (Canal de segurança do fork), B-007 (Variáveis no tooltip de ações), B-013 (Telegram com bot real). B-133 (Limites de resposta e redirecionamentos) veio da conferência do B-001. B-165 e B-166 (interfaces) e B-167 a B-173 (visual novo do DashManage, [especificação](DASHMANAGE-UI.md)) vieram de pedidos do dono em 2026-12-21. B-174 e B-175 (origem do alerta e hipóteses descartadas) vieram de um comentário no LinkedIn, pedido do dono em 2026-12-22.

## Auditoria de cobertura (2026-12-14)
Cada ID foi comparado com o item canônico por significado, prioridade e critério de aceite.

### Contagem por tipo e estado
Uma origem conta uma vez no seu tipo, pelo estado do item canônico principal. Como há sobreposição, a soma das origens não é número de funcionalidades.

| Tipo de origem | IDs | PROPOSTO | A VERIFICAR | PARCIAL | JÁ EXISTENTE | BLOQUEADO |
|---|---|---|---|---|---|---|
| Forks e PRs | 28 | 9 | 7 | 12 | 0 | 0 |
| Benchmark | 70 | 67 | 0 | 3 | 0 | 0 |
| Complementos técnicos | 36 | 14 | 8 | 13 | 1 | 0 |
| Marca | 5 (BR01 é decisão) | 0 | 0 | 0 | 0 | 4 |
| **Itens canônicos** | **132** | **90** | **15** | **22** | **1** | **4** |

Contagem no momento da auditoria. Depois dela, B-131 (T01) passou de PARCIAL para VALIDADO, e B-015 (F01), B-016 (F02) e B-024 (F04, T11), de A VERIFICAR para IMPLEMENTADO. No pacote 1C, B-001 (T06), B-017 (T02, F23), B-018 (T03), B-019 (T04) e B-020 (T05) passaram para IMPLEMENTADO. No pacote 1D, B-005 (T07), B-021 (T08) e B-002 também. No pacote 2B, B-023 (F03, T10) e B-133. No pacote 2C, B-025 (F08, F22) e B-026 (F26). No pacote 2D, B-022 (T09), B-027 (B67) e B-028 (B68). No pacote 2E, B-006 (T12) passou para PARCIAL e originou B-134 a B-139, todos em IMPLEMENTADO.

### Sobreposições resolvidas
- **B-017** reúne T02, F23.
- **B-023** reúne F03, T10.
- **B-024** reúne F04, T11.
- **B-025** reúne F08, F22.
- **B-049** reúne B20, T20.
- **B-054** reúne B22, B23.
- **B-064** reúne F18, T13.
- **B-078** reúne F10, T25.
- **B-079** reúne F14, T25.
- **B-083** reúne B01, T26.
- **B-117** reúne B58, T31.
- **T25** foi dividido entre B-078 e B-079.

### Ajustes feitos pela auditoria
- **Prioridade:** B-008, B-009 e B-010 subiram de P2 para P1, como na origem (T15, T22 e T23). B-006 e B-082 registram a faixa original.
- **Critérios:** 36 itens receberam detalhe, limite ou nota de sequência no campo *Auditoria de cobertura*.
- **Dependências:** a ordem entre B-023 e B-024 foi invertida, porque o estado da fonte define o que a coleta pode concluir. B-034 e B-090 deixaram de depender de fases posteriores. B-022 passou para 2D.

### Divergências e lacunas
- **Estado atual × catálogo:** F05, F16, F18, F20, F24, F25, T13 e T35 descrevem capacidades que já existem no todo ou em parte. O backlog registra só o que falta conferir ou completar.
- **Plano anterior (*Master Engineering Plan*):** o documento original não está no repositório nem foi fornecido. A cobertura foi conferida pelos itens T01 a T36, que declaram consolidá-lo. Comparação direta: A VERIFICAR.
- **Forks:** só o estado público foi consultado; o código não foi analisado.
- **Execução:** nenhuma evidência de teste foi gerada nesta auditoria. Nenhum item está VALIDADO.

## Referências de estudo
Consulta em 2026-12-14. Foram conferidos o estado dos PRs e issues e a resposta dos links. **O diff dos forks e o conteúdo das páginas não foram analisados.** Antes de usar qualquer referência, conferir licença, autoria, versão, segurança e compatibilidade com o código atual.

### RF — Forks, PRs e projeto oficial
| Ref. | Assunto | Estado | Link |
|---|---|---|---|
| RF01 | Sanitização de logs, Simkimdm | PR aberto | <https://github.com/HenriWahl/Nagstamon/pull/1266> |
| RF02 | Robustez de polling/threads e engenharia, dferraes | Fork com envio em 2026-12 | <https://github.com/HenriWahl/Nagstamon/compare/master...dferraes:master> |
| RF03 | Token Zabbix, elkas88 | Fork com envio em 2025-10 | <https://github.com/HenriWahl/Nagstamon/compare/master...elkas88:master> |
| RF04 | Auth helper/OIDC | PR aberto | <https://github.com/HenriWahl/Nagstamon/pull/1196> |
| RF05 | Certificado de cliente | PR aberto | <https://github.com/HenriWahl/Nagstamon/pull/1022> |
| RF06 | Headless e exemplo Grafana, friesoft | PR aberto | <https://github.com/HenriWahl/Nagstamon/pull/1060> |
| RF07 | Build Windows, netmax79 | Fork com envio em 2026-07 | <https://github.com/HenriWahl/Nagstamon/compare/master...netmax79:master> |
| RF08 | Comentários, chaoscreater | Fork sem envio desde 2019 | <https://github.com/chaoscreater/Nagstamon---modded> |
| RF09 | Hosts UP | Fork sem envio desde 2016 | <https://github.com/AdamSadovsky/Nagstamon> |
| RF10 | Filtros avançados | Fork sem envio desde 2019 | <https://github.com/sidharrell/Nagstamon> |
| RF11 | Refresh orientado a WebSocket | Fork sem envio desde 2014 | <https://github.com/mizunokazumi/Nagstamon> |
| RF12 | Mudança de texto/saúde do monitor | Fork sem envio desde 2023 | <https://github.com/aleskxyz/Nagstamon/tree/status_update> |
| RF13 | Seleção e flicker | PRs #1226, #1222 e #1218 com merge; já na base do fork | <https://github.com/codemedic/Nagstamon><br><https://github.com/HenriWahl/Nagstamon/pull/1226><br><https://github.com/HenriWahl/Nagstamon/pull/1222><br><https://github.com/HenriWahl/Nagstamon/pull/1218> |
| RF14 | Wrap de mensagens em tela cheia | Fork sem envio desde 2015 | <https://github.com/schurzi/Nagstamon> |
| RF15 | Prazo global no encerramento | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1259> |
| RF16 | Evitar regravação de senhas | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1258> |
| RF17 | Paginação Zabbix | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1110> |
| RF18 | Severidade do problema Zabbix | Fork sem envio desde 2020 | <https://github.com/momiji/Nagstamon> |
| RF19 | Instalador Windows lento | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1194> |
| RF20 | Startup/ownership de layout | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1223> |
| RF21 | SolarWinds Orion experimental | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/796> |
| RF22 | MikroTik The Dude experimental | Fork sem envio desde 2014 | <https://github.com/gquadro/Nagstamon> |
| RF23 | Problemas históricos Nagios/Zabbix | Issues abertas | <https://github.com/HenriWahl/Nagstamon/issues/1230><br><https://github.com/HenriWahl/Nagstamon/issues/1213><br><https://github.com/HenriWahl/Nagstamon/issues/1174> |
| RF24 | Startup sem monitor acessível | Issues abertas | <https://github.com/HenriWahl/Nagstamon/issues/1127><br><https://github.com/HenriWahl/Nagstamon/issues/1103> |
| RF25 | Separadores de nomes Zabbix | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1177> |
| RF26 | Dependências Qt ausentes | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1170> |
| RF27 | TLS Livestatus | PR fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1221> |
| RF28 | Filtro IcingaDBWeb/host groups | #1269 aberto; #1231 fechado sem merge | <https://github.com/HenriWahl/Nagstamon/pull/1269><br><https://github.com/HenriWahl/Nagstamon/pull/1231> |
| RF29 | Checkmk, autenticação e falso vazio | Fork com envio em 2026-07 | <https://github.com/HenriWahl/Nagstamon/compare/master...maximilian1001:master> |
| RF30 | Conectores antigos Monitos | PRs fechados sem merge; fork sem envio desde 2018 | <https://github.com/studost/Nagstamon><br><https://github.com/HenriWahl/Nagstamon/pull/520><br><https://github.com/HenriWahl/Nagstamon/pull/553> |
| RF31 | Alertmanager e sessões/identidade | Fork com envio em 2026-02 | <https://github.com/HenriWahl/Nagstamon/compare/master...stearz:master> |
| RF32 | Redirecionamento Entra/Alertmanager | Fork com envio em 2026-06 | <https://github.com/lunachocken/Nagstamon-entra-alertmanager-fix> |
| RF33 | Contribuições do proprietário | PRs abertos | <https://github.com/HenriWahl/Nagstamon/pull/1273><br><https://github.com/HenriWahl/Nagstamon/pull/1274><br><https://github.com/HenriWahl/Nagstamon/pull/1275> |

Vários forks não declaram uma licença reconhecida pelo GitHub; a licença precisa ser conferida no próprio arquivo.

### RM — Mercado e documentação técnica
| Ref. | Fonte e conceitos | Link | Acesso |
|---|---|---|---|
| RM01 | Alerta: deduplicação, correlação, tags, ambientes | <https://docs.alerta.io/gettingstarted/tutorial-4-alerts.html> | responde |
| RM02 | Alerta: API, ciclo de vida, heartbeats | <https://docs.alerta.io/server.html> | responde |
| RM03 | Alertmanager: agrupamento, roteamento, inhibition, silences | <https://prometheus.io/docs/alerting/latest/alertmanager/><br><https://prometheus.io/docs/alerting/latest/configuration/> | responde |
| RM04 | Keep AIOps: consolidação, filtros, enriquecimento, workflows e incidentes | <https://github.com/keephq/keep><br><https://www.keephq.dev/> | responde |
| RM05 | PRTG: hierarquia de dispositivos, favoritos e visão de sensores | <https://www.paessler.com/manuals/prtg-multiboard/devices><br><https://www.paessler.com/manuals/prtg-multiboard/compare-sensors> | responde |
| RM06 | PagerDuty: ciclo de vida, escalonamento, prioridades, analytics | <https://support.pagerduty.com/> | responde |
| RM07 | BigPanda: correlação, contexto, topologia e RCA | <https://docs.bigpanda.io/> | responde |
| RM08 | Thruk: filtros, processos de negócio, relatórios | <https://www.thruk.org/> | responde |
| RM09 | ilert: plantão, políticas de escalonamento, canais | <https://docs.ilert.com/><br><https://docs.ilert.com/on-call-management-and-escalations/on-call-schedules><br><https://docs.ilert.com/on-call-management-and-escalations/escalation-policies> | responde |
| RM10 | SIGNL4: alertas, responsabilidade e resposta | <https://www.signl4.com/> | responde |
| RM11 | incident.io: catálogo, incidentes, passagem e pós-incidente | <https://incident.io/><br><https://docs.incident.io/> | responde |
| RM12 | Rundeck: jobs parametrizados, workflows e atividade | <https://docs.rundeck.com/docs/manual/jobs/index.html><br><https://docs.rundeck.com/docs/manual/08-activity.html> | responde |
| RM13 | AWX: automação e controle de execução | <https://ansible.readthedocs.io/projects/awx/> | responde |
| RM14 | Jira Cloud: REST/webhooks | <https://developer.atlassian.com/cloud/jira/platform/rest/v3/intro><br><https://developer.atlassian.com/cloud/jira/platform/webhooks/> | responde |
| RM15 | ServiceNow: APIs e ITSM | <https://developer.servicenow.com/> | responde |
| RM16 | Teams: Workflows/webhooks, cartões e políticas | <https://learn.microsoft.com/microsoftteams/platform/webhooks-and-connectors/how-to/add-incoming-webhook><br><https://learn.microsoft.com/connectors/teams/> | responde |
| RM17 | Slack: API e mensagens | <https://api.slack.com/> | responde |
| RM18 | Datadog: monitoramento e notificações | <https://docs.datadoghq.com/monitors/> | responde |
| RM19 | Grafana: JSON/Infinity | <https://grafana.com/docs/learning-paths/infinity-json/> | responde |
| RM20 | Zabbix: API e compatibilidade por versão | <https://www.zabbix.com/documentation/current/en/manual/api> | responde |
| RM21 | Dynatrace: APIs e observabilidade | <https://docs.dynatrace.com/> | responde |
| RM22 | Nagios XI: documentação | <https://www.nagios.com/documentation/> | respondeu 404; A VERIFICAR |
| RM23 | MCP: especificação | <https://modelcontextprotocol.io/> | responde |
| RM24 | Ollama: execução local | <https://docs.ollama.com/> | respondeu 403; A VERIFICAR |
| RM25 | Kestra e n8n: workflows e integrações | <https://kestra.io/docs><br><https://docs.n8n.io/> | responde |
| RM26 | Segurança, OWASP e cadeia de suprimentos | <https://owasp.org/><br><https://osv.dev/><br><https://github.com/pypa/pip-audit><br><https://cyclonedx.org/> | responde |
| RM27 | Projeto externo de painel NOC: triagem, ciclo de chamados, mapas e saúde das integrações | identificação mantida pelo dono, fora do repositório | código lido em 2026-12-17; demonstração não aberta |
| RM28 | GLPI: API antiga, API v2 e ciclo do chamado | <https://help.glpi-project.org/documentation/modules/configuration/general/api/api><br><https://help.glpi-project.org/documentation/modules/configuration/general/api/restful-api-v2><br><https://help.glpi-project.org/documentation/modules/assistance/tickets/ticketlifecycle> | lido em 2026-12-17 |
| RM29 | NagVis: mapas e formato `.cfg` | <https://github.com/NagVis/nagvis> | só o estado do repositório; formato A VERIFICAR |
| RM30 | Apache 2.0 e GPL: compatibilidade | <https://www.apache.org/licenses/GPL-compatibility> | lido em 2026-12-17 |
| RM31 | Documentação pública das APIs dos sistemas de chamados do catálogo | sites oficiais de cada fabricante | resumo de 2026-12-18, sem teste; conferir antes de cada adaptador |
