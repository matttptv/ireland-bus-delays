# Ireland Bus Delays: desenho do projeto

Data: 2026-12-29.

## Para que serve

Projeto de portfólio para vagas júnior na Irlanda, de **engenheiro de dados** e de **desenvolvedor Python**.
Ele responde: *quais linhas de ônibus mais atrasam, em que horário e em que parada?*

## Objetivos

- Coletar os dados sozinho, o dia todo, e se recuperar de falhas.
- Guardar um histórico próprio de atrasos.
- Oferecer uma API completa e um site em inglês.

## Fora da primeira versão

- Machine learning, Kafka, Spark e Databricks.
- Trens e bondes.
- Aplicativo de celular.
- Nuvem paga: fica para depois.

## O que faria o projeto falhar

- Repetir o `ireland-energy-forecast`.
- Mostrar número de atraso sem dizer como foi medido.
- Esconder os períodos em que o coletor ficou parado.

## Regras dos dados

- **Fonte:** API GTFS-Realtime da NTA, com licença CC BY 4.0 e crédito obrigatório à NTA.
- **Limite:** cada chave pode chamar a API uma vez a cada 60 segundos. A NTA entrega duas chaves por usuário; usamos uma só, sem alternar para fugir do limite.
- **Horários previstos:** arquivo GTFS estático, publicado à parte. O download automático respondeu 403 em 2026-12-29. Enquanto isso não for resolvido, o arquivo é baixado manualmente pelo navegador.
- **O atraso é uma estimativa da NTA**, e não uma medição nossa. O site diz isso.

## Caminhos considerados

| Caminho | Vantagem | Desvantagem |
|---|---|---|
| **A. Coletor próprio + PostgreSQL + Airflow** (escolhido) | Simples de explicar e roda num PC; Airflow aparece nas vagas | Não mostra streaming com Kafka |
| B. Kafka + Spark | Tecnologias de volume alto | Exagero para uma consulta por minuto; pesado no PC |
| C. Só GitHub Actions, como no de energia | Grátis e sem servidor | Não coleta de minuto em minuto; repete o projeto anterior |

## Como funciona

```
NTA (tempo real) → coletor (1x por minuto) → PostgreSQL → FastAPI → site React
Horários (GTFS)  → carga pelo Airflow ─────────┘   ↑
                   Airflow: resumo e verificação diária
```

1. **Coletor (Python).** Processo que fica ligado. Chama a API uma vez por minuto, alternando atrasos e posições, e, em erro, espera cada vez mais antes de tentar de novo, sem passar do limite. Registra cada tentativa, com sucesso ou não.
2. **Banco (PostgreSQL).** Três camadas:
   - `raw`: respostas recentes, guardadas por poucos dias para reprocessar.
   - `core`: uma linha por viagem, parada e dia, com o **último** atraso informado. Atualiza a linha em vez de criar outra a cada minuto. Tabela dividida por dia.
   - `mart`: resumos por linha, hora e parada.
3. **Airflow.** Três tarefas: carregar os horários, montar o resumo do dia anterior e verificar a qualidade. Rodar o mesmo dia duas vezes dá o mesmo resultado.
4. **Qualidade.** Verifica minutos sem coleta, atrasos absurdos, viagens sem horário correspondente e duplicatas. Dado que falta é mostrado, nunca inventado.
5. **API (FastAPI).** Consultas públicas de linhas, paradas e ranking. Com conta, a pessoa salva linhas favoritas e gera uma chave da API. O Redis faz o cache e o limite de uso.
6. **Site (React + TypeScript).** Ranking das linhas, página da linha com atraso por hora e mapa ao vivo..

## Definições

- **No horário:** entre 1 minuto adiantado e 5 minutos atrasado. O valor fica em configuração.
- **Ranking:** só entram linhas com um mínimo de viagens observadas, e esse número aparece na tela.
- **Dia:** o dia de serviço do GTFS, que pode passar da meia-noite, no fuso de Dublin.

## Testes

- Unitários: leitura da resposta, cálculo do atraso, viagem após a meia-noite e mudança de horário de verão.
- Integração: PostgreSQL real no Docker, com respostas gravadas. Os testes nunca chamam a NTA.
- API: login, limite de uso e erros.
- GitHub Actions roda tudo a cada envio.

## Segurança

- Chave da NTA só no `.env`, fora do Git e dos logs.
- Senhas com hash forte; chaves da API guardadas só como hash.
- Banco e Redis acessíveis só no próprio computador.

## Etapas

Cada etapa termina com algo funcionando.

1. **Teste dos dados** (descartável): feito em 2026-12-30.
2. Coletor e banco. Deixar ligado para juntar histórico.
3. Airflow, resumos e qualidade.
4. API com testes.
5. Protótipo visual e site.
6. GitHub Actions, README em inglês e decisão sobre a nuvem.

## Resultado do teste dos dados (2026-12-30)

Uma consulta a cada canal, com 61 segundos entre elas:

| Canal | Resultado |
|---|---|
| `TripUpdates` | 2.057 viagens, 19.301 paradas, 18.136 com atraso (94%), 4,6 MB em JSON |
| `Vehicles` | 1.272 ônibus, todos com posição, 0,4 MB em JSON |

Decisões a partir disso:

- **O mapa ao vivo entra** na primeira versão.
- **O coletor alterna os canais:** atrasos num minuto, posições no seguinte. Cada um é atualizado a cada 2 minutos, sem depender de o limite ser separado por canal, o que não foi testado.
- **A resposta bruta é guardada comprimida e por poucos dias.** Sem compressão, atrasos a cada 2 minutos dariam cerca de 3 GB por dia, se o volume fosse sempre o do teste.
- **Parada sem atraso informado** fica marcada como "sem dado", e não como pontual.

Ainda em aberto: o tamanho real do histórico por dia, medido na etapa 2.
