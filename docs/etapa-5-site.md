# Site: etapa 5

Feito em 30/12/2026, a partir do [protótipo](prototype/index.html). Código em `web/` (React, TypeScript, Vite). Abre em http://localhost:8010.

## Decisões

- **Uma porta só:** o nginx entrega o site e repassa `/api` para a API, que não fica exposta. Sem CORS, e o cookie da conta vale para o mesmo endereço.
- **Limite por IP:** o nginx escreve o endereço do visitante e ignora o que ele mandar em `X-Forwarded-For`.
- **Mapa em canvas próprio,** sem biblioteca nem mapa de fundo: são só os trajetos das linhas e os ônibus.
- **Atualização:** ônibus a cada 30 s e totais a cada minuto, só com a aba visível. Se falhar, fica o último dado bom.
- **Coletor parado:** o site mostra "Paused" com a hora da última posição, e não "Live".
- **Cada linha tem endereço próprio** (`?route=`), que dá para compartilhar.
- **Gráfico de paradas também em tabela,** para leitor de tela e celular.
- **Fontes no próprio site,** sem chamar o Google. A política de segurança (CSP) só aceita conteúdo do próprio endereço.

## Limites conhecidos

- Sem recuperação de senha; o formulário avisa.
- No celular, o mapa não pode ser arrastado, para não prender a rolagem da página. Há botões de área.
- A página `/docs` carrega o Swagger de um CDN.
- Para publicar: HTTPS, e ajustar o IP do visitante se houver outro proxy na frente.

## Prova

- 25 testes do site (`docker build --target test web`) e 108 da coleta e da API (`run_tests.sh`).
- No navegador, em 1440 e 390 px: mapa, ranking, linha, tabela, criar conta, criar chave, salvar linha, recarregar e apagar a conta.
- 65 consultas com endereço falso em cada uma: bloqueadas depois do limite.
