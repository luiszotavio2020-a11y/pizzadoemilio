# Revisão de segurança

## Em cada alteração

- [ ] Mantenha dados pessoais, credenciais e backups fora da pasta pública, do Git e dos relatos públicos.
- [ ] Para um recurso público novo, confira o arquivo e inclua o nome exato em `public_files.py`.
- [ ] Ative o gancho local com `git config --local core.hooksPath .githooks` se o clone não tiver outro gerenciador de ganchos. Em caso de conflito, integre `python3 scripts/check_secrets.py --staged` ao fluxo existente.
- [ ] Confira o índice, o histórico disponível e as suítes locais com Python 3.10+ e Node 22.7+.

```sh
python3 scripts/check_secrets.py --history
python3 -m unittest discover -s tests
for file in public/*.js; do node --input-type=module --check < "$file" || exit 1; done
node --test tests/bag.test.mjs
git diff --check
```

O detector procura nomes de arquivos, padrões de chave, senhas literais e URLs com credenciais no índice e nos commits alcançáveis. Ele não mostra os valores. Faça também revisão humana. Pode haver falsos positivos e formatos desconhecidos. O conteúdo de submódulos, arquivos ignorados e objetos fora do histórico alcançável não entra na inspeção.

## Banco local opcional

O teste SQL constrói um PostgreSQL em memória com papéis simulados. Ele não recebe uma URL de banco. Caso o download seja autorizado, use uma pasta temporária nova e o pacote isolado do projeto. Execute a partir da raiz do repositório.

```sh
raiz="$PWD"
temporario="$(mktemp -d)"
(
  cd "$temporario" &&
  npm install --ignore-scripts --no-save --no-audit --no-fund @electric-sql/pglite@0.6.3 &&
  node --input-type=module - "$raiz" < "$raiz/tests/check_database.mjs"
)
```

As verificações cobrem tabelas, chaves por ambiente, permissões, atualizações de valores e transições de pagamento. A Data API, configurações da conta, extensões e infraestrutura do Supabase exigem verificação separada.

## GitHub pelo proprietário

- [ ] Em **Settings → Code security**, conferir Secret Scanning, Push Protection, alertas e atualizações de segurança do Dependabot. Revisar os alertas privadamente. A configuração de atualização mensal só cobre GitHub Actions e o submódulo de documentação.
- [ ] Em **Actions**, limitar permissões a leitura, restringir ações aceitas, aprovar execuções de colaboradores externos e impedir acesso a segredos em contribuições externas. Verificar o fluxo de segurança em uma solicitação de alteração. O fluxo não publica o aplicativo.
- [ ] Proteger a branch principal com revisão, verificações obrigatórias e bloqueio de envio forçado. Revisar permissões dos colaboradores, aplicativos instalados, autenticação de dois fatores e proteção do ambiente de produção.
- [ ] Não alterar a visibilidade do projeto ou o histórico para responder a um vazamento sem autorização. Revogar a credencial na origem primeiro.

## Antes de abrir a loja

- [ ] Seguir a [implantação coordenada](DEPLOYMENT_SECURITY.md), revisar backups, proxy, RLS e as [variáveis](ENVIRONMENT_VARIABLES.md).
- [ ] Conferir consentimentos, retirada e entrega, prazo de retenção e exclusão de dados. Testar login, saída e expiração das sessões.
- [ ] Homologar os meios de pagamento habilitados e conferir que a cozinha recebe uma única liberação por venda paga. Conferir os pedidos em andamento antes da troca.
