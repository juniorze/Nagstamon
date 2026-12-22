# Nagstamon Fork por juniorze: alertas do Nagios e do Zabbix para NOC no Windows 11

[![fork-ci](https://github.com/juniorze/Nagstamon/actions/workflows/fork-ci.yml/badge.svg?branch=feature%2Fnagios-zabbix-automation)](https://github.com/juniorze/Nagstamon/actions/workflows/fork-ci.yml)
![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB)
![Windows 11](https://img.shields.io/badge/Windows-11-0078D4)
[![License: GPL v2](https://img.shields.io/badge/License-GPL_v2-blue)](LICENSE)
[![MCP server included](https://img.shields.io/badge/MCP-server_included-4B8BBE)](docs/use-cases/mcp-claude-desktop.md)

[English](README.md) | **Português (Brasil)**

**O Nagstamon Fork (juniorze/Nagstamon) é um monitor de alertas gratuito para Windows 11 que reúne Nagios e Zabbix em uma só janela, com relatório de turno, runbooks com aprovação e um servidor local do Model Context Protocol (MCP) para assistentes de IA.**

Em números: 5 conectores (3 para Nagios e Zabbix, 2 experimentais para Dynatrace e Nagios XI), prioridades P1 a P5, 10 sistemas de chamados (3 suportados, 7 experimentais), 5 ferramentas MCP e uma página web local com 20 seções. O histórico, os relatórios e a página ficam no seu computador.

Este é um fork não oficial. O [Nagstamon original](https://github.com/HenriWahl/Nagstamon) foi criado por Henri Wahl e colaboradores, que não endossam nem dão suporte a este.

A interface do programa e o guia completo estão em inglês.

## Problema e solução

| Problema do NOC ou do plantão | O que este fork faz |
|---|---|
| Alertas espalhados em vários servidores Nagios e Zabbix | Mostra todos em uma lista, com busca, favoritos e áreas de trabalho |
| Ninguém sabe o que aconteceu no turno anterior | Guarda o histórico local e gera o relatório de turno em CSV, JSON ou PDF |
| Tudo parece igualmente urgente | Dá prioridade P1 a P5 e prazo de SLA pelas suas regras |
| A mudança planejada (GMUD) enche a tela de alertas | Agenda downtime no Nagios por palavras do nome do serviço |
| Cada analista trata o alerta de um jeito | Oferece runbooks com versão, e cada passo precisa de aprovação |
| O assistente de IA não enxerga o monitoramento | Responde por um servidor MCP local, só de leitura se você quiser |

## Nagstamon original ou este fork?

| | [Nagstamon original](https://github.com/HenriWahl/Nagstamon) | Este fork (juniorze) |
|---|---|---|
| Sistemas de monitoramento | Mais de 20, entre eles Icinga, Checkmk, Centreon e Prometheus | Nagios e Zabbix; experimentais: Dynatrace e Nagios XI (só leitura) |
| Plataformas | Windows, Linux e macOS | Windows 11 |
| Instalador | Sim | Ainda não, roda pelo código-fonte |
| Servidor MCP para assistentes de IA | Não | Sim, 5 ferramentas |
| Histórico e relatório de turno (CSV, JSON, PDF) | Não | Sim |
| Prioridades P1 a P5 e SLA | Não | Sim |
| Runbooks com aprovação | Não | Sim |
| Downtime automático por horário ou GMUD | Não | Sim, no Nagios |
| Tema escuro para NOC | Não | Sim, com opção do clássico |
| Telegram, Microsoft Teams, Slack e e-mail | Não | Sim, opcional |
| Chamados em Jira, GLPI e ServiceNow | Não | Sim, opcional |
| Página web local | Não | Sim, DashManage |

Comparado com o código do original no commit [`c4580e92`](https://github.com/HenriWahl/Nagstamon/commit/c4580e92) (22/11/2026). Prefira o original se precisar de outro sistema de monitoramento, Linux, macOS ou instalador.

## Instalar no Windows 11

É preciso ter Git e Python 3.14. No PowerShell:

```powershell
git clone https://github.com/juniorze/Nagstamon.git
cd Nagstamon
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\build\requirements\windows.txt -c .\build\requirements\windows-lock.txt
.\.venv\Scripts\python.exe .\nagstamon.py
```

Depois, cadastre um monitor em **Settings → Servers**. Perfis existentes do Nagstamon podem ser usados; conectores que não existem neste fork são ignorados.

Para conhecer sem nenhum monitor, abra a demonstração com alertas fictícios: `.\.venv\Scripts\python.exe .\nagstamon_demo.py`

## Perguntas frequentes

### Como conecto o Nagios ou o Zabbix ao Claude ou a outra IA por MCP?
Cadastre os monitores neste fork, deixe-o aberto e copie a configuração do seu cliente em **Settings → Integrations → Connect agent**. O assistente consulta o Nagstamon em execução e nunca recebe as senhas dos monitores. Veja o [passo a passo](docs/use-cases/mcp-claude-desktop.md) (em inglês).

### Como gerar um relatório de passagem de turno?
Em **Windows → Reports... → Shift report**, exporte em CSV, JSON ou PDF. **Hand over...** acrescenta quem assume e os próximos passos. O relatório só conhece o que o programa viu enquanto estava aberto, e informa quanto do período foi observado.

### Como silenciar os alertas do Nagios durante uma GMUD?
Em **Settings → GMUD**, informe o número, as palavras do nome do serviço e a data de fim. O fork agenda o downtime para os alertas `WARNING` e `CRITICAL` que combinarem. Veja o [exemplo](docs/use-cases/nagios-auto-downtime-gmud.md) (em inglês).

### Funciona com a configuração que eu já tenho?
Sim. Ele lê a mesma pasta, `%USERPROFILE%\.nagstamon`. Use uma cópia se quiser manter o Nagstamon original ao lado.

### Quais versões foram testadas?
Nagios 4.5.11 e 4.5.15, e Zabbix 7.0 e 7.4, em laboratório local. O downtime de um só problema exige Zabbix 6.2 ou mais novo.

### Os meus alertas vão para a internet?
Não por conta própria. Só saem do computador pelo que você configurar, como Telegram, Teams, chamados, webhook ou um assistente de IA em nuvem.

### É gratuito?
Sim, sob a [GNU General Public License, versão 2](LICENSE).

## Mais informações

- [Guia do usuário](docs/fork-user-guide.md) (em inglês), com todos os recursos
- [Lista completa de recursos](README.md#all-features) (em inglês)
- [Como relatar uma falha de segurança](SECURITY.md)

## Situação do projeto

Em uso pelo código-fonte com um Nagios real. As integrações foram testadas com simulações, ainda não com todos os sistemas reais.

## Licença e créditos

O Nagstamon é distribuído sob a [GPL v2](LICENSE). Projeto original: [HenriWahl/Nagstamon](https://github.com/HenriWahl/Nagstamon), de Henri Wahl e colaboradores. Fork: José Wilson ([juniorze](https://github.com/juniorze)).
