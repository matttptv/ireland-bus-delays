# Coletor e banco: plano da etapa 2

**Objetivo:** um coletor que roda o dia todo e guarda atrasos e posições dos ônibus no PostgreSQL.

**Desenho:** [desenho.md](desenho.md)

## Regras gerais

- No máximo uma consulta à NTA a cada 61 segundos, somando os dois canais, mesmo depois de reiniciar.
- A chave da NTA nunca aparece em log, erro ou banco.
- Os testes não chamam a NTA.
- PostgreSQL só em `127.0.0.1`, porta 5441.

## O que os dados reais mostraram

| Achado (30/12/2026) | Decisão |
|---|---|
| 85 viagens `ADDED` sem `trip_id` | Contar em `raw.poll.skipped`, não guardar |
| Atrasos de -8.636 s | Guardar como veio; marcar como suspeito nos resumos (etapa 3) |
| Latitude perto de 0 | Fora do mapa: só aceitar a área da Irlanda |
| Parada só com `time`, sem `delay` | Guardar os dois campos |
| Parada repetida na mesma viagem | Vale a última |
| Canal traz previsões futuras | Guardar `core.trip.last_seen`, para a etapa 3 usar só paradas já passadas |

## Arquivos

| Arquivo | Responsabilidade |
|---|---|
| `sql/001_schema.sql` | Tabelas |
| `src/busdelays/config.py` | Ler as configurações |
| `src/busdelays/parse.py` | Transformar a resposta em linhas, sem rede nem banco |
| `src/busdelays/client.py` | Chamar a NTA |
| `src/busdelays/store.py` | Gravar no banco |
| `src/busdelays/collector.py` | Ritmo, alternância e novas tentativas |
| `src/busdelays/schedule.py` | Carregar linhas, paradas e viagens do GTFS |

## Tarefas

- [x] **1. Leitura dos dados.** `parse_trip_updates(body) -> TripUpdates` e `parse_vehicles(body) -> Vehicles`. Testes: cada achado da tabela acima.
- [x] **2. Banco.** `save_trip_updates`, `save_vehicles`, `save_failure`, `purge_raw`. Testes em PostgreSQL real: gravar duas vezes não duplica; valor novo substitui o antigo; resposta mais velha não apaga a mais nova; `null` não apaga atraso conhecido; dia novo cria a partição.
- [x] **3. Coletor.** `next_wait(failures, retry_after) -> float`: 61, 122, 244 s, até 600 s. Testes: alternância dos canais; espera após reiniciar; erro não derruba o processo; chave fora da mensagem de erro.
- [x] **4. Horários.** `load_schedule(conn, zip_path) -> dict`. Testes: carregar duas vezes não duplica; arquivo vazio não apaga o que existe.
- [x] **5. Prova real.** Subir no Docker, coletar alguns minutos e conferir as contagens e o intervalo entre consultas.

## Resultado (30/12/2026)

- 42 testes passando.
- Três consultas reais com 61,0 s de intervalo, com um reinício no meio.
- 1.830 viagens, 17.205 paradas e 1.258 ônibus; todas as viagens e paradas têm nome no GTFS.
- Resposta bruta comprimida: cerca de 200 kB por consulta de atrasos, no máximo uns 170 MB por dia somando os dois canais.
