# Configuração do servidor

Use Python 3.10+ em Linux. O navegador acessa apenas a aplicação. Nenhuma variável abaixo precisa ser embutida em HTML ou JavaScript. Configurações inválidas interrompem a inicialização com o nome do campo, sem imprimir valores. A ausência dos conjuntos opcionais desativa o respectivo serviço.

| Campo | Onde e quando usar |
| --- | --- |
| `APP_ENV` | `development` por padrão, sempre com dados de teste. Para dados reais, definir `production` no processo. Produção ignora o arquivo local. |
| `PORT`, `BIND_HOST` | Padrões 3000 e 127.0.0.1. Porta de 1 a 65535, endereço IPv4 da interface do servidor. Use a rede privada do serviço quando o proxy estiver em outro contêiner. |
| `PUBLIC_BASE_URL` | Origem pública exata, em minúsculas, sem caminho, credencial ou consulta. HTTPS obrigatório em produção e no checkout online. No desenvolvimento local pode ficar vazio. |
| `TRUSTED_PROXY` | Obrigatório em produção. IPv4 ou rede dedicada do proxy, preferencialmente um único IP /32. Nunca inclua clientes. |
| `SUPABASE_URL` | Origem HTTPS do projeto, obrigatória. |
| `SUPABASE_PUBLISHABLE_KEY` | Chave publicável atual com prefixo `sb_publishable_`. Obrigatória. Chaves de serviço e JWT antigos são recusados. |
| `PIZZA_DB_SECRET` | Segredo privado aleatório do servidor com pelo menos 32 caracteres. Cadastrar apenas seu resumo SHA-256 no esquema privado, associado ao ambiente. |
| `RECEIPT_SIGNING_KEY` | Segundo segredo privado e independente com pelo menos 32 caracteres. Assina o acesso aos recibos e protege o resumo das tentativas. Nunca enviar ao banco. |
| `STAFF_USER`, `STAFF_TOKEN` | Usuário escolhido pela loja e senha privada aleatória com pelo menos 24 caracteres. Sem token, painel e API da equipe ficam bloqueados. Sem senha inicial. |
| `PAGBANK_ENV`, `PAGBANK_TOKEN` | Para PagBank, definir `sandbox` em desenvolvimento ou `production` em produção e o token privado correspondente. Sem token, o PagBank fica desligado. |
| `PAGBANK_DEBIT` | `false` por padrão. Só definir `true` após liberação de débito online pela operadora. |
| `MERCADO_PAGO_ENV` | Usar `sandbox` ou `production` de acordo com o ambiente do servidor quando habilitar Mercado Pago. |
| `MERCADO_PAGO_ACCESS_TOKEN`, `MERCADO_PAGO_WEBHOOK_SECRET` | Par privado da mesma aplicação e ambiente. Sem o par completo, Mercado Pago fica desligado. |

## Desenvolvimento

Use um projeto de teste separado. Crie um arquivo novo com `umask 077` e `cp -n .env.example .env`. Confira a permissão 600. O arquivo aceita uma atribuição simples por linha, sem aspas, expansão ou comandos. O ambiente do processo tem prioridade. Guarde senhas com caracteres ASCII imprimíveis, sem espaços, aleatórias e diferentes. Use um gerador de senhas ou um gerenciador de segredos.

Para testar o cardápio com caixa presencial, deixe os tokens das operadoras vazios. O PagBank tem prioridade para novos pedidos online quando ambos estão habilitados. Uma credencial malformada ou ambiente conflitante impede iniciar com uma configuração ambígua. Em todos os casos a simulação usa dados separados, inclusive nas vendas presenciais.

## Produção

Configure as variáveis no cofre do serviço e limite leitura à identidade do servidor. Nunca use prefixos que as ferramentas de build publiquem no navegador. Não compartilhe credenciais entre teste e produção. Confira o endereço do projeto no painel do Supabase. A aplicação verifica formato e consistência local, a titularidade de uma chave depende da emissão correta pelo fornecedor. Veja o [roteiro de implantação](DEPLOYMENT_SECURITY.md).
