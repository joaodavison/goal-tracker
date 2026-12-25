# Geral

O site Goal Tracker é uma página web que utiliza banco de dados SQLite.

O banco de dados fica no arquivo `goal-tracker.db`, na raiz do projeto.

O servidor web é executado na porta `8082` e vinculado a todas as interfaces da rede local por meio do endereço `0.0.0.0`.

O arquivo `start.bat` e `start.sh` deve iniciar o servidor web e o banco de dados.

O site possui as seguintes páginas: "Gerenciamento", "Visualização", "Resultados", "Boas metas".

# Usuários

Cada usuário deve possuir: username, idade, avatar, paleta de cores.

O avatar deve ser selecionado a partir de um conjunto de imagens de rostos em baixa resolução.

Ao entrar no site, o usuário deve ser questionado sobre seu username para realizar o login.

As paginas para cada usuário logado devem utilizar a paleta de cores daquele usuário.

# Metas

Cada meta deve possuir: owner, título, descrição, ano, status, visibilidade (pública, privada) e pontuação.

A meta deve estar associada a um conjunto de 0 ou mais "steps", em um grupo chamado "Ofensiva", e cada "step"" deve possuir status: Feito, Em andamento, Não iniciado.

A meta deve possuir um status: "Não realizado", "Realizado". 

# Página de Gerenciamento

Na página de Gerenciamento, o usuário pode visualizar apenas as suas metas (owner = username).

Na página de Gerenciamento, o usuário pode criar, editar ou excluir metas.

Na página de Gerenciamento, o usuário pode adicionar, editar ou remover steps das suas metas.

Na página de Gerenciamento, o usuário pode alterar o status dos steps e das metas.

Na página de Gerenciamento, se o usuário marcar todos os steps de uma meta como "Feito", a meta deverá automaticamente ter seu status alterado para "Realizado".

# Página de Visualização

Na página de Visualização, o usuário pode ver todas as suas metas e as metas públicas dos outros usuários. As privadas dos outros usuários não podem ser vistas.

Na página de Visualização, o usuário pode ver os steps de cada meta, em um grupo chamado "Ofensiva".

Na página de Visualização, o usuário pode ver o status de cada step ou meta.

Na página de Visualização, o usuário pode interagir adicionando "likes" de coração ou thumbs-up a steps ou metas, que ficarão visíveis para todos usuários.

Na página de Visualização, o usuário pode interagir adicionando comentários de texto a steps ou metas, que ficarão visíveis para todos usuários.

Na página de Visualização, as metas deverão estar organizadas por "ano" (agrupamento principal) e por usuário (agrupamento secundário).

# Página de Resultados

Na página de Resultados o usuário deve ver uma lista de metas conquistadas (status = Realizado).

Na página de Resultados o usuário deve ver em ranking quantas metas cada usuário atingiu no ano atual (em destaque) e em cada outro ano.

Na página de Resultados o usuário deve ver em ranking quantos pontos cada usuário atingiu no ano atual (em destaque) e em cada outro ano.

# Página de Boas Metas

A página de boas metas deve possuir um texto em parágrafos orientando que as regras precisam ser quantitativas e ter um prazo (ano) para conclusão. Dar exemplos ruins e bons.