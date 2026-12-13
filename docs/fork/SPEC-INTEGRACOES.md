# Spec: aba "Integrações" (MCP, Telegram) e tema na interface

Regra: tudo fica no `nagstamon.conf` de cada usuário, editável pela tela de Configurações. Nada depende da máquina de quem desenvolve.

## 1. Tema (aba Aparência, já existe)
- Combo "Tema": `NOC (escuro)` / `Clássico` → `conf.ui_theme`. Aplica ao salvar (reinício se preciso, com aviso).

## 2. MCP (aba Integrações)
- Checkbox "Ativar API local para agentes de IA" → `conf.agent_api_enabled`; liga/desliga a API sem reiniciar.
- Status: porta atual / "desligada".
- Botões "Copiar comando" para Claude Code, Codex, Antigravity e genérico. O comando é montado na hora com o Python e o caminho do `nagstamon_mcp.py` **da instalação de quem está usando** (e `--config-dir` se não for o padrão). Assim cada usuário conecta o seu agente sem editar nada à mão.
- Rodando pelo exe (sem Python): o exe passa a aceitar `nagstamon.exe --mcp` como servidor MCP stdio, então o comando copiado aponta para o próprio exe.

## 3. Telegram (aba Integrações)
Campos (salvos no conf; token guardado como as senhas dos servidores, via keyring quando ativo):
- Ativar Telegram; Token do bot (BotFather); IDs de chat permitidos (lista); botão "Testar" (envia mensagem de teste).
- Enviar alertas: sim/não. Usa **os mesmos filtros de estado das notificações** do Nagstamon.
- Aceitar comandos: sim/não.

Funcionamento:
- Long polling (`getUpdates`) em thread própria; não abre porta nem exige IP público. Só biblioteca padrão.
- Mensagem de chat fora da lista é ignorada.
- Comandos: `/status`, `/problemas` (lista numerada), `/ack N [comentário]`, `/recheck N`, `/downtime N minutos [comentário]`. N é o número da última `/problemas` do chat (decisão D9: nomes de serviço têm espaços).
- Ações (ack, recheck, downtime) pedem confirmação por botão inline (Confirmar/Cancelar) antes de executar e são registradas em `agent_actions.log`, igual às do MCP.
- Reaproveita a mesma camada de ações do `agent_api.py` (sem duplicar lógica).

## Testes
- Unitários: parser de comandos, filtro de chat, formatação de alerta, montagem do comando MCP. Telegram mockado (sem rede).
- Nenhum teste toca Nagios real.
