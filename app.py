import html
import http.server
import os
import secrets
import sqlite3
import urllib.parse
from http import HTTPStatus
from pathlib import Path


HOST = "0.0.0.0"
PORT = 8082
DB_FILE = Path(__file__).resolve().parent / "goal-tracker.db"
BASE_DIR = Path(__file__).resolve().parent
AVATARS = [f"avatar-{number}.svg" for number in range(1, 21)]


def database():
    connection = sqlite3.connect(DB_FILE)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    with database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                age INTEGER,
                avatar TEXT NOT NULL DEFAULT 'avatar-1.svg'
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                FOREIGN KEY(username) REFERENCES users(username)
            );
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                year INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'Não realizado',
                visibility TEXT NOT NULL DEFAULT 'privada',
                score INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(owner) REFERENCES users(username)
            );
            CREATE TABLE IF NOT EXISTS steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                goal_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Não iniciado',
                FOREIGN KEY(goal_id) REFERENCES goals(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS likes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                reaction TEXT NOT NULL,
                UNIQUE(username, target_type, target_id),
                FOREIGN KEY(username) REFERENCES users(username)
            );
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(username) REFERENCES users(username)
            );
            """
        )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if "palette" in columns:
            connection.execute("ALTER TABLE users DROP COLUMN palette")


def escape(value):
    return html.escape(str(value), quote=True)


def page(title, content, user=None):
    navigation = ""
    if user:
        navigation = """
        <nav>
          <a href="/gerenciamento">Gerenciamento</a>
          <a href="/visualizacao">Visualização</a>
          <a href="/resultados">Resultados</a>
          <a href="/boas-metas">Boas metas</a>
          <a href="/logout" class="logout">Sair</a>
        </nav>
        """
    else:
        navigation = '<nav><a href="/boas-metas">Boas metas</a></nav>'
    avatar = ""
    if user:
        avatar = (
            f'<a class="header-profile" href="/perfil" title="Meu perfil" '
            f'aria-label="Abrir meu perfil">'
            f'<img class="header-avatar" src="/static/avatars/{escape(user["avatar"])}" '
            f'alt="Avatar de {escape(user["username"])}"></a>'
        )
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} - Goal Tracker</title>
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <header>
    <div class="brand">Goal Tracker</div>
    {navigation}
    {avatar}
  </header>
  <main>{content}</main>
</body>
</html>"""


