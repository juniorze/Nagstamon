# Visão do produto

> **MEERONANCE — projeto em evolução a partir do Nagstamon.** MEERONANCE é o nome planejado. O nome em uso no aplicativo, no pacote e no repositório continua sendo *Nagstamon Fork* / `nagstamon`. Regras do nome e condições para adotá-lo: [MARCA.md](MARCA.md).

Este documento descreve o destino do produto. O que já existe está em [ARQUITETURA.md](ARQUITETURA.md#capacidades-confirmadas); o que está planejado, em [ROADMAP.md](ROADMAP.md).

## Propósito
Transformar sinais dispersos em informações contextualizadas e respostas operacionais coordenadas, contribuindo para a continuidade dos serviços.

**Categoria proposta:** *Open Source Operational Intelligence* — plataforma open source de inteligência operacional, NOC e AIOps. AIOps é destino: hoje o produto não faz correlação, previsão nem análise de causa.

## Conceito
Nagios, Zabbix, Dynatrace e outros conectores observam partes do ambiente. O núcleo consolida os sinais, interpreta o contexto, correlaciona eventos e apoia ações coordenadas.

Fluxo conceitual: observar → detectar → interpretar → correlacionar → priorizar → comunicar → orquestrar → agir → validar.

## Públicos
NOC, Application Support N1/N2/N3, ITOps, SRE, DevOps, observabilidade, administração de infraestrutura e sustentação de sistemas.

## Valores
Vigilância, inteligência, precisão, cooperação, confiabilidade, resiliência, agilidade, segurança, autonomia supervisionada e continuidade operacional.

## Posicionamento
- **Local-first:** o uso local não exige nuvem, conta em provedor externo nem assinatura.
- **Open source:** GPL v2, com a origem no Nagstamon sempre creditada.
- **Integration-first:** complementa monitores, ITSM e ferramentas de automação. Integrações opcionais podem exigir licença ou conta de terceiros.
- **Automation-ready:** automação com limites, autorização conforme o risco e auditoria.

## Não objetivos
- Reproduzir as plataformas completas de monitoramento, ITSM ou automação.
- Exigir servidor, contêiner, broker ou banco externo para usar o desktop.
- Reescrever a interface ou migrá-la para um framework web.
- Permitir execução irrestrita por IA.
- Criar módulos, edições ou repositórios só para corresponder à nomenclatura futura.
