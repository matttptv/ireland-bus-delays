# API: etapa 4

Feito em 30/12/2026. Guia: o [protótipo](prototype/index.html).

| Endereço (`/api/v1`) | Entrega | Cache |
|---|---|---|
| `GET /summary` | Totais dos últimos 7 dias e quanto do dia foi gravado | 1 min |
| `GET /routes?sort=` | Ranking, mínimo de 20 viagens | 5 min |
| `GET /routes/{id}` | Atraso por parada, sentido e hora | 5 min |
| `GET /vehicles` | Ônibus dos últimos 10 minutos, com atraso | 30 s |
| `GET /lines` | Trajetos para o mapa | 1 h |
| `GET /search?q=`, `GET /quality` | Busca de linhas; verificações | não; 5 min |
| `/account`, `/session` | Criar, entrar, sair e apagar a conta | não |
| `/favourites`, `/keys` | Linhas favoritas; até 5 chaves da API | não |

## Decisões

- **Sessão no banco, em cookie `HttpOnly`, e não JWT:** sair da conta vale na hora, e o JavaScript da página não lê o cookie.
- **Senhas com Argon2.** Sessões e chaves guardadas só como hash.
- **Limites:** 60 consultas por minuto sem chave e 300 com chave; 10 tentativas de senha a cada 15 minutos.
- **Se o Redis cair,** as consultas continuam, mais lentas; entrar na conta espera, para não liberar tentativas de senha.
- **O usuário da API no banco** só lê os dados dos ônibus e não vê `raw`.
- **Horários de hoje e amanhã** passam a ser guardados todo dia, porque o atraso ao vivo depende deles.

## Limites conhecidos

- O e-mail da conta não é confirmado, e não há recuperação de senha.
- Atrás de um proxy, o limite por IP precisa ser configurado antes de publicar na internet.
- O ranking muda uma vez por dia, às 5h; só o mapa é ao vivo.

## Prova

- 108 testes passando.
- Com dados reais: 1.191 ônibus, 674 com atraso, 14 linhas no ranking, 738 trajetos. `/vehicles` leva 0,56 s sem cache e 0,02 s com cache.