class GoalTrackerHandler(http.server.BaseHTTPRequestHandler):
    server_version = "GoalTracker/1.0"

    def send_html(self, body, status=HTTPStatus.OK):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_HEAD(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/static/"):
            self.serve_static(parsed.path)
            return
        body = b""
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()

    def send_redirect(self, location):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        self.end_headers()

    def cookies(self):
        cookies = {}
        raw = self.headers.get("Cookie", "")
        for item in raw.split(";"):
            if "=" in item:
                key, value = item.strip().split("=", 1)
                cookies[key] = value
        return cookies

    def current_user(self):
        token = self.cookies().get("session")
        if not token:
            return None
        with database() as connection:
            row = connection.execute(
                """
                SELECT users.* FROM sessions
                JOIN users ON users.username = sessions.username
                WHERE sessions.token = ?
                """,
                (token,),
            ).fetchone()
            return row

    def form_values(self, length=None):
        if length is None:
            length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        values = urllib.parse.parse_qs(raw)
        return {key: items[-1].strip() for key, items in values.items()}

    def require_user(self):
        user = self.current_user()
        if not user:
            self.send_redirect("/")
            return None
        return user

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/static/"):
            self.serve_static(path)
        elif path == "/":
            self.login_or_redirect()
        elif path == "/logout":
            self.logout()
        else:
            user = self.require_user()
            if not user:
                return
            if path == "/perfil":
                self.profile_page(user)
            elif path == "/gerenciamento":
                self.management_page(user)
            elif path == "/visualizacao":
                self.visualization_page(user)
            elif path == "/resultados":
                self.results_page(user)
            elif path == "/boas-metas":
                self.good_goals_page(user)
            else:
                self.send_html(page("Página não encontrada", "<h1>404</h1>", user), HTTPStatus.NOT_FOUND)

    def serve_static(self, path):
        relative = path.removeprefix("/static/")
        if "/" in relative:
            candidate = BASE_DIR / "static" / relative
        else:
            candidate = BASE_DIR / "static" / relative
        if not candidate.is_file() or BASE_DIR not in candidate.resolve().parents:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_types = {
            ".css": "text/css",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".jpg": "image/jpeg",
        }
        data = candidate.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_types.get(candidate.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def login_or_redirect(self):
        user = self.current_user()
        if user:
            self.send_redirect("/gerenciamento")
            return
        content = """
        <section class="login-card">
          <h1>Bem-vindo ao Goal Tracker</h1>
          <p>Digite seu username para entrar.</p>
          <form method="post" action="/login">
            <label>Username
              <input name="username" required maxlength="50" autocomplete="username">
            </label>
            <button type="submit">Entrar</button>
          </form>
        </section>
        """
        self.send_html(page("Entrar", content))

    def logout(self):
        token = self.cookies().get("session")
        if token:
            with database() as connection:
                connection.execute("DELETE FROM sessions WHERE token = ?", (token,))
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", "/")
        self.send_header("Set-Cookie", "session=; HttpOnly; Path=/; Max-Age=0")
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/login":
            self.login()
            return
        user = self.require_user()
        if not user:
            return
        if path == "/perfil":
            self.update_profile(user)
        elif path == "/metas/criar":
            self.create_goal(user)
        elif path.startswith("/metas/") and path.endswith("/editar"):
            goal_id = path.split("/")[2]
            self.update_goal(user, int(goal_id))
        elif path.startswith("/metas/") and path.endswith("/excluir"):
            goal_id = path.split("/")[2]
            self.delete_goal(user, int(goal_id))
        elif path.startswith("/metas/") and "/steps/criar" in path:
            goal_id = path.split("/")[2]
            self.create_step(user, int(goal_id))
        elif path.startswith("/steps/") and path.endswith("/editar"):
            step_id = path.split("/")[2]
            self.update_step(user, int(step_id))
        elif path.startswith("/steps/") and path.endswith("/excluir"):
            step_id = path.split("/")[2]
            self.delete_step(user, int(step_id))
        elif path.startswith("/interacao/"):
            self.interact(user, path)
        else:
            self.send_html(page("Página não encontrada", "<h1>404</h1>", user), HTTPStatus.NOT_FOUND)

    def login(self):
        values = self.form_values()
        username = values.get("username", "").strip()
        if not username:
            self.send_redirect("/")
            return
        with database() as connection:
            user = connection.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if not user:
                connection.execute(
                    "INSERT INTO users(username, age, avatar) VALUES (?, 0, 'avatar-1.svg')",
                    (username,),
                )
            token = secrets.token_hex(32)
            connection.execute("INSERT INTO sessions(token, username) VALUES (?, ?)", (token, username))
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", "/perfil")
        self.send_header("Set-Cookie", f"session={token}; HttpOnly; Path=/; SameSite=Lax")
        self.end_headers()

    def profile_page(self, user):
        avatar_options = "".join(
            f'<label class="avatar-option"><input type="radio" name="avatar" value="{escape(name)}" '
            f'{"checked" if name == user["avatar"] else ""}><img src="/static/avatars/{escape(name)}" alt="Avatar"></label>'
            for name in AVATARS
        )
        content = f"""
        <section>
          <h1>Meu perfil</h1>
          <form method="post" action="/perfil" class="card form-grid">
            <label>Username
              <input value="{escape(user["username"])}" disabled>
            </label>
            <label>Idade
              <input name="age" type="number" min="0" max="120" value="{escape(user["age"] or 0)}" required>
            </label>
            <fieldset class="avatar-fieldset"><legend>Avatar</legend><div class="avatar-grid">{avatar_options}</div></fieldset>
            <button type="submit">Salvar perfil</button>
          </form>
        </section>
        """
        self.send_html(page("Perfil", content, user))

    def update_profile(self, user):
        values = self.form_values()
        try:
            age = int(values.get("age", "0"))
        except ValueError:
            age = 0
        avatar = values.get("avatar", "avatar-1.svg")
        if avatar not in AVATARS:
            avatar = "avatar-1.svg"
        with database() as connection:
            connection.execute(
                "UPDATE users SET age = ?, avatar = ? WHERE username = ?",
                (age, avatar, user["username"]),
            )
        self.send_redirect("/boas-metas")

    def management_page(self, user):
        with database() as connection:
            goals = connection.execute(
                "SELECT * FROM goals WHERE owner = ? ORDER BY year DESC, title",
                (user["username"],),
            ).fetchall()
            goal_cards = []
            for goal in goals:
                steps = connection.execute(
                    "SELECT * FROM steps WHERE goal_id = ? ORDER BY id",
                    (goal["id"],),
                ).fetchall()
                step_rows = ""
                for step in steps:
                    step_rows += f"""
                    <li class="step-row">
                      <div class="step-summary">
                        <strong>{escape(step["title"])}</strong>
                        <span class="badge">{escape(step["status"])}</span>
                      </div>
                      <div class="step-actions">
                        <details class="step-edit">
                          <summary class="action-button">Editar</summary>
                          <form method="post" action="/steps/{step["id"]}/editar" class="inline-form">
                            <label>Step<input name="title" value="{escape(step["title"])}" required></label>
                            <label>Status<select name="status">{self.status_options(step["status"])}</select></label>
                            <button type="submit">Salvar</button>
                          </form>
                        </details>
                        <form method="post" action="/steps/{step["id"]}/excluir">
                          <button type="submit" class="danger" onclick="return confirm('Excluir este step?')">Excluir</button>
                        </form>
                      </div>
                    </li>
                    """
                goal_cards.append(
                    f"""
                    <article class="card goal-card">
                      <div class="goal-card-header">
                        <div>
                          <h2>{escape(goal["title"])}</h2>
                          <p class="goal-description-text">{escape(goal["description"]) or "Sem descrição."}</p>
                        </div>
                        <div class="goal-actions">
                          <form method="post" action="/metas/{goal["id"]}/excluir">
                            <button type="submit" class="danger" onclick="return confirm('Excluir esta meta?')">Excluir</button>
                          </form>
                        </div>
                      </div>
                      <div class="goal-metadata">
                        <span><strong>Ano:</strong> {escape(goal["year"])}</span>
                        <span><strong>Pontuação:</strong> {escape(goal["score"])}</span>
                        <span><strong>Visibilidade:</strong> {escape(goal["visibility"])}</span>
                        <span><strong>Status:</strong> <span class="badge">{escape(goal["status"])}</span></span>
                      </div>
                      <details class="goal-edit">
                        <summary class="action-button">Editar</summary>
                        <form method="post" action="/metas/{goal["id"]}/editar" class="goal-form">
                          <label class="goal-title">Título<input name="title" value="{escape(goal["title"])}" required></label>
                          <label class="goal-description">Descrição<textarea name="description" rows="3">{escape(goal["description"])}</textarea></label>
                          <label>Ano<input name="year" type="number" min="1" max="9999" value="{escape(goal["year"])}" required></label>
                          <label>Pontuação<input name="score" type="number" value="{escape(goal["score"])}" required></label>
                          <label>Visibilidade
                            <select name="visibility">
                              <option value="pública" {"selected" if goal["visibility"] == "pública" else ""}>Pública</option>
                              <option value="privada" {"selected" if goal["visibility"] == "privada" else ""}>Privada</option>
                            </select>
                          </label>
                          <label>Status
                            <select name="status">
                              <option value="Não realizado" {"selected" if goal["status"] == "Não realizado" else ""}>Não realizado</option>
                              <option value="Realizado" {"selected" if goal["status"] == "Realizado" else ""}>Realizado</option>
                            </select>
                          </label>
                          <button type="submit">Salvar</button>
                        </form>
                      </details>
                      <h3>Ofensiva</h3>
                      <ul class="step-list">{step_rows}</ul>
                      <details class="add-step-panel">
                        <summary class="action-button">Adicionar step</summary>
                        <form method="post" action="/metas/{goal["id"]}/steps/criar" class="inline-form">
                          <label>Step<input name="title" placeholder="Nome do step" required></label>
                          <label>Status<select name="status">{self.status_options("Não iniciado")}</select></label>
                          <button type="submit">Adicionar</button>
                        </form>
                      </details>
                    </article>
                    """
                )
        content = f"""
        <section>
          <h1>Gerenciamento</h1>
          <details class="new-goal-panel">
            <summary>Criar nova meta</summary>
            <article class="card">
              <form method="post" action="/metas/criar" class="goal-form">
                <label class="goal-title">Título<input name="title" required></label>
                <label class="goal-description">Descrição<textarea name="description" rows="3"></textarea></label>
                <label>Ano<input name="year" type="number" min="1" max="9999" value="2026" required></label>
                <label>Pontuação<input name="score" type="number" value="0" required></label>
                <label>Visibilidade
                  <select name="visibility"><option value="privada">Privada</option><option value="pública">Pública</option></select>
                </label>
                <label>Status
                  <select name="status"><option value="Não realizado">Não realizado</option><option value="Realizado">Realizado</option></select>
                </label>
                <button type="submit">Criar meta</button>
              </form>
            </article>
          </details>
          <div class="goal-grid">{''.join(goal_cards)}</div>
        </section>
        """
        self.send_html(page("Gerenciamento", content, user))

    def status_options(self, selected):
        return "".join(
            f'<option value="{escape(status)}" {"selected" if status == selected else ""}>{escape(status)}</option>'
            for status in ("Feito", "Em andamento", "Não iniciado")
        )

    def create_goal(self, user):
        values = self.form_values()
        title = values.get("title", "").strip()
        if not title:
            self.send_redirect("/gerenciamento")
            return
        year = self.valid_year(values.get("year"))
        score = self.valid_score(values.get("score"))
        visibility = values.get("visibility", "privada")
        if visibility not in ("pública", "privada"):
            visibility = "privada"
        status = values.get("status", "Não realizado")
        if status not in ("Não realizado", "Realizado"):
            status = "Não realizado"
        with database() as connection:
            connection.execute(
                "INSERT INTO goals(owner, title, description, year, status, visibility, score) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user["username"], title, values.get("description", ""), year, status, visibility, score),
            )
        self.send_redirect("/gerenciamento")

    def update_goal(self, user, goal_id):
        values = self.form_values()
        with database() as connection:
            goal = connection.execute(
                "SELECT * FROM goals WHERE id = ? AND owner = ?", (goal_id, user["username"])
            ).fetchone()
            if not goal:
                self.send_redirect("/gerenciamento")
                return
            title = values.get("title", "").strip()
            if not title:
                title = goal["title"]
            visibility = values.get("visibility", goal["visibility"])
            if visibility not in ("pública", "privada"):
                visibility = goal["visibility"]
            status = values.get("status", goal["status"])
            if status not in ("Não realizado", "Realizado"):
                status = goal["status"]
            steps = connection.execute("SELECT status FROM steps WHERE goal_id = ?", (goal_id,)).fetchall()
            if steps and not all(step["status"] == "Feito" for step in steps):
                status = "Não realizado"
            elif steps and all(step["status"] == "Feito" for step in steps):
                status = "Realizado"
            connection.execute(
                """UPDATE goals SET title = ?, description = ?, year = ?, status = ?, visibility = ?, score = ?
                   WHERE id = ?""",
                (
                    title,
                    values.get("description", ""),
                    self.valid_year(values.get("year"), goal["year"]),
                    status,
                    visibility,
                    self.valid_score(values.get("score"), goal["score"]),
                    goal_id,
                ),
            )
        self.send_redirect("/gerenciamento")

    def delete_goal(self, user, goal_id):
        with database() as connection:
            connection.execute("DELETE FROM likes WHERE target_type = 'goal' AND target_id = ?", (goal_id,))
            connection.execute("DELETE FROM comments WHERE target_type = 'goal' AND target_id = ?", (goal_id,))
            connection.execute(
                "DELETE FROM likes WHERE target_type = 'step' AND target_id IN (SELECT id FROM steps WHERE goal_id = ?)",
                (goal_id,),
            )
            connection.execute(
                "DELETE FROM comments WHERE target_type = 'step' AND target_id IN (SELECT id FROM steps WHERE goal_id = ?)",
                (goal_id,),
            )
            connection.execute("DELETE FROM goals WHERE id = ? AND owner = ?", (goal_id, user["username"]))
        self.send_redirect("/gerenciamento")

    def create_step(self, user, goal_id):
        values = self.form_values()
        title = values.get("title", "").strip()
        if not title:
            self.send_redirect("/gerenciamento")
            return
        status = values.get("status", "Não iniciado")
        if status not in ("Feito", "Em andamento", "Não iniciado"):
            status = "Não iniciado"
        with database() as connection:
            owner = connection.execute("SELECT owner FROM goals WHERE id = ?", (goal_id,)).fetchone()
            if owner and owner["owner"] == user["username"]:
                connection.execute("INSERT INTO steps(goal_id, title, status) VALUES (?, ?, ?)", (goal_id, title, status))
                self.refresh_goal_status(connection, goal_id)
        self.send_redirect("/gerenciamento")

    def update_step(self, user, step_id):
        values = self.form_values()
        with database() as connection:
            step = connection.execute(
                """
                SELECT steps.*, goals.owner AS owner FROM steps
                JOIN goals ON goals.id = steps.goal_id
                WHERE steps.id = ?
                """,
                (step_id,),
            ).fetchone()
            if not step or step["owner"] != user["username"]:
                self.send_redirect("/gerenciamento")
                return
            title = values.get("title", "").strip() or step["title"]
            status = values.get("status", step["status"])
            if status not in ("Feito", "Em andamento", "Não iniciado"):
                status = step["status"]
            connection.execute("UPDATE steps SET title = ?, status = ? WHERE id = ?", (title, status, step_id))
            self.refresh_goal_status(connection, step["goal_id"])
        self.send_redirect("/gerenciamento")

    def delete_step(self, user, step_id):
        with database() as connection:
            step = connection.execute(
                """
                SELECT steps.*, goals.owner AS owner FROM steps
                JOIN goals ON goals.id = steps.goal_id
                WHERE steps.id = ?
                """,
                (step_id,),
            ).fetchone()
            if step and step["owner"] == user["username"]:
                connection.execute("DELETE FROM likes WHERE target_type = 'step' AND target_id = ?", (step_id,))
                connection.execute("DELETE FROM comments WHERE target_type = 'step' AND target_id = ?", (step_id,))
                connection.execute("DELETE FROM steps WHERE id = ?", (step_id,))
                self.refresh_goal_status(connection, step["goal_id"])
        self.send_redirect("/gerenciamento")

    def refresh_goal_status(self, connection, goal_id):
        steps = connection.execute("SELECT status FROM steps WHERE goal_id = ?", (goal_id,)).fetchall()
        if steps and all(step["status"] == "Feito" for step in steps):
            connection.execute("UPDATE goals SET status = 'Realizado' WHERE id = ?", (goal_id,))
        elif steps:
            connection.execute("UPDATE goals SET status = 'Não realizado' WHERE id = ?", (goal_id,))

    def valid_year(self, value, default=None):
        try:
            year = int(value)
            if 1 <= year <= 9999:
                return year
        except (TypeError, ValueError):
            pass
        return default if default is not None else __import__("datetime").datetime.now().year

    def valid_score(self, value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def visualization_page(self, user):
        with database() as connection:
            goals = connection.execute(
                """
                SELECT * FROM goals
                WHERE owner = ? OR visibility = 'pública'
                ORDER BY year DESC, owner, title
                """,
                (user["username"],),
            ).fetchall()
            grouped = {}
            for goal in goals:
                grouped.setdefault(goal["year"], {})
                grouped[goal["year"]].setdefault(goal["owner"], []).append(goal)
            sections = []
            for year in sorted(grouped, reverse=True):
                groups = []
                for owner in sorted(grouped[year]):
                    cards = []
                    for goal in grouped[year][owner]:
                        cards.append(self.goal_view_card(connection, goal, user))
                    groups.append(f'<section class="user-group"><h3>{escape(owner)}</h3>{ "".join(cards)}</section>')
                sections.append(f'<section class="year-group"><h2>{escape(year)}</h2>{ "".join(groups)}</section>')
            content = f"<section><h1>Visualização</h1>{''.join(sections) if sections else '<p>Nenhuma meta disponível.</p>'}</section>"
        self.send_html(page("Visualização", content, user))

    def goal_view_card(self, connection, goal, user):
        steps = connection.execute("SELECT * FROM steps WHERE goal_id = ? ORDER BY id", (goal["id"],)).fetchall()
        steps_html = ""
        for step in steps:
            reactions = connection.execute(
                "SELECT reaction, COUNT(*) AS quantity FROM likes WHERE target_type = 'step' AND target_id = ? GROUP BY reaction",
                (step["id"],),
            ).fetchall()
            reaction_counts = "".join(
                f'<span>{escape(reaction["reaction"])} {reaction["quantity"]}</span>' for reaction in reactions
            )
            comments = connection.execute(
                "SELECT * FROM comments WHERE target_type = 'step' AND target_id = ? ORDER BY id",
                (step["id"],),
            ).fetchall()
            comments_html = "".join(
                f'<li><strong>{escape(comment["username"])}:</strong> {escape(comment["text"])}</li>'
                for comment in comments
            )
            steps_html += f"""
            <li class="view-step">
              <div><strong>{escape(step["title"])}</strong><span class="badge">{escape(step["status"])}</span></div>
              <div class="reactions">{reaction_counts}</div>
              {self.reaction_form("step", step["id"])}
              <form method="post" action="/interacao/step/{step["id"]}/comentar" class="comment-form">
                <input name="text" maxlength="500" placeholder="Comentar" required>
                <button type="submit">Enviar</button>
              </form>
              <ul class="comments">{comments_html}</ul>
            </li>
            """
        reactions = connection.execute(
            "SELECT reaction, COUNT(*) AS quantity FROM likes WHERE target_type = 'goal' AND target_id = ? GROUP BY reaction",
            (goal["id"],),
        ).fetchall()
        reaction_counts = "".join(
            f'<span>{escape(reaction["reaction"])} {reaction["quantity"]}</span>' for reaction in reactions
        )
        comments = connection.execute(
            "SELECT * FROM comments WHERE target_type = 'goal' AND target_id = ? ORDER BY id",
            (goal["id"],),
        ).fetchall()
        comments_html = "".join(
            f'<li><strong>{escape(comment["username"])}:</strong> {escape(comment["text"])}</li>'
            for comment in comments
        )
        return f"""
        <article class="card view-goal">
          <h3>{escape(goal["title"])}</h3>
          <p>{escape(goal["description"])}</p>
          <p><span class="badge">{escape(goal["status"])}</span> <span>Pontuação: {goal["score"]}</span></p>
          <div class="reactions">{reaction_counts}</div>
          {self.reaction_form("goal", goal["id"])}
          <form method="post" action="/interacao/goal/{goal["id"]}/comentar" class="comment-form">
            <input name="text" maxlength="500" placeholder="Comentar" required>
            <button type="submit">Enviar</button>
          </form>
          <ul class="comments">{comments_html}</ul>
          <h4>Ofensiva</h4>
          <ul class="step-list">{steps_html}</ul>
        </article>
        """

    def reaction_form(self, target_type, target_id):
        return f"""
        <form method="post" action="/interacao/{target_type}/{target_id}/likear" class="reaction-form">
          <button type="submit" name="reaction" value="❤️" class="emoji-button" title="Coração" aria-label="Curtir com coração">❤️</button>
          <button type="submit" name="reaction" value="👍" class="emoji-button" title="Thumbs-up" aria-label="Curtir com thumbs-up">👍</button>
        </form>
        """

    def interact(self, user, path):
        parts = path.strip("/").split("/")
        if len(parts) != 4:
            self.send_redirect("/visualizacao")
            return
        _, target_type, target_id_text, action = parts
        try:
            target_id = int(target_id_text)
        except ValueError:
            self.send_redirect("/visualizacao")
            return
        if target_type not in ("goal", "step"):
            self.send_redirect("/visualizacao")
            return
        values = self.form_values()
        with database() as connection:
            if action == "likear":
                reaction = values.get("reaction", "")
                if reaction not in ("❤️", "👍"):
                    reaction = "👍"
                existing = connection.execute(
                    "SELECT id FROM likes WHERE username = ? AND target_type = ? AND target_id = ?",
                    (user["username"], target_type, target_id),
                ).fetchone()
                if existing:
                    connection.execute("DELETE FROM likes WHERE id = ?", (existing["id"],))
                else:
                    connection.execute(
                        "INSERT INTO likes(username, target_type, target_id, reaction) VALUES (?, ?, ?, ?)",
                        (user["username"], target_type, target_id, reaction),
                    )
            elif action == "comentar":
                text = values.get("text", "").strip()
                if text:
                    connection.execute(
                        "INSERT INTO comments(username, target_type, target_id, text) VALUES (?, ?, ?, ?)",
                        (user["username"], target_type, target_id, text),
                    )
        self.send_redirect("/visualizacao")

    def results_page(self, user):
        import datetime

        current_year = datetime.datetime.now().year
        with database() as connection:
            achieved = connection.execute(
                """
                SELECT goals.*, users.avatar FROM goals
                JOIN users ON users.username = goals.owner
                WHERE goals.status = 'Realizado' AND (goals.owner = ? OR goals.visibility = 'pública')
                ORDER BY goals.year DESC, goals.owner, goals.title
                """,
                (user["username"],),
            ).fetchall()
            achieved_html = "".join(
                f'<li><strong>{escape(goal["title"])}</strong> - {escape(goal["owner"])} ({goal["year"]}) - {goal["score"]} pontos</li>'
                for goal in achieved
            )
            years = connection.execute(
                """
                SELECT DISTINCT year FROM goals
                WHERE status = 'Realizado' AND (owner = ? OR visibility = 'pública')
                ORDER BY year DESC
                """,
                (user["username"],),
            ).fetchall()
            ranking_sections = []
            for row in years:
                year = row["year"]
                ranking = connection.execute(
                    """
                    SELECT owner, COUNT(*) AS goals_count, SUM(score) AS points
                    FROM goals
                    WHERE status = 'Realizado' AND year = ? AND (owner = ? OR visibility = 'pública')
                    GROUP BY owner
                    ORDER BY goals_count DESC, points DESC, owner
                    """,
                    (year, user["username"]),
                ).fetchall()
                ranking_html = "".join(
                    f'<li><strong>{escape(ranking_row["owner"])}</strong>: '
                    f'{ranking_row["goals_count"]} metas, {ranking_row["points"] or 0} pontos</li>'
                    for ranking_row in ranking
                )
                highlight = " destaque" if year == current_year else ""
                ranking_sections.append(
                    f'<section class="card ranking{highlight}"><h3>{year}{" - Ano atual" if year == current_year else ""}</h3>'
                    f'<ol>{ranking_html}</ol></section>'
                )
        content = f"""
        <section>
          <h1>Resultados</h1>
          <article class="card">
            <h2>Metas conquistadas</h2>
            <ul>{achieved_html if achieved_html else '<li>Nenhuma meta conquistada.</li>'}</ul>
          </article>
          <h2>Ranking</h2>
          {''.join(ranking_sections) if ranking_sections else '<p>Nenhum resultado disponível.</p>'}
        </section>
        """
        self.send_html(page("Resultados", content, user))

    def good_goals_page(self, user):
        content = """
        <section>
          <h1>Boas metas</h1>
          <article class="card prose">
            <p>Uma boa meta precisa ser <strong>quantitativa</strong>: ela deve indicar claramente o que será medido e qual quantidade precisa ser alcançada. Assim, fica simples saber se a meta foi realizada.</p>
            <p>Também é importante definir um <strong>prazo</strong>, informado pelo ano da meta. O prazo evita que o objetivo fique indefinido e permite acompanhar os resultados em cada ano.</p>
            <h2>Exemplos ruins</h2>
            <ul>
              <li>“Melhorar minha saúde.”</li>
              <li>“Ler mais livros.”</li>
              <li>“Economizar dinheiro.”</li>
              <li>“Aprender um idioma.”</li>
            </ul>
            <h2>Exemplos bons</h2>
            <ul>
              <li>“Ler 12 livros até dezembro deste ano.”</li>
              <li>“Economizar R$ 6.000 até o fim do ano.”</li>
              <li>“Praticar exercícios 3 vezes por semana durante 40 semanas.”</li>
              <li>“Concluir um curso de idioma com 80 horas de estudo até o prazo definido.”</li>
            </ul>
          </article>
        </section>
        """
        self.send_html(page("Boas metas", content, user))


if __name__ == "__main__":
    initialize_database()
    server = http.server.ThreadingHTTPServer((HOST, PORT), GoalTrackerHandler)
    print(f"Goal Tracker iniciado em http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
