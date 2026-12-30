# Resumos e Airflow: etapa 3

Feito em 30/12/2026. Continua a [etapa 2](etapa-2-coletor-e-banco.md).

## Regras do cálculo

| Regra | Motivo |
|---|---|
| Parada sem informação herda o atraso da anterior | A NTA só informa as paradas onde o atraso muda (cerca de 9 de 47) |
| Só contam paradas já passadas | O resto ainda é previsão |
| Previsão que sumiu do canal não conta | `last_reported` guarda a última vez que ela apareceu |
| Viagem com zero em todas as paradas fica de fora | Indica falta de rastreamento, e não pontualidade |
| Atraso abaixo de -30 min ou acima de 2 h fica de fora | Dado absurdo; é contado em `mart.quality` |
| Só ônibus (`route_type = 3`) | O canal também traz trens e bondes |
| No horário: de 1 min adiantado a 5 min atrasado | Definição do projeto |
| Ranking: últimos 7 dias com dados, mínimo de 20 viagens | Evita linha com pouca amostra |

## Rotina `bus_daily`, todo dia às 5h de Dublin

1. `refresh_timetable`: guarda os horários das viagens de ontem e baixa o arquivo novo, se mudou.
2. `build_summaries`: refaz os números do dia. Rodar de novo dá o mesmo resultado.
3. `check_quality`: para em vermelho se o problema for crítico; os outros são avisos.

Se o computador estava desligado, os dias perdidos rodam quando ele volta.

## Prova

- 70 testes passando (`run_tests.sh`).
- Rotina real de 30/12 em 38 s, com 1.085 viagens e 19.041 paradas em 126 linhas.
- Os mesmos números refeitos por um cálculo separado em Python, a partir das respostas brutas: nenhuma diferença nas 126 linhas.
- O dia 30/12 tem só cerca de 15 minutos de coleta: serve para testar o cálculo, não para tirar conclusões.
