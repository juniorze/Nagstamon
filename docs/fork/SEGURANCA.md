# Requisitos de segurança e engenharia

Critérios permanentes para implementações futuras. Não são tarefas autorizadas nem declaração de conformidade ou certificação. O resultado da última conferência do código (B-001) está [no fim](#conferência-do-código-2026-12-14).

Este arquivo é público: **não registre aqui detalhes exploráveis de falhas pendentes.** O canal privado do fork está em [`SECURITY.md`](../../SECURITY.md).

## Conexões
- TLS validado por padrão em todos os caminhos de saída, com CA personalizada e sem recuo inseguro automático.
- Limites de tempo, tamanho, concorrência e frequência. Redirecionamentos seguros.
- Sessões e credenciais isoladas por conector e destino.

## Segredos
- Keyring do sistema quando disponível. Ofuscação não é criptografia.
- Senhas, tokens, cookies, cabeçalhos, chaves de API, dados de proxy e certificados nunca entram em logs, artefatos ou repositório.
- Sem novo cache persistente de segredos; reter o mínimo em memória. Proteger as permissões dos arquivos locais. Prever rotação e revogação de tokens.

## API local, MCP e Telegram
- Escuta em loopback por padrão, com autenticação e autorização por capacidade, separando leitura de escrita.
- Validação de origem quando aplicável, proteção contra replay, limite de frequência e de entrada.
- O token de `agent_api_read.json` nunca age, qualquer que seja a configuração. O de `agent_api.json` segue *Agents may*.
- MCP e Telegram seguem a mesma política. Ação não autorizada é negada por padrão.
- Validar destino, duração, estado e parâmetros. A aprovação do usuário não substitui a autorização.
- Auditoria sem segredos.

## DashManage
- Só 127.0.0.1. Entra quem abriu pelo menu: chave de uso único por um minuto, trocada por cookie de sessão `HttpOnly`, `Secure` e `SameSite=Strict`, que acaba com o Nagstamon. Nada fica em `localStorage` nem `sessionStorage`.
- `Host`, `Origin` e `Sec-Fetch-Site` conferidos, cabeçalho próprio exigido e sem CORS; política de conteúdo que só aceita os arquivos da página.
- Texto de monitor é mostrado como texto, nunca como HTML. Credenciais não são enviadas à página; do endereço de um monitor só vai o nome do servidor.
- Escrita só do que está numa lista fixa: exige sessão, `Origin` da própria página, JSON, limite por minuto e um identificador aceito uma única vez, mesmo quando a resposta foi erro.
- A imagem de um mapa importado (`/api/map/picture`) exige sessão e cabeçalho próprio como o resto, só pode ser `background.png` ou `background.jpg` da pasta do mapa e tem tipo e tamanho conferidos a cada leitura.
- O fluxo de mudanças (`/api/stream`) tem as mesmas conferências, acaba com a sessão, é limitado a 4 e larga quem não lê em 10 segundos. As preferências guardadas só aceitam aparência, colunas, ordem e grupo, de uma lista fixa: nenhum texto livre, busca, monitor ou segredo.
- Comando ao monitor pede confirmação, passa pelas recusas da API local (estado incerto, resultado desconhecido) e é registrado em `agent_actions.log` como `dashmanage`.
- Configurações e cadastros são validados pelo aplicativo, todos ou nenhum. Comandos e programas não são mostrados nem mudados pela página.
- Senhas, chaves e tokens podem ser trocados ou removidos pela página, mas nunca são enviados a ela. Se o endereço que recebe o segredo mudar, o segredo precisa ser digitado de novo.
- Ignorar o certificado de um monitor pede confirmação. Ação com senha no endereço e certificado em pasta de rede só na janela.

## Scripts e runbooks
- Executáveis permitidos, argumentos estruturados e validados, nenhum shell com dados não confiáveis.
- Tempo máximo, limite de saída e de concorrência, circuit breaker, permissões mínimas, `dry_run` e idempotência.

## Downtime automático
- Avaliar o risco de uma supressão iniciada em `WARNING` esconder a escalada para `CRITICAL`.
- Tratar fuso, horário de verão, escopo da regra, falhas de envio, reconciliação e recheck.

## Autenticação própria ou interface web, se existirem
- Hash forte de senhas (Argon2id ou bcrypt, conforme o contexto) e controle de sessão.
- Cookies `HttpOnly`, `Secure` e `SameSite`, proteção contra CSRF e validação no backend.
- Nenhum token em `localStorage` ou `sessionStorage`, nem segredo em variável pública. Limpar dados transitórios.

## ITSM e atendimento, se existirem
- Falha, lacuna ou reinício do monitor e recurso ausente nunca resolvem nem fecham chamado.
- Reconhecimento não é resolução, visualização não é atendimento e chamado encerrado não é recuperação técnica.
- Escrita automática desligada por padrão, com política explícita, simulação, teto, limite de concorrência e desligamento geral.
- Toda escrita tem identidade própria, releitura e reconciliação. Um só processo escreve até haver garantia contra efeitos duplicados.
- Auditoria com operador, origem, horário, alvo e resultado.
- No modo central, o isolamento entre clientes é conferido no backend em consulta, stream, exportação e ação. Nenhuma operação multiusuário usa SQLite exposto em rede.

## Arquivos e textos de terceiros
- Alertas, chamados, diagramas e documentos são entrada não confiável: escapar na saída e limitar tipo real, tamanho e dimensões.
- SVG importado não executa script, evento nem CSS ativo e não carrega recurso externo.

## Dependências e CI
- Inventário com procedência, licença compatível com a GPL v2 e CVEs (pip-audit, OSV ou ferramenta oficial em uso).
- Pacotes do npm (pasta `web/`): versões exatas, instalação sem executar scripts, `npm audit` e assinaturas no CI, licenças conferidas em `tests/test_web_page.py` e avisos em `licenses.txt`, junto dos arquivos gerados.
- Versões fixadas conforme o projeto; atualizações pequenas e homologadas.
- Varredura de segredos, SBOM e CI com permissões mínimas.
- Não copiar bibliotecas nem trechos de outros forks sem verificar direitos, licença e autoria.

## Validação de cada entrega
- Testes unitários, integração com mocks, regressão, falhas de rede, smoke no Windows e na interface, lint, `pip check`, CVEs e revisão do diff.
- Usar os comandos oficiais do projeto e informar falhas preexistentes, testes pulados e limitações. Nunca testar em produção.
- Definir rollback, migração de configuração, reversibilidade e compatibilidade.

## Conferência do código (2026-12-14)
Leitura do código e testes locais depois do pacote 1C (B-001), com as linhas de downtime e resultado atualizadas após o 1D e a de conexões após o 2B. Não é auditoria externa. Cada lacuna aponta para o seu item no [backlog](BACKLOG.md).

| Requisito | Situação | Evidência ou item da lacuna |
|---|---|---|
| TLS validado em todos os caminhos | atendido | B-016, `tests/test_tls.py` |
| Limites e redirecionamentos nas conexões | atendido | B-023, B-133, `tests/test_polling.py` |
| Sessões e credenciais isoladas por conector | atendido | uma sessão por servidor em `servers/Generic.py` |
| Keyring, rotação e remoção | atendido | B-017, `tests/test_keyring.py` |
| Segredos fora de logs e do repositório | atendido | B-015; varredura de padrões conhecidos no histórico do Git sem resultado |
| Permissões dos arquivos locais | parcial | aplicadas em configuração e token da API no Linux e no macOS; teste ainda não executado nesses sistemas |
| Loopback, token e autorização por capacidade | atendido | B-018, `tests/test_access.py` |
| Origem, replay, frequência e entrada | atendido | B-018 |
| MCP e Telegram na mesma política | parcial | compartilham a validação e o estado da fonte; cada canal tem a sua chave de acesso |
| Validar alvo, duração e resultado | atendido | B-002, B-021, `tests/test_action_results.py` |
| Auditoria sem segredos | atendido | `agent_actions.log`, `automation.log`; textos do `alert_history.sqlite3` também são mascarados; relatórios exportados não levam mensagens nem comentários, e o CSV neutraliza fórmulas; `status.json` e `events.jsonl`, opcionais, levam nomes e mensagens mascaradas |
| Scripts: argumentos, tempo, saída e concorrência | atendido | B-020 |
| Scripts: lista de caminhos e ambiente mínimo | parcial | disponíveis, mas opcionais, para preservar automações existentes |
| Entrada de alertas: assinatura, replay, limite e alcance | atendido | B-070 e B-071: só 127.0.0.1, desligada por padrão, HMAC com horário e ID único, segredo por origem no keyring, recusa de navegador (`Origin` e `Host`); nada recebido reconhece ou fecha; pode iniciar regra de automação já configurada |
| Aprovação presa à ação | atendido nos runbooks | B-108: uso único, 5 minutos, conferida no núcleo contra alvo, parâmetros, comando, script e estado; no encadeamento (B-109), uma por passo, com validade de até 65 minutos; regras automáticas não passam por ela |
| Webhook de saída: TLS, assinatura, replay e segredo | atendido | B-010: só HTTPS fora do próprio computador, sem redirecionamento, HMAC opcional com horário, endereço e segredo no keyring; a resposta é ignorada |
| `dry_run` de scripts | atendido | B-011: nada é iniciado; o geral prevalece sobre a regra |
| Circuit breaker e idempotência | atendido | B-112, opcional por regra; B-022 e B-028 |
| Downtime automático: escalada, fuso e escopo | atendido | B-005, B-021; limites no backlog |
| Autenticação própria ou interface web | não se aplica | não existem |
| Inventário de CVEs e licenças | parcial | CVEs conferidas a cada push e toda segunda-feira pelo job `audit` (B-032); licenças conferidas à mão em 2026-12-14 |
| Versões fixadas, SBOM e testes no CI | parcial | versões em `windows-lock.txt` e suíte no CI (B-003, B-032); sem SBOM |
| Canal próprio de segurança | parcial | `SECURITY.md` publicado, mas o formulário que ele indica está desativado no GitHub (conferido em 2026-12-17); falta o dono ativar e testar (B-004) |

**Dependências:** os 56 pacotes do ambiente foram consultados no [OSV](https://osv.dev/). Só o `pip` 26.1.2 apareceu (GHSA-qwm4-qh6w-59xr, PYSEC-2026-3721). Ele é ferramenta de instalação, não é usado pelo aplicativo; a mitigação é atualizá-lo no ambiente. O risco residual são falhas ainda não publicadas e versões diferentes no build.

**Licenças:** PyQt6 e PyQt6-WebEngine são GPL v3, e `requests-ecp` é GPL v3 ou posterior. O projeto é GPL v2 ou posterior, então a combinação distribuída segue a GPL v3. As demais são permissivas, PSF, MPL ou só de desenvolvimento. O `pypiwin32` não declara licença nos metadados: A VERIFICAR.

## Referências
- [OWASP ASVS](https://owasp.org/www-project-application-security-verification-standard/)
- [OWASP Top 10](https://owasp.org/www-project-top-ten/)
- [Model Context Protocol](https://modelcontextprotocol.io/)
