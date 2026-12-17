# Pizza do Emílio

Cardápio com entrega ou retirada no balcão, sacola e acompanhamento do pagamento. O pedido mínimo de R$ 20,00 considera só os produtos, antes da entrega.

Os produtos ficam em [public/menu.json](public/menu.json). Cada opção tem um `id` próprio e o preço em centavos em `price`. O valor riscado em `previousPrice` é opcional. A sacola, a cozinha e o recibo mostram o nome com a opção de tamanho, combo ou volume definida em `variant`. Para oferecer um sabor em dois tamanhos, mantenha o mesmo nome e a mesma indicação de meio a meio (`half`). Para incluir uma foto, salve o arquivo em `public/img` e informe o caminho em `image`, por exemplo `"/img/calabresa.webp"`. Sem esse campo, o produto aparece apenas com texto.

Veja as [proteções baseadas nos guias da OWASP](SECURITY.md), os testes de segurança e os cuidados para publicação.

## Tarefas

[Nova tarefa](https://github.com/luiszotavio2020-a11y/pizzadoemilio/issues/new?template=tarefa.md) · [Abertas](https://github.com/luiszotavio2020-a11y/pizzadoemilio/issues) · [Prioridade alta](https://github.com/luiszotavio2020-a11y/pizzadoemilio/issues?q=is%3Aissue+is%3Aopen+label%3A%22prioridade+alta%22) · [Em andamento](https://github.com/luiszotavio2020-a11y/pizzadoemilio/issues?q=is%3Aissue+is%3Aopen+label%3A%22em+andamento%22) · [Aguardando](https://github.com/luiszotavio2020-a11y/pizzadoemilio/issues?q=is%3Aissue+is%3Aopen+label%3Aaguardando)

Para retomar uma tarefa no Codex, informe o número da issue e a ação desejada, como `Continue a #3`.

## Executar

O servidor usa Python 3.10 ou superior e a Data API do Supabase. Configure o banco antes de executar `python3 server.py`. Abra [o cardápio local](http://localhost:3000). Use `--port` para escolher outra porta. Em produção, publique o servidor atrás de um proxy HTTPS.

## Banco de dados no Supabase

Os pedidos ficam em `public.orders` e os cadastros em `public.customers`. As regras de segurança por linha (RLS) exigem uma credencial exclusiva do servidor, além da chave publicável do projeto. O navegador se comunica com o servidor Python.

Para executar uma cópia do projeto com um banco já configurado, defina `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` e `PIZZA_DB_SECRET` nas variáveis de ambiente do serviço. Também é possível usar um arquivo `.env` ao lado de `server.py`, com um par `NOME=valor` por linha. O arquivo [de exemplo](.env.example) lista as opções. As variáveis do processo têm prioridade.

Para configurar um banco novo:

1. Execute os arquivos de [migração](supabase/migrations) no editor SQL do Supabase, na ordem dos nomes.
2. Copie `.env.example` para `.env`. Preencha a URL e a chave publicável do projeto. Defina uma senha própria para o gestor em `STAFF_TOKEN`.
3. Para gerar a credencial do servidor na cópia recém-criada, execute o comando abaixo na pasta do projeto. Ele grava o segredo no arquivo local e imprime o SQL com o hash.

```sh
python3 - <<'PY'
import hashlib
import secrets
from pathlib import Path

path = Path(".env")
config = path.read_text()
if "PIZZA_DB_SECRET=" not in config.splitlines():
    raise SystemExit("Confira o campo PIZZA_DB_SECRET antes de prosseguir.")
secret = secrets.token_hex(32)
path.chmod(0o600)
path.write_text(config.replace("PIZZA_DB_SECRET=", "PIZZA_DB_SECRET=" + secret))
digest = hashlib.sha256(secret.encode()).hexdigest()
print(f"insert into emilio_private.server_keys (digest) values (decode('{digest}', 'hex'));")
PY
```

4. Execute o SQL impresso no editor do projeto Supabase e inicie o servidor. Salve um cadastro em **Meus dados** e recarregue a página para conferir o preenchimento.

## Clientes que voltam

O cliente pode salvar nome, telefone e endereço em **Meus dados** ou marcar **Lembrar meus dados neste navegador** ao finalizar o pedido. A opção **Excluir dados salvos** apaga o cadastro de preenchimento automático. O histórico de pedidos tem autorização própria. A localização nunca entra no cadastro.

O Supabase guarda o cadastro e o resumo criptográfico de uma chave aleatória. Os cookies opcionais só funcionam com permissão. Outro navegador começa com o formulário vazio. Mesmo sem os opcionais, o cliente pode fazer um pedido e consultar o último recibo durante a sessão.

## Privacidade e cookies

O rodapé dá acesso à [política de privacidade](public/privacidade.html), aos [termos de cookies](public/cookies.html) e às preferências. A sacola e a tentativa de compra usam o armazenamento de sessão da aba. O cliente pode autorizar separadamente o preenchimento automático e o histórico de até 50 pedidos. Revogar o preenchimento exclui o cadastro opcional. Revogar o histórico remove a referência persistente aos recibos no navegador.

Em uma instalação existente, aplique a [migração de preferências](supabase/migrations/20261216133830_preferencias_de_privacidade.sql) antes de atualizar o servidor. A tabela `public.privacy_choices` registra cada decisão com data, versão, meio da escolha, permissões e um resumo criptográfico da chave do navegador. O servidor confere a última decisão válida por até 180 dias e limpa registros expirados a cada hora enquanto estiver ativo. Os pedidos seguem uma política de retenção separada.

Ao mudar as finalidades ou introduzir outras tecnologias opcionais, revise os dois textos e o aviso. Atualize em conjunto a versão nas páginas, em `public/privacy.js` e em `server.py`. Uma versão desconhecida mantém os opcionais desativados. Antes de publicar, valide com o responsável pela loja os prazos de guarda dos registros de venda, os fornecedores e o canal de atendimento.

## Entrega e retirada

Em bancos existentes, aplique a [migração de entrega](supabase/migrations/20261216135848_entrega_telefone_localizacao.sql) antes de atualizar o servidor. A opção **Entrega** vem selecionada e exige nome, telefone com DDD e endereço ou localização. Em **Balcão** basta o nome.

**Usar minha localização atual** pede autorização em cada compra e funciona em HTTPS ou localhost. A equipe só recebe as coordenadas após o pagamento. O cliente pode removê-las pelo recibo. A conclusão do atendimento apaga os dados de contato e destino do pedido. O servidor também limpa coordenadas com mais de 24 horas a cada hora.

Em **Painel da equipe → Taxa de entrega**, salve um valor em reais para os próximos pedidos. Zero indica entrega grátis. Em branco, o cliente vê **A confirmar** e envia uma solicitação com sua preferência de pagamento. Nesse caso, combine a taxa e o pagamento com o cliente por telefone e registre a taxa em **Pagamentos pendentes**. O total é atualizado no recibo. Essas solicitações precisam de confirmação manual e não geram cobrança online.

### Receber no balcão

Sem uma conta de pagamento conectada, o cliente escolhe Pix, crédito, débito ou dinheiro e paga presencialmente. O caixa confere o crédito recebido, a aprovação na maquininha ou o dinheiro entregue. A confirmação do caixa libera o pedido para a cozinha.

### Painel da equipe

Configure uma chave privada de acesso em `STAFF_TOKEN`. Em uma sessão Bash, estes comandos pedem a chave sem exibi-la e iniciam o servidor com o painel habilitado.

```sh
read -rs -p 'Chave de acesso da equipe: ' STAFF_TOKEN
export STAFF_TOKEN
python3 server.py
```

Mantenha **Pizza do Emílio** pressionado no rodapé por **6 segundos**. O usuário inicial é `admin`, configurável por `STAFF_USER`. Use como senha a chave definida em `STAFF_TOKEN`. O painel pede um novo login ao sair, recarregar, passar 15 minutos sem interação com a fila ou completar 8 horas de sessão. [Abrir o painel local](http://localhost:3000/equipe.html)

1. Em **Pagamentos pendentes**, confira o número do pedido, o nome, o valor e a forma de pagamento.
2. Para vendas no balcão, confirme o recebimento após conferir o dinheiro, o Pix ou a aprovação na Moderninha. Para pagamentos online, a operadora confirma o recebimento. Só então o pedido entra na **Fila da cozinha**.
3. Para entrega, use **Compartilhar com entregador** ou **Copiar dados da entrega** na fila da cozinha e envie somente ao entregador responsável. Se faltar o destino, confirme o endereço pelo telefone.
4. Após concluir o atendimento, registre a entrega ou a retirada. O pedido sai da fila e o histórico mantém o pagamento confirmado.

### Operação pelo terminal

Use um terminal autorizado com as mesmas variáveis de banco e pagamento do cardápio.

```sh
python3 server.py pendentes
python3 server.py confirmar 42
python3 server.py cozinha
```

Substitua `42` pelo número do pedido que recebeu o pagamento. O primeiro comando lista os pedidos que aguardam o caixa, com nome, forma e valor. O último mostra os pedidos liberados e as observações de preparo.

## Receber online pelo Checkout PagBank

O cliente escolhe Pix ou crédito no cardápio. O servidor calcula o valor com os preços do catálogo e cria um checkout por pedido. O cliente paga pelo QR Code Pix ou informa o cartão na página segura do PagBank. O cartão de crédito é cobrado à vista.

1. Publique o servidor em um endereço HTTPS acessível ao PagBank. Defina `PUBLIC_BASE_URL` com esse endereço, sem a barra final. O endereço completo de notificação, incluindo `/api/pagbank`, pode ter até 100 caracteres.
2. Nas variáveis privadas do servidor, defina `PAGBANK_ENV=sandbox` e `PAGBANK_TOKEN` com o token de testes. Reinicie o servidor. As políticas do Supabase isolam os dados de teste dos pedidos reais pelo campo `sandbox`. [Como obter o token](https://developer.pagbank.com.br/docs/token-de-autenticacao)
3. Teste Pix e crédito, confirme a chegada das notificações e a entrada de cada pedido aprovado na fila. Solicite a homologação da integração direta ao PagBank. [Homologação](https://developer.pagbank.com.br/docs/solicitar-homologacao)
4. Depois da aprovação, configure o token de produção e `PAGBANK_ENV=production` e reinicie o servidor. O débito funciona no balcão. Ative `PAGBANK_DEBIT=true` somente com a aprovação do PagBank para débito online. [Checkout PagBank](https://developer.pagbank.com.br/reference/criar-checkout)

O servidor envia a URL de notificação ao PagBank ao criar cada checkout. Valida a assinatura do corpo recebido e consulta o pedido diretamente na API da conta. Para liberar o preparo, a cobrança precisa ter status `PAID`, referência correta, valor integral, moeda BRL e o meio de pagamento escolhido. O retorno do navegador serve para exibir o status. [Notificações do PagBank](https://developer.pagbank.com.br/reference/webhooks-checkout)

## Alternativa com Mercado Pago

O servidor usa o PagBank para novos pedidos quando `PAGBANK_TOKEN` está definido. Para usar Mercado Pago, deixe essa variável vazia.

Conecte uma conta brasileira habilitada para as formas desejadas. Configure estas variáveis no ambiente do servidor e reinicie o processo.

| Variável | Valor |
| --- | --- |
| `MERCADO_PAGO_ACCESS_TOKEN` | Access Token privado da aplicação Mercado Pago |
| `MERCADO_PAGO_WEBHOOK_SECRET` | Chave secreta das notificações dessa aplicação |
| `PUBLIC_BASE_URL` | Endereço HTTPS público do cardápio, sem barra final |

No painel da aplicação, habilite as notificações de **Pagamentos** para `https://seu-dominio/api/payments/webhook`. Teste com usuários e credenciais de teste da mesma aplicação antes de ativar as credenciais de produção. [Documentação do Checkout Pro](https://www.mercadopago.com.br/developers/pt/docs/checkout-pro/overview)

O checkout abre a página da operadora para Pix e cartões. Pedidos online aparecem na cozinha após a consulta autenticada do pagamento aprovado, conferindo recebedor, pedido, valor, moeda e meio de pagamento. Dinheiro continua sob confirmação do caixa. O cliente pode voltar ao cardápio para acompanhar o pedido.

## Integrar o caixa e a cozinha

A API interna exige `STAFF_TOKEN` definido no servidor. Gere um segredo próprio e envie-o no cabeçalho `Authorization: Bearer SEU_SEGREDO` somente pelo sistema autorizado da equipe.

| Operação | Rota |
| --- | --- |
| Listar pagamentos pendentes, presenciais e online | `GET /api/staff/pending` |
| Definir taxa para novos pedidos, em centavos ou `null` | `POST /api/staff/delivery-fee` |
| Registrar taxa combinada em centavos, por exemplo `{"fee":500}` | `POST /api/staff/orders/{orderId}/fee` |
| Confirmar recebimento presencial | `POST /api/staff/orders/{orderId}/confirm` |
| Consultar pedidos pagos para preparo | `GET /api/staff/kitchen` |
| Registrar a entrega ou retirada de um pedido pago | `POST /api/staff/orders/{orderId}/collect` |

A operação pelo terminal funciona com a permissão local de acesso ao banco. As rotas internas ficam bloqueadas enquanto o token da equipe estiver ausente.
