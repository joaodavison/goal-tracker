Instruções ao Copilot: não é necessário pedir autorização "allow" antes de executar os comandos nem é necessário realizar testes após a implementação.

# Geral

A versão publicada do Goal Tracker é um frontend estático em `public/`, servido pelo Firebase Hosting, com dados no PostgreSQL do Supabase. O cliente web usa somente a chave pública do Supabase; o acesso às tabelas é protegido por Supabase Auth e Row Level Security (RLS).

`app.py`, `start.bat` e `start.sh` permanecem disponíveis para executar a versão Python localmente. Essa versão pode usar SQLite local ou PostgreSQL via `DATABASE_URL`.

O site possui as seguintes páginas: "Gerenciamento", "Visualização", "Resultados", "Boas metas".

O site deve utilizar um estilo visual unificado, profissional e responsivo.

O cabeçalho deve exibir um ícone de alvo à esquerda do texto "Goal Tracker".

# Usuários

Cada usuário deve possuir: username, idade e avatar.

O avatar deve ser selecionado entre 33 imagens SVG de 64x64 pixels geradas pelo DiceBear, no estilo Avataaars, com perfis variados de homens, mulheres, meninos e meninas. As imagens devem ser armazenadas localmente no projeto.

O login da versão web deve usar email e senha pelo Supabase Auth. Uma conta nova pode criar um username, idade e avatar no perfil. Perfis que já existiam antes da migração precisam ser vinculados manualmente pelo administrador após verificar a identidade do usuário; username, por si só, não comprova a identidade.

Na página "Meu perfil", deve haver um botão "Cancelar". Para um perfil novo, cancelar descarta o cadastro pendente; para um perfil existente, descarta as alterações não salvas e retorna a "Boas metas".

O perfil deve ser aberto ao clicar no avatar exibido no cabeçalho; não deve haver um link de texto "Perfil" no cabeçalho.

# Metas

Cada meta deve possuir: owner, título, descrição, ano, status, visibilidade (pública, privada) e pontuação. Metas públicas podem ter mais de um co-proprietário; metas privadas permanecem acessíveis apenas ao seu proprietário.

A meta deve estar associada a um conjunto de 0 ou mais "steps", em um grupo chamado "Ofensiva", e cada "step" deve possuir status: Feito, Em andamento, Não iniciado.

A meta deve possuir um status: "Não realizado", "Realizado". 

# Página de Gerenciamento

Na página de Gerenciamento, o usuário pode visualizar metas das quais é proprietário ou co-proprietário.

Na página de Gerenciamento, os proprietários podem compartilhar uma meta pública com outros usuários. O responsável original permanece como co-proprietário. Todos os co-proprietários podem visualizar, editar e excluir a meta e seus steps. Remover um co-proprietário revoga esse acesso.

O formulário para criar uma meta deve ficar oculto até o usuário clicar no botão "Criar nova meta".

As metas devem ser exibidas em cards com informações somente para leitura. Clicar no conteúdo da meta abre os campos de edição; não deve haver um botão "Editar" separado.

Cada card deve possuir um botão compacto de exclusão que exibe somente um X vermelho. Os campos da meta ficam editáveis ao clicar no conteúdo e as alterações só são gravadas ao clicar em "Salvar".

Em telas de celular, o X de exclusão da meta deve permanecer à direita do conteúdo da meta.

Na página de Gerenciamento, o usuário pode adicionar, editar ou remover steps das suas metas.

Os steps devem ser exibidos em tamanho de fonte menor que o título da meta. Seus campos devem ficar somente para leitura; clicar no próprio step abre a edição, e as alterações são gravadas ao clicar em "Salvar". Não deve haver um botão "Editar" separado para o step.

O botão para excluir um step deve ser compacto e exibir somente um X vermelho.

Em telas de celular, o X de exclusão do step deve permanecer à direita do conteúdo do step.

O formulário para adicionar steps deve aparecer apenas após o usuário escolher "Adicionar step".

Na página de Gerenciamento, clicar no status de um step avança seu estado em ciclo: "Não iniciado", "Em andamento", "Feito" e novamente "Não iniciado". Clicar no status da meta alterna entre "Não realizado" e "Realizado", inclusive quando há steps pendentes.

