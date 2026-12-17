# Nagstamon com agentes de IA (MCP)

Qualquer pessoa que use este fork pode ligar o Nagstamon ao seu agente: Claude Code, Codex, Antigravity ou qualquer cliente MCP. O agente consulta os alertas ao vivo e pode reconhecer, agendar downtime e pedir recheck.

## Como funciona
```
agente (Claude Code / Codex / Antigravity)
   │ MCP stdio
nagstamon_mcp.py  ── lê <pasta de config>/agent_api.json (porta + token)
   │ HTTP 127.0.0.1 + token
Nagstamon aberto (agent_api.py) ── usa as sessões já autenticadas ──▶ Nagios / Zabbix
```
- O Nagstamon precisa estar aberto, com ou sem janela (`nagstamon_headless.py`). Ao iniciar, ele sobe a API local numa porta livre e grava `agent_api.json` com a porta e um token novo a cada execução.
- A API só aceita conexões da própria máquina (`127.0.0.1`) e com o token. Senhas nunca passam pelo MCP.
- Toda ação feita por agente é registrada em `<pasta de config>/agent_actions.log` (JSON Lines).
- Só leitura ou leitura e ações: Configurações → *Integrations* → *Agents may*. Vale na hora e para todos os agentes. O padrão permite ações.
- Ligar/desligar: Configurações → *Integrations* → "Enable local API for AI agents" (vale na hora, sem reiniciar).

## Jeito fácil: copiar da interface
Configurações → *Integrations* → escolha o agente em "Connect agent" → **Copy**. O texto já vem com o caminho da sua instalação (Python + `nagstamon_mcp.py` rodando pelo código-fonte, ou `nagstamon.exe --mcp` no exe) e com `--config-dir` quando a pasta não é a padrão. Cole no terminal (Claude Code) ou no arquivo de configuração do agente. As seções abaixo explicam o mesmo à mão.

## Ferramentas
| Ferramenta | Efeito |
|---|---|
| `get_status` | Contagem de problemas por servidor, estado da fonte (`state`), última coleta válida (`last_success`) e erros de conexão |
| `list_problems` | Problemas atuais, do pior para o melhor; filtros `server`, `min_severity`, `include_handled`. `uncertain_servers` lista os monitores sem dados atuais |
| `acknowledge` | Reconhece um problema (`comment`, `sticky`, `notify`, `persistent`) |
| `schedule_downtime` | Downtime a partir de agora (`hours`, `minutes`, `comment`, `fixed`) |
| `recheck` | Força nova checagem |

As ações só valem para hosts e serviços que estão na lista atual de problemas. Os valores padrão (comentários, sticky etc.) vêm do Settings do Nagstamon.

### Resultado das ações
A resposta traz `outcome`: `confirmed` (o monitor aceitou) ou `unknown` (o comando pode ter chegado, mas não houve confirmação; confira no monitor antes de repetir). Ação recusada ou não oferecida pelo monitor volta como erro. `ok` só é verdadeiro com confirmação. Em `list_problems`, `escalated` marca um serviço que virou `CRITICAL` durante o downtime automático noturno.

## Instalação
Nos exemplos, `<repo>` é a pasta deste repositório e `<python>` é o Python com o qual você roda o script (só usa a biblioteca padrão; qualquer Python 3.9+ serve).
Se o Nagstamon usa uma pasta de configuração diferente de `~/.nagstamon`, acrescente `--config-dir <pasta>` aos argumentos.

### Claude Code
```powershell
claude mcp add nagstamon --scope user -- <python> <repo>\nagstamon_mcp.py
```
Depois, numa conversa: "quais alertas críticos estão abertos no Nagstamon?".

### Codex
Em `~/.codex/config.toml`:
```toml
[mcp_servers.nagstamon]
command = "<python>"
args = ["<repo>\\nagstamon_mcp.py"]
```

### Antigravity
Em *Manage MCP Servers → View raw config* (`mcp_config.json`):
```json
{
  "mcpServers": {
    "nagstamon": {
      "command": "<python>",
      "args": ["<repo>\\nagstamon_mcp.py"]
    }
  }
}
```

### Outros clientes MCP
Qualquer cliente com transporte stdio: comando `<python>`, argumento `<repo>/nagstamon_mcp.py`.

## Segurança
- Em só leitura, as ferramentas de ação continuam na lista do agente, mas são recusadas, e a tentativa fica no registro.
- Cada ação leva um identificador próprio e só é executada uma vez. Há limite de 60 ações e 300 consultas por minuto. Pedidos vindos de páginas web são recusados.
- Os agentes pedem confirmação antes de chamar ferramentas que alteram estado, conforme a configuração de permissões de cada um. As ferramentas de ação são marcadas como não somente leitura (`readOnlyHint: false`).
- Um programa que só consulta deve usar `agent_api_read.json`, cujo token nunca age.
- Quem consegue ler a pasta de configuração consegue usar o token, o mesmo nível de acesso de quem já lê o `nagstamon.conf`.
- O token muda a cada vez que o Nagstamon abre. Se o app fechar, o `agent_api.json` antigo pode ficar na pasta, mas não serve para nada: o MCP avisa que o Nagstamon não está acessível.

## Limitações atuais
- Rodando pelo código-fonte, o cliente chama `nagstamon_mcp.py` com Python. Na versão empacotada, `nagstamon.exe --mcp` serve MCP sem uma instalação separada do Python.
- Se as ferramentas aparecem, mas a consulta falha, verifique se a instância aberta está com a API habilitada e usa o mesmo perfil informado em `--config-dir`. A presença de `agent_api.json` também pode indicar uma execução anterior já encerrada.
- Se a resposta disser *restart the MCP client*, o cliente foi aberto antes da atualização do Nagstamon: feche e abra o agente.
- Ainda não há aviso ativo (push) para o agente a cada alerta. Os próximos passos no roadmap são o arquivo `status.json`/`events.jsonl` e o webhook.
