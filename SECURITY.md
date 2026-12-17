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
| [Dados do navegador](https://cheatsheetseries.owasp.org/cheatsheets/HTML5_Security_Cheat_Sheet.html) | Cadastro e histórico usam cookies HttpOnly separados. Recibos são liberados por autorizações assinadas com validade limitada. A sacola usa AES-GCM para observações na aba quando há Web Crypto e armazenamento de chave não exportável. O código da mesma origem ainda pode acessar os dados em uso. Uma tentativa de compra guarda um identificador e um resumo criptográfico para evitar duplicidade. |
| [Validação](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html) | O servidor confere o tipo e o tamanho dos dados, recusa campos JSON duplicados e calcula o preço pelo catálogo. Há limites independentes de 30 pedidos e 30 alterações de cadastro por minuto por IP. |
| [Pagamentos](https://cheatsheetseries.owasp.org/cheatsheets/Third_Party_Payment_Gateway_Integration_Cheat_Sheet.html) | A operadora recebe os dados de cartão. Para liberar uma compra online, o servidor consulta a operadora e confere o pedido, a aprovação, o valor, a moeda e o meio de pagamento. Atualizações condicionais evitam uma segunda liberação. O caixa só pode confirmar pagamentos presenciais. |
| Arquivos | O servidor lê apenas os nomes permitidos em `public_files.py`. Não lista diretórios nem segue links simbólicos. A página pública de entrada da equipe não contém dados internos. |
| Configuração e falhas | Produção exige cofre ou ambiente do processo, segredos independentes e proxy HTTPS verificado. A API usa mensagens controladas e registros técnicos sem requisições completas. |
| Supabase | A migração de restrições associa o resumo de cada chave a um ambiente, mantém RLS e limita colunas de criação e mudanças em valores, pagamento e entrega. Sua eficácia depende da aplicação e das permissões reais no projeto. |

## Verificação e operação

- Consulte a [lista de verificação](docs/SECURITY_CHECKLIST.md), o [guia de configuração](docs/ENVIRONMENT_VARIABLES.md) e as [etapas de implantação e recuperação](docs/DEPLOYMENT_SECURITY.md).
- O painel usa uma credencial compartilhada e sessões em memória por processo. O gesto de entrada não concede permissões. Em produção o terminal exige a senha da equipe e um terminal interativo.
- A política de mesma origem dispensa CORS externo. O proxy precisa preservar o corpo das notificações. Referências oficiais do [PagBank](https://developer.pagbank.com.br/reference/webhooks-checkout) e do [SDK Mercado Pago](https://github.com/mercadopago/sdk-python/blob/master/docs/webhooks.md).
- Execute `python3 -m unittest discover -s tests` em Linux. Os testes de aplicação são locais com dados fictícios e operadoras simuladas. Os controles em código não comprovam a configuração da hospedagem, do GitHub ou do banco remoto.

Ao relatar uma falha, use um canal privado com o responsável pela loja. Remova dados de clientes, links de acompanhamento, comprovantes, chaves e cookies.