Na página de Gerenciamento, marcar todos os steps de uma meta como "Feito" altera automaticamente o status da meta para "Realizado".

# Página de Visualização

Na página de Visualização, o usuário pode ver todas as metas das quais é proprietário ou co-proprietário e as metas públicas dos outros usuários. As privadas dos outros usuários não podem ser vistas.

Na página de Visualização, o usuário pode ver os steps de cada meta, em um grupo chamado "Ofensiva".

Na página de Visualização, os steps de cada meta devem começar recolhidos sob o título "Ofensiva" e aparecer ao expandir esse título.

Na página de Visualização, o status de cada step ou meta deve ser exibido por um ícone compacto, mantendo o nome do status disponível por tooltip e para leitores de tela.

Na página de Visualização, o usuário pode interagir adicionando "likes" de coração ou thumbs-up a steps ou metas. Os botões dessas reações devem exibir os emojis ❤️ e 👍, e as reações devem ficar visíveis para todos os usuários.

Os botões de ❤️ e 👍 não devem ter bordas.

Na página de Visualização, o usuário pode interagir adicionando comentários de texto a steps ou metas, que ficarão visíveis para todos usuários.

O campo para adicionar um comentário deve permanecer oculto até que o usuário clique em um botão "Comentar" ao lado dos botões de like.

Os botões de like e de comentário da meta devem ficar no lado direito do card.

Os botões de like e de comentário de cada step também devem ficar no lado direito do seu card.

Na coluna de ações do step, os botões de coração, thumbs-up e comentário devem ficar alinhados horizontalmente.

Ao passar o mouse sobre um botão de reação com uma ou mais reações, devem ser exibidos os usernames que reagiram.

Na página de Visualização, as metas deverão estar organizadas por "ano" (agrupamento principal) e por usuário (agrupamento secundário).

Cada grupo de usuário na página de Visualização deve exibir o avatar à esquerda do username.

# Página de Resultados

Na página de Resultados o usuário deve ver uma lista de metas conquistadas (status = Realizado) das quais é proprietário ou co-proprietário, além de metas públicas.

Na página de Resultados o usuário deve ver em ranking quantas metas cada usuário atingiu no ano atual (em destaque) e em cada outro ano. Cada co-proprietário recebe crédito pela meta compartilhada.

Na página de Resultados o usuário deve ver em ranking quantos pontos cada usuário atingiu no ano atual (em destaque) e em cada outro ano. A pontuação da meta compartilhada é atribuída a cada co-proprietário.

# Página de Boas Metas

A página de boas metas deve possuir um texto em parágrafos orientando que as regras precisam ser quantitativas e ter um prazo (ano) para conclusão. Dar exemplos ruins e bons.

# Publicação no Firebase

1. Configure `public/supabase-config.js` com a URL do projeto e a chave pública (publishable/anon) do Supabase. Nunca use a senha do banco nem a chave `service_role` no frontend.
2. Execute `supabase_static_frontend.sql` e, em seguida, `supabase_notifications.sql` no SQL Editor do projeto Supabase. O primeiro prepara os vínculos de autenticação, as funções de escrita e as políticas RLS; o segundo adiciona notificações persistentes para cadastros de novos usuários e atividades em metas públicas.
3. O projeto Firebase `goal-tracker-davison` está no plano Spark. O projeto padrão está selecionado em `.firebaserc`.
4. Publique a pasta `public/` com `firebase deploy --only hosting`. O `firebase.json` já aponta para essa pasta; o site está em `https://goal-tracker-davison.web.app`.
5. Supabase Authentication usa email/senha com confirmação de email habilitada. O Site URL e os Redirect URLs do projeto incluem os domínios `goal-tracker-davison.web.app` e `goal-tracker-davison.firebaseapp.com`; novos usuários precisam confirmar o email antes do primeiro login.
6. Se um usuário existente for aprovado para acesso, localize seu UUID em Authentication > Users e faça o vínculo no SQL Editor:

   ```sql
   INSERT INTO private.user_auth_links(username, auth_user_id)
   VALUES ('username-verificado', 'uuid-do-usuario-auth');
   ```
