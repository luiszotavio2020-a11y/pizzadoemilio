# Segurança da Pizza do Emílio

O projeto segue recomendações selecionadas da [OWASP Cheat Sheet Series](https://cheatsheetseries.owasp.org/). A coleção é documentação para revisão. A aplicação funciona sem baixar ou executar código da OWASP.

O [submódulo oficial](https://github.com/OWASP/CheatSheetSeries/tree/b21ad045cb12db58263b577b65c0ea9beb7d6527) preserva a versão consultada, sob [licença CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Para consultá-lo em uma cópia Git, rode `git submodule update --init --depth 1 docs/OWASP-CheatSheetSeries`.

## Controles aplicados

| Área e referência | Comportamento |
| --- | --- |
| [Autenticação](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) | O gesto de seis segundos abre a página de login. O servidor valida as credenciais e limita a cinco falhas por minuto por IP. Uma resposta 429 indica quanto aguardar em `Retry-After`. |
| [Sessões](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) | O painel envia a senha ao entrar. O servidor emite uma sessão aleatória em cookie HttpOnly e SameSite Strict. Sair invalida a sessão. As atualizações automáticas da fila não renovam os 15 minutos de inatividade. O limite total é de 8 horas. |
| [Requisições entre sites](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) | A API confere a origem e os metadados do navegador. O painel exige também um token CSRF ligado à sessão. Os webhooks usam as assinaturas das operadoras. |
| [Cabeçalhos HTTP](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html) e [CSP](https://cheatsheetseries.owasp.org/cheatsheets/Content_Security_Policy_Cheat_Sheet.html) | O site restringe scripts e recursos à própria origem, bloqueia a incorporação em frames e desativa o envio de referências. As respostas da API e o painel usam `no-store`. |
| [Dados do navegador](https://cheatsheetseries.owasp.org/cheatsheets/HTML5_Security_Cheat_Sheet.html) | Cadastro e histórico usam cookies HttpOnly separados. A migração retira recibos completos do armazenamento local. A sacola aberta conserva produtos e observações. Uma tentativa de compra guarda um identificador e um resumo criptográfico para evitar duplicidade. |
| [Validação](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html) | O servidor confere o tipo e o tamanho dos dados, recusa campos JSON duplicados e calcula o preço pelo catálogo. Há limites independentes de 30 pedidos e 30 alterações de cadastro por minuto por IP. |
| [Pagamentos](https://cheatsheetseries.owasp.org/cheatsheets/Third_Party_Payment_Gateway_Integration_Cheat_Sheet.html) | A operadora recebe os dados de cartão. Para liberar uma compra online, o servidor consulta a operadora e confere o pedido, a aprovação, o valor, a moeda e o meio de pagamento. Atualizações condicionais evitam uma segunda liberação. O caixa só pode confirmar pagamentos presenciais. |

## Antes de atender clientes

1. Use um proxy HTTPS, restrinja o acesso direto à porta do Python e defina `PUBLIC_BASE_URL` com a origem pública exata, como `https://pedidos.exemplo.com.br`. Configure o proxy para sobrescrever `X-Forwarded-Proto`. Em HTTPS o servidor ativa HSTS e cookies Secure.
2. Mantenha o arquivo `.env` e as chaves fora do Git. Gere um segredo aleatório longo para `STAFF_TOKEN` e use o cabeçalho Bearer somente em integrações de servidor. Troque o segredo e reinicie o serviço ao revogar o acesso da equipe. Hoje a equipe usa uma credencial compartilhada.
3. Restrinja os logs do proxy. O identificador aleatório de acompanhamento dá acesso ao recibo. Oculte identificadores de pedidos, parâmetros das URLs, cookies, cabeçalhos de autenticação e corpos das requisições.
4. Configure limites por cliente no proxy. A aplicação usa o IP da conexão direta, que pode ser o mesmo para vários clientes. Sessões e limites ficam na memória de um processo e são apagados no reinício. Use armazenamento compartilhado antes de operar com várias instâncias.
5. Siga as [instruções de homologação](README.md#receber-online-pelo-checkout-pagbank) para testar o recebimento de notificações no ambiente da operadora. A integração exige credenciais e HTTPS público.

## Como verificar

Execute `python3 -m unittest discover -s tests -v` com Python 3.10 ou superior. Os testes usam apenas um servidor local, dados fictícios e respostas simuladas. O conjunto cobre controles específicos e não equivale a uma auditoria independente.

Ao relatar um problema ao responsável pela loja, use um canal privado. Remova dados de clientes, links de acompanhamento, comprovantes, chaves e cookies.
