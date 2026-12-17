# Publicação e recuperação

A branch prepara uma mudança coordenada entre servidor, banco e proxy. Não há implantação automática neste repositório.

## Preparar e testar

1. Confira as [variáveis](ENVIRONMENT_VARIABLES.md) e separe os ambientes. Crie segredos novos para banco e recibos. Use um projeto isolado de homologação. Valide a restauração de um backup antes de agendar a janela.
2. Revise o histórico de migrações. Aplique somente as pendentes em ordem. A [migração de restrições](../supabase/migrations/20261217205502_restringir_credenciais_e_pedidos.sql) mantém pedidos, cadastros e chaves anteriores. **Chaves sem ambiente perdem acesso.** Prepare o cadastro dos novos resumos para a mesma janela, antes de reabrir a loja.
3. Cadastre o resumo SHA-256 dos bytes UTF-8 de cada `PIZZA_DB_SECRET` em `emilio_private.server_keys`. Use a conexão administrativa privada e parâmetros vinculados. O exemplo abaixo é um comando parametrizado. O primeiro parâmetro contém apenas o resumo hexadecimal de 64 caracteres. O segundo é um booleano, verdadeiro para teste e falso para operação real.

```sql
insert into emilio_private.server_keys (digest, sandbox)
values (decode($1, 'hex'), $2);
```

O resumo pode ser calculado localmente em terminal privado com `python3 -c 'import getpass,hashlib; print(hashlib.sha256(getpass.getpass().encode()).hexdigest())'`. Não coloque a senha na linha de comando, em SQL, em uma issue ou em capturas de tela. Faça a migração e o cadastro de forma coordenada com a troca das variáveis. Não marque automaticamente chaves antigas como reais.

4. Na Data API, mantenha `emilio_private` fora dos esquemas expostos e restrinja as tabelas públicas com RLS. Confira as concessões de coluna, o proprietário da função `api_mode`, seu caminho de busca vazio e o acesso indireto à tabela de resumos. O backend usa o papel `anon` com cabeçalho privado, jamais uma chave que ignore RLS. A chave publicável isolada não dá acesso aos pedidos. O segredo do servidor continua sendo uma credencial privilegiada. O gatilho de pedidos valida as transições, e a validação financeira permanece no Python.
5. Verifique no ambiente isolado as rotas da Data API, a fila, o checkout e a limpeza horária. Confirme os resultados em cada ambiente com o responsável antes de liberar o tráfego. Preserve os registros, inclusive os de pedidos pendentes. Oriente a equipe a atender consultas de recibos antigos em canal privado, após verificar o cliente. Autorizações antigas sem assinatura não serão aceitas.

## Rede, logs e pagamentos

- Publique somente o serviço Python atrás de proxy HTTPS. Bloqueie acesso direto à porta interna. Redirecione HTTP na borda antes de receber dados. Mantenha certificado e relógio válidos. Sobrescreva `Host` com a autoridade pública exata, `X-Forwarded-Proto` com o protocolo verificado e `X-Real-IP` com o IP efetivo do cliente. Remova valores dessas chaves fornecidos pelo visitante. Preserve `Origin` e o corpo original dos webhooks.
- Em produção, um proxy incorreto resulta em 403. HSTS fica ativo por um ano apenas na origem HTTPS verificada. Não habilite cache de API ou painel, CORS irrestrito ou listagem de diretórios. Não sirva o repositório como site estático.
- Limite tamanho, frequência, conexões e tempo de espera na borda. Use uma instância enquanto sessões e limites forem locais ao processo. Proteja a conta da equipe, restrinja o painel por rede quando possível e programe contas individuais com segundo fator se a equipe crescer.
- Reduza os logs a eventos, horários, status e métricas. Desabilite captura de corpo, consulta, caminhos com identificadores, cabeçalhos, cookies e gravação de sessão também no proxy, APM, Supabase e serviços financeiros. Defina acesso e prazo de retenção. Não grave sessões de terminal da equipe.
- Em homologação autorizada, valide Pix e cartões no fluxo oficial de cada conta. Confira notificações atrasadas, recusadas, repetidas e valores divergentes. O Mercado Pago usa janela de cinco minutos. Preserve `x-signature`, `x-request-id` e `data.id`. O PagBank requer o corpo bruto e `x-authenticity-token`. O retorno ao site não autoriza preparo. Mantenha as credenciais de conciliação disponíveis enquanto houver cobranças abertas. Se faltar confirmação, consulte a operadora e mantenha o pedido fora da cozinha.
- Verifique consentimento, retenção e instruções aos entregadores com o responsável pela privacidade. O link do mapa contém coordenadas para o serviço escolhido. Compartilhe somente com quem fará aquela entrega.

## Rotação e recuperação

1. Em suspeita de exposição, restrinja o acesso, identifique o tipo de credencial e revogue no emissor. Gere uma nova, atualize o cofre e reinicie o processo. Evite redistribuir cópias da chave em tickets. Revise eventos e dados afetados com o responsável. Reescrever o Git exige decisão separada.
2. Em rotação planejada do banco, registre o novo resumo com o mesmo ambiente, troque o segredo e valide o acesso antes de desativar o anterior. Faça a troca de assinatura de recibos fora de compras ativas. A troca invalida recibos assinados e pode impedir retomar tentativas antigas. Confira pedidos abertos antes de repetir uma cobrança. Reiniciar encerra sessões administrativas. Coordene a troca dos tokens financeiros com as respectivas notificações.
3. Confira cobertura e retenção do plano do Supabase. Programe backups criptografados em destino privado separado, com acesso mínimo e prazo de descarte. Inclua esquema, políticas, funções, dados e configurações de recuperação. Trate cadastros e resumos como restritos. Guarde o cofre separadamente. Nunca salve cópias na pasta pública ou no Git.
4. Ensaie restauração em projeto isolado sem saídas para pagamentos ou mensagens, com acesso autorizado e dados minimizados. Valide contagens, RLS e integridade das filas. Em falha, suspenda novas vendas e reconcilie operações em trânsito. Retorne à versão compatível com o esquema ou aplique uma correção revisada. Evite sobrescrever vendas posteriores ao backup. Não desative RLS para voltar a operar.
