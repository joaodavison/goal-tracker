import html
import http.server
import os
import secrets
import sqlite3
import urllib.parse
from contextlib import contextmanager
from datetime import date
from http import HTTPStatus
from pathlib import Path


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATABASE_FILE = ROOT / "goal-tracker.db"
ENV_FILE = ROOT / ".env"
if ENV_FILE.is_file():
    try:
        from dotenv import load_dotenv
    except ImportError as error:
        raise RuntimeError("Install requirements.txt to load the local .env file.") from error
    load_dotenv(ENV_FILE)
HOST = "0.0.0.0"
PORT = 8082
AVATARS = tuple(f"avatar-{number}.svg" for number in range(1, 34))
GOAL_STATUSES = ("Não realizado", "Realizado")
STEP_STATUSES = ("Não iniciado", "Em andamento", "Feito")
VISIBILITIES = ("privada", "pública")
REACTIONS = ("❤️", "👍")


class DatabaseConnection:
    def __init__(self, connection, is_postgres=False):
        self.connection = connection
        self.is_postgres = is_postgres

    def execute(self, query, parameters=()):
        if self.is_postgres:
            query = query.replace("?", "%s")
        return self.connection.execute(query, parameters)

    def executemany(self, query, parameters):
        if self.is_postgres:
            query = query.replace("?", "%s")
            return self.connection.cursor().executemany(query, parameters)
        return self.connection.executemany(query, parameters)

    def __getattr__(self, name):
        return getattr(self.connection, name)


@contextmanager
def database():
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as error:
            raise RuntimeError(
                "Install psycopg to use the PostgreSQL database configured by DATABASE_URL."
            ) from error
        raw_connection = psycopg.connect(
            database_url,
            row_factory=dict_row,
            prepare_threshold=None,
        )
        connection = DatabaseConnection(raw_connection, is_postgres=True)
    else:
        raw_connection = sqlite3.connect(DATABASE_FILE, timeout=10)
        raw_connection.row_factory = sqlite3.Row
        raw_connection.execute("PRAGMA foreign_keys = ON")
        connection = DatabaseConnection(raw_connection)
    try:
        yield connection
        raw_connection.commit()
    except Exception:
        raw_connection.rollback()
        raise
    finally:
        raw_connection.close()


def initialize_database():
    with database() as connection:
        if connection.is_postgres:
            initialize_postgres_database(connection)
            return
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
            CREATE TABLE IF NOT EXISTS pending_profiles (
                token TEXT PRIMARY KEY,
                username TEXT NOT NULL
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
            CREATE TABLE IF NOT EXISTS goal_owners (
                goal_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                PRIMARY KEY(goal_id, username),
                FOREIGN KEY(goal_id) REFERENCES goals(id) ON DELETE CASCADE,
                FOREIGN KEY(username) REFERENCES users(username)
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
            CREATE INDEX IF NOT EXISTS goals_year_status_idx ON goals(year, status);
            CREATE INDEX IF NOT EXISTS goals_owner_year_idx ON goals(owner, year);
            CREATE INDEX IF NOT EXISTS goal_owners_username_idx ON goal_owners(username, goal_id);
            CREATE INDEX IF NOT EXISTS steps_goal_idx ON steps(goal_id);
            CREATE INDEX IF NOT EXISTS comments_target_idx ON comments(target_type, target_id);
            CREATE INDEX IF NOT EXISTS likes_target_idx ON likes(target_type, target_id);
            INSERT OR IGNORE INTO goal_owners(goal_id, username)
            SELECT id, owner FROM goals;
            """
        )


def initialize_postgres_database(connection):
    statements = (
        """
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            age INTEGER,
            avatar TEXT NOT NULL DEFAULT 'avatar-1.svg'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            username TEXT NOT NULL REFERENCES users(username)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS pending_profiles (
            token TEXT PRIMARY KEY,
            username TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            owner TEXT NOT NULL REFERENCES users(username),
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            year INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Não realizado',
            visibility TEXT NOT NULL DEFAULT 'privada',
            score INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS goal_owners (
            goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
            username TEXT NOT NULL REFERENCES users(username),
            PRIMARY KEY(goal_id, username)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS steps (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Não iniciado'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS likes (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            username TEXT NOT NULL REFERENCES users(username),
            target_type TEXT NOT NULL,
            target_id INTEGER NOT NULL,
            reaction TEXT NOT NULL,
            UNIQUE(username, target_type, target_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            username TEXT NOT NULL REFERENCES users(username),
            target_type TEXT NOT NULL,
            target_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "CREATE INDEX IF NOT EXISTS goals_year_status_idx ON goals(year, status)",
        "CREATE INDEX IF NOT EXISTS goals_owner_year_idx ON goals(owner, year)",
        "CREATE INDEX IF NOT EXISTS goal_owners_username_idx ON goal_owners(username, goal_id)",
        "CREATE INDEX IF NOT EXISTS steps_goal_idx ON steps(goal_id)",
        "CREATE INDEX IF NOT EXISTS comments_target_idx ON comments(target_type, target_id)",
        "CREATE INDEX IF NOT EXISTS likes_target_idx ON likes(target_type, target_id)",
        """
        INSERT INTO goal_owners(goal_id, username)
        SELECT id, owner FROM goals
        ON CONFLICT (goal_id, username) DO NOTHING
        """,
    )
    for statement in statements:
        connection.execute(statement)


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def page(title, content, user=None):
    if user:
        navigation = """
        <nav aria-label="Navegação principal">
          <a href="/gerenciamento">Gerenciamento</a>
          <a href="/visualizacao">Visualização</a>
          <a href="/resultados">Resultados</a>
          <a href="/boas-metas">Boas metas</a>
          <a class="logout" href="/logout">Sair</a>
        </nav>
        """
        profile = (
            f'<a class="profile-link" href="/perfil" aria-label="Abrir meu perfil" title="Meu perfil">'
            f'<img src="/static/avatars/{esc(user["avatar"])}" alt="Avatar de {esc(user["username"])}"></a>'
        )
    else:
        navigation = '<nav aria-label="Navegação principal"><a href="/boas-metas">Boas metas</a></nav>'
        profile = ""
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>{esc(title)} · Goal Tracker</title>
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <header class="site-header">
    <a class="brand" href="/">
      <svg class="brand-icon" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
        <circle cx="16" cy="16" r="13" fill="none" stroke="currentColor" stroke-width="2"></circle>
        <circle cx="16" cy="16" r="8" fill="none" stroke="currentColor" stroke-width="2"></circle>
        <circle cx="16" cy="16" r="3" fill="currentColor"></circle>
      </svg>
      <span>Goal Tracker</span>
    </a>
    {navigation}
    {profile}
  </header>
  <main>{content}</main>
</body>
</html>"""


class GoalTrackerHandler(http.server.BaseHTTPRequestHandler):
    server_version = "GoalTracker"

    def send_html(self, markup, status=HTTPStatus.OK):
        body = markup.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location, cookie=None):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def error_page(self, message, status=HTTPStatus.BAD_REQUEST, user=None):
        markup = page("Não foi possível concluir", f'<section class="card"><h1>Não foi possível concluir</h1><p>{esc(message)}</p><a class="button-link" href="/gerenciamento">Voltar</a></section>', user)
        self.send_html(markup, status)

    def cookie_value(self, name):
        for item in self.headers.get("Cookie", "").split(";"):
            key, separator, value = item.strip().partition("=")
            if separator and key == name:
                return value
        return ""

    def current_user(self):
        token = self.cookie_value("session")
        if not token:
            return None
        with database() as connection:
            return connection.execute(
                """
                SELECT users.*
                FROM sessions
                JOIN users ON users.username = sessions.username
                WHERE sessions.token = ?
                """,
                (token,),
            ).fetchone()

    def pending_profile(self):
        token = self.cookie_value("session")
        if not token:
            return None
        with database() as connection:
            pending = connection.execute(
                "SELECT username FROM pending_profiles WHERE token = ?",
                (token,),
            ).fetchone()
        if not pending:
            return None
        return {"username": pending["username"], "age": 0, "avatar": AVATARS[0]}

    def read_form(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > 1_000_000:
            raise ValueError("O formulário enviado é inválido.")
        raw = self.rfile.read(length).decode("utf-8")
        fields = urllib.parse.parse_qs(raw, keep_blank_values=True)
        return {
            key: [value.strip() for value in values] if key == "coowners" else values[-1].strip()
            for key, values in fields.items()
        }

    def require_user(self):
        user = self.current_user()
        if not user:
            self.redirect("/")
        return user

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith("/static/"):
            self.serve_static(path)
            return
        if path == "/":
            user = self.current_user()
            if user:
                self.redirect("/gerenciamento")
            elif self.pending_profile():
                self.redirect("/perfil")
            else:
                self.login_page()
            return
        if path == "/perfil":
            user = self.current_user()
            if user:
                self.profile_page(user)
            else:
                pending = self.pending_profile()
                if pending:
                    self.profile_page(pending, is_new=True)
                else:
                    self.redirect("/")
            return
        if path == "/boas-metas":
            self.good_goals_page(self.current_user())
            return
        if path == "/logout":
            self.logout()
            return

        user = self.require_user()
        if not user:
            return
        routes = {
            "/perfil": self.profile_page,
            "/gerenciamento": self.management_page,
            "/visualizacao": self.visualization_page,
            "/resultados": self.results_page,
        }
        handler = routes.get(path)
        if handler:
            handler(user)
        else:
            self.send_html(page("Página não encontrada", '<section class="card"><h1>Página não encontrada</h1></section>', user), HTTPStatus.NOT_FOUND)

    def do_HEAD(self):
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith("/static/"):
            self.serve_static(path, head_only=True)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def serve_static(self, path, head_only=False):
        relative = urllib.parse.unquote(path.removeprefix("/static/"))
        candidate = (STATIC_DIR / relative).resolve()
        static_root = STATIC_DIR.resolve()
        if not candidate.is_relative_to(static_root) or not candidate.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_types = {
            ".css": "text/css; charset=utf-8",
            ".svg": "image/svg+xml",
        }
        body = candidate.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_types.get(candidate.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def login_page(self, message=""):
        error = f'<p class="form-error">{esc(message)}</p>' if message else ""
        content = f"""
        <section class="login-panel">
          <p class="eyebrow">Bem-vindo</p>
          <h1>Defina seus objetivos.</h1>
          <p class="muted">Entre com seu username para acompanhar metas e celebrar conquistas.</p>
          {error}
          <form method="post" action="/login" class="stack-form">
            <label for="username">Username</label>
            <input id="username" name="username" maxlength="50" autocomplete="username" required autofocus>
            <button type="submit">Entrar</button>
          </form>
          <a class="quiet-link" href="/boas-metas">Como criar boas metas</a>
        </section>
        """
        self.send_html(page("Entrar", content))

    def login(self):
        try:
            username = self.read_form().get("username", "").strip()
        except (UnicodeDecodeError, ValueError):
            self.login_page("Informe um username válido.")
            return
        if not username:
            self.login_page("Informe um username para continuar.")
            return
        username = username[:50]
        token = secrets.token_urlsafe(32)
        with database() as connection:
            existing_user = connection.execute(
                "SELECT 1 FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            if existing_user:
                connection.execute(
                    "INSERT INTO sessions(token, username) VALUES (?, ?)",
                    (token, username),
                )
                destination = "/boas-metas"
            else:
                connection.execute(
                    "INSERT INTO pending_profiles(token, username) VALUES (?, ?)",
                    (token, username),
                )
                destination = "/perfil"
        self.redirect(destination, f"session={token}; HttpOnly; Path=/; SameSite=Lax")

    def logout(self):
        token = self.cookie_value("session")
        if token:
            with database() as connection:
                connection.execute("DELETE FROM sessions WHERE token = ?", (token,))
                connection.execute("DELETE FROM pending_profiles WHERE token = ?", (token,))
        self.redirect("/", "session=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax")

    def profile_page(self, user, is_new=False):
        avatars = "".join(
            f"""
            <label class="avatar-choice">
              <input type="radio" name="avatar" value="{esc(filename)}" {"checked" if user["avatar"] == filename else ""}>
              <img src="/static/avatars/{esc(filename)}" alt="Avatar {index}">
            </label>
            """
            for index, filename in enumerate(AVATARS, start=1)
        )
        content = f"""
        <section class="page-heading"><p class="eyebrow">Conta</p><h1>Meu perfil</h1><p class="muted">Atualize seus dados e escolha um avatar.</p></section>
        <form method="post" action="/perfil" class="card profile-form">
          <label for="profile-username">Username</label>
          <input id="profile-username" value="{esc(user["username"])}" disabled>
          <label for="profile-age">Idade</label>
          <input id="profile-age" name="age" type="number" min="0" max="120" value="{esc(user["age"] or 0)}" required>
          <fieldset class="avatar-fieldset"><legend>Escolha seu avatar</legend><div class="avatar-grid">{avatars}</div></fieldset>
          <button type="submit">Salvar perfil</button>
          <button type="submit" class="quiet-button" formaction="/perfil/cancelar" formmethod="post" formnovalidate>Cancelar</button>
        </form>
        """
        self.send_html(page("Meu perfil", content, None if is_new else user))

    def cancel_profile(self):
        user = self.current_user()
        if user:
            self.redirect("/boas-metas")
            return
        token = self.cookie_value("session")
        if token:
            with database() as connection:
                connection.execute("DELETE FROM pending_profiles WHERE token = ?", (token,))
        self.redirect("/", "session=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax")

    def update_profile(self, user, is_new=False):
        try:
            values = self.read_form()
            age = int(values.get("age", ""))
        except (UnicodeDecodeError, ValueError):
            self.error_page("Informe uma idade válida.", user=None if is_new else user)
            return
        avatar = values.get("avatar", "")
        if not 0 <= age <= 120 or avatar not in AVATARS:
            self.error_page("Confira a idade e selecione um dos avatares disponíveis.", user=None if is_new else user)
            return
        with database() as connection:
            if is_new:
                token = self.cookie_value("session")
                pending = connection.execute(
                    "SELECT username FROM pending_profiles WHERE token = ?",
                    (token,),
                ).fetchone()
                if not pending or pending["username"] != user["username"]:
                    self.redirect("/")
                    return
                connection.execute(
                    """
                    INSERT INTO users(username, age, avatar) VALUES (?, ?, ?)
                    ON CONFLICT(username) DO NOTHING
                    """,
                    (user["username"], age, avatar),
                )
                connection.execute(
                    "INSERT INTO sessions(token, username) VALUES (?, ?)",
                    (token, user["username"]),
                )
                connection.execute("DELETE FROM pending_profiles WHERE token = ?", (token,))
            else:
                connection.execute(
                    "UPDATE users SET age = ?, avatar = ? WHERE username = ?",
                    (age, avatar, user["username"]),
                )
        self.redirect("/boas-metas")

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/login":
            self.login()
            return
        if path == "/perfil/cancelar":
            self.cancel_profile()
            return
        if path == "/perfil":
            user = self.current_user()
            if user:
                self.update_profile(user)
            else:
                pending = self.pending_profile()
                if pending:
                    self.update_profile(pending, is_new=True)
                else:
                    self.redirect("/")
            return
        user = self.require_user()
        if not user:
            return
        if path == "/metas/criar":
            self.create_goal(user)
            return
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "metas" and parts[2] in ("editar", "excluir", "status"):
            goal_id = self.parse_id(parts[1])
            if goal_id is None:
                self.error_page("Meta não encontrada.", HTTPStatus.NOT_FOUND, user)
            elif parts[2] == "editar":
                self.update_goal(user, goal_id)
            elif parts[2] == "status":
                self.advance_goal_status(user, goal_id)
            else:
                self.delete_goal(user, goal_id)
            return
        if len(parts) == 4 and parts[0] == "metas" and parts[2:4] == ["steps", "criar"]:
            goal_id = self.parse_id(parts[1])
            if goal_id is None:
                self.error_page("Meta não encontrada.", HTTPStatus.NOT_FOUND, user)
            else:
                self.create_step(user, goal_id)
            return
        if len(parts) == 3 and parts[0] == "steps" and parts[2] in ("editar", "excluir", "status"):
            step_id = self.parse_id(parts[1])
            if step_id is None:
                self.error_page("Step não encontrado.", HTTPStatus.NOT_FOUND, user)
            elif parts[2] == "editar":
                self.update_step(user, step_id)
            elif parts[2] == "status":
                self.advance_step_status(user, step_id)
            else:
                self.delete_step(user, step_id)
            return
        if len(parts) == 4 and parts[0] == "interacao":
            self.interact(user, parts[1], self.parse_id(parts[2]), parts[3])
            return
        self.send_html(page("Página não encontrada", '<section class="card"><h1>Página não encontrada</h1></section>', user), HTTPStatus.NOT_FOUND)

    @staticmethod
    def parse_id(value):
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number if number > 0 else None

    def parse_goal_fields(self, values, current=None):
        title = values.get("title", "").strip()
        description = values.get("description", "").strip()
        try:
            year = int(values.get("year", ""))
            score = int(values.get("score", ""))
        except ValueError:
            raise ValueError("Ano e pontuação devem ser números inteiros.") from None
        status = values.get("status", "")
        visibility = values.get("visibility", "")
        if not title:
            raise ValueError("O título da meta é obrigatório.")
        if not 1 <= year <= 9999:
            raise ValueError("Informe um ano válido.")
        if status not in GOAL_STATUSES or visibility not in VISIBILITIES:
            raise ValueError("Selecione um status e uma visibilidade válidos.")
        return title, description, year, status, visibility, score

    @staticmethod
    def selected_coowners(values, username):
        selected = values.get("coowners", [])
        if not isinstance(selected, list):
            raise ValueError("A lista de co-proprietários é inválida.")
        return list(dict.fromkeys(name for name in selected if name and name != username))

    @staticmethod
    def validate_coowners(connection, usernames, visibility):
        if usernames and visibility != "pública":
            raise ValueError("Somente metas públicas podem ser compartilhadas.")
        if not usernames:
            return
        placeholders = ", ".join("?" for _ in usernames)
        existing = {
            row["username"]
            for row in connection.execute(
                f"SELECT username FROM users WHERE username IN ({placeholders})",
                usernames,
            )
        }
        if existing != set(usernames):
            raise ValueError("Selecione apenas usuários existentes.")

    @staticmethod
    def save_goal_owners(connection, goal_id, usernames):
        connection.execute("DELETE FROM goal_owners WHERE goal_id = ?", (goal_id,))
        connection.executemany(
            "INSERT INTO goal_owners(goal_id, username) VALUES (?, ?)",
            ((goal_id, username) for username in usernames),
        )

    @staticmethod
    def coowner_choices(connection, username, selected=(), original_owner=None):
        selected = set(selected)
        users = connection.execute(
            "SELECT username FROM users WHERE username != ? ORDER BY lower(username)",
            (username,),
        ).fetchall()
        if not users:
            return '<p class="muted">Cadastre outros usuários para compartilhar metas.</p>'
        return '<div class="coowner-list">' + "".join(
            (
                f'<label><input type="checkbox" checked disabled>'
                f'<span>{esc(row["username"])} (responsável original)</span></label>'
                f'<input type="hidden" name="coowners" value="{esc(row["username"])}">'
                if row["username"] == original_owner
                else f'<label><input type="checkbox" name="coowners" value="{esc(row["username"])}" '
                f'{"checked" if row["username"] in selected else ""}>'
                f'<span>{esc(row["username"])}</span></label>'
            )
            for row in users
        ) + "</div>"

    def create_goal(self, user):
        try:
            values = self.read_form()
            goal = self.parse_goal_fields(values)
            coowners = self.selected_coowners(values, user["username"])
        except (UnicodeDecodeError, ValueError) as error:
            self.error_page(str(error), user=user)
            return
        title, description, year, status, visibility, score = goal
        with database() as connection:
            try:
                self.validate_coowners(connection, coowners, visibility)
            except ValueError as error:
                self.error_page(str(error), user=user)
                return
            insert = connection.execute(
                """
                INSERT INTO goals(owner, title, description, year, status, visibility, score)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """ + (" RETURNING id" if connection.is_postgres else ""),
                (user["username"], title, description, year, status, visibility, score),
            )
            goal_id = insert.fetchone()["id"] if connection.is_postgres else insert.lastrowid
            self.save_goal_owners(connection, goal_id, [user["username"], *coowners])
        self.redirect("/gerenciamento")

    def update_goal(self, user, goal_id):
        try:
            values = self.read_form()
            fields = self.parse_goal_fields(values)
            coowners = self.selected_coowners(values, user["username"])
        except (UnicodeDecodeError, ValueError) as error:
            self.error_page(str(error), user=user)
            return
        title, description, year, status, visibility, score = fields
        with database() as connection:
            goal = connection.execute(
                """
                SELECT goals.id, goals.owner FROM goals
                JOIN goal_owners ON goal_owners.goal_id = goals.id
                WHERE goals.id = ? AND goal_owners.username = ?
                """,
                (goal_id, user["username"]),
            ).fetchone()
            if not goal:
                self.error_page("Meta não encontrada.", HTTPStatus.NOT_FOUND, user)
                return
            try:
                other_coowners = list(dict.fromkeys([*coowners, goal["owner"]]))
                self.validate_coowners(
                    connection,
                    [name for name in other_coowners if name != user["username"]],
                    visibility,
                )
            except ValueError as error:
                self.error_page(str(error), user=user)
                return
            connection.execute(
                """
                UPDATE goals
                SET title = ?, description = ?, year = ?, status = ?, visibility = ?, score = ?
                WHERE id = ?
                """,
                (title, description, year, status, visibility, score, goal_id),
            )
            self.save_goal_owners(
                connection,
                goal_id,
                list(dict.fromkeys([user["username"], goal["owner"], *coowners])),
            )
        self.redirect("/gerenciamento")

    def advance_goal_status(self, user, goal_id):
        with database() as connection:
            goal = connection.execute(
                """
                SELECT goals.status FROM goals
                JOIN goal_owners ON goal_owners.goal_id = goals.id
                WHERE goals.id = ? AND goal_owners.username = ?
                """,
                (goal_id, user["username"]),
            ).fetchone()
            if not goal:
                self.error_page("Meta não encontrada.", HTTPStatus.NOT_FOUND, user)
                return
            if goal["status"] not in GOAL_STATUSES:
                self.error_page("O status atual da meta é inválido.", user=user)
                return
            current_index = GOAL_STATUSES.index(goal["status"])
            next_status = GOAL_STATUSES[(current_index + 1) % len(GOAL_STATUSES)]
            connection.execute(
                "UPDATE goals SET status = ? WHERE id = ?",
                (next_status, goal_id),
            )
        self.redirect("/gerenciamento")

    def delete_goal(self, user, goal_id):
        with database() as connection:
            goal = connection.execute(
                """
                SELECT goals.id FROM goals
                JOIN goal_owners ON goal_owners.goal_id = goals.id
                WHERE goals.id = ? AND goal_owners.username = ?
                """,
                (goal_id, user["username"]),
            ).fetchone()
            if not goal:
                self.error_page("Meta não encontrada.", HTTPStatus.NOT_FOUND, user)
                return
            step_ids = [
                row["id"]
                for row in connection.execute("SELECT id FROM steps WHERE goal_id = ?", (goal_id,))
            ]
            connection.execute("DELETE FROM likes WHERE target_type = 'goal' AND target_id = ?", (goal_id,))
            connection.execute("DELETE FROM comments WHERE target_type = 'goal' AND target_id = ?", (goal_id,))
            for step_id in step_ids:
                connection.execute(
                    "DELETE FROM likes WHERE target_type = 'step' AND target_id = ?",
                    (step_id,),
                )
                connection.execute(
                    "DELETE FROM comments WHERE target_type = 'step' AND target_id = ?",
                    (step_id,),
                )
            connection.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
        self.redirect("/gerenciamento")

    def create_step(self, user, goal_id):
        try:
            values = self.read_form()
        except (UnicodeDecodeError, ValueError) as error:
            self.error_page(str(error), user=user)
            return
        title = values.get("title", "").strip()
        status = values.get("status", "")
        if not title or status not in STEP_STATUSES:
            self.error_page("Informe o nome do step e selecione um status válido.", user=user)
            return
        with database() as connection:
            goal = connection.execute(
                """
                SELECT goals.id FROM goals
                JOIN goal_owners ON goal_owners.goal_id = goals.id
                WHERE goals.id = ? AND goal_owners.username = ?
                """,
                (goal_id, user["username"]),
            ).fetchone()
            if not goal:
                self.error_page("Meta não encontrada.", HTTPStatus.NOT_FOUND, user)
                return
            connection.execute(
                "INSERT INTO steps(goal_id, title, status) VALUES (?, ?, ?)",
                (goal_id, title, status),
            )
            self.refresh_goal_status(connection, goal_id)
        self.redirect("/gerenciamento")

    def update_step(self, user, step_id):
        try:
            values = self.read_form()
        except (UnicodeDecodeError, ValueError) as error:
            self.error_page(str(error), user=user)
            return
        title = values.get("title", "").strip()
        status = values.get("status", "")
        if not title or status not in STEP_STATUSES:
            self.error_page("Informe o nome do step e selecione um status válido.", user=user)
            return
        with database() as connection:
            step = connection.execute(
                """
                SELECT steps.id, steps.goal_id
                FROM steps
                JOIN goals ON goals.id = steps.goal_id
                JOIN goal_owners ON goal_owners.goal_id = goals.id
                WHERE steps.id = ? AND goal_owners.username = ?
                """,
                (step_id, user["username"]),
            ).fetchone()
            if not step:
                self.error_page("Step não encontrado.", HTTPStatus.NOT_FOUND, user)
                return
            connection.execute(
                "UPDATE steps SET title = ?, status = ? WHERE id = ?",
                (title, status, step_id),
            )
            self.refresh_goal_status(connection, step["goal_id"])
        self.redirect("/gerenciamento")

    def advance_step_status(self, user, step_id):
        with database() as connection:
            step = connection.execute(
                """
                SELECT steps.id, steps.goal_id, steps.status
                FROM steps
                JOIN goal_owners ON goal_owners.goal_id = steps.goal_id
                WHERE steps.id = ? AND goal_owners.username = ?
                """,
                (step_id, user["username"]),
            ).fetchone()
            if not step:
                self.error_page("Step não encontrado.", HTTPStatus.NOT_FOUND, user)
                return
            if step["status"] not in STEP_STATUSES:
                self.error_page("O status atual do step é inválido.", user=user)
                return
            current_index = STEP_STATUSES.index(step["status"])
            next_status = STEP_STATUSES[(current_index + 1) % len(STEP_STATUSES)]
            connection.execute(
                "UPDATE steps SET status = ? WHERE id = ?",
                (next_status, step_id),
            )
            self.refresh_goal_status(connection, step["goal_id"])
        self.redirect("/gerenciamento")

    def delete_step(self, user, step_id):
        with database() as connection:
            step = connection.execute(
                """
                SELECT steps.id, steps.goal_id
                FROM steps
                JOIN goals ON goals.id = steps.goal_id
                JOIN goal_owners ON goal_owners.goal_id = goals.id
                WHERE steps.id = ? AND goal_owners.username = ?
                """,
                (step_id, user["username"]),
            ).fetchone()
            if not step:
                self.error_page("Step não encontrado.", HTTPStatus.NOT_FOUND, user)
                return
            connection.execute(
                "DELETE FROM likes WHERE target_type = 'step' AND target_id = ?",
                (step_id,),
            )
            connection.execute(
                "DELETE FROM comments WHERE target_type = 'step' AND target_id = ?",
                (step_id,),
            )
            connection.execute("DELETE FROM steps WHERE id = ?", (step_id,))
            self.refresh_goal_status(connection, step["goal_id"])
        self.redirect("/gerenciamento")

    @staticmethod
    def refresh_goal_status(connection, goal_id):
        steps = connection.execute(
            "SELECT status FROM steps WHERE goal_id = ?",
            (goal_id,),
        ).fetchall()
        if steps and all(step["status"] == "Feito" for step in steps):
            connection.execute("UPDATE goals SET status = 'Realizado' WHERE id = ?", (goal_id,))

    @staticmethod
    def options(values, selected):
        return "".join(
            f'<option value="{esc(value)}" {"selected" if value == selected else ""}>{esc(value)}</option>'
            for value in values
        )

    def management_page(self, user):
        with database() as connection:
            goals = connection.execute(
                """
                SELECT goals.* FROM goals
                JOIN goal_owners ON goal_owners.goal_id = goals.id
                WHERE goal_owners.username = ?
                ORDER BY goals.year DESC, lower(goals.title)
                """,
                (user["username"],),
            ).fetchall()
            cards = [
                self.management_goal_card(
                    connection,
                    goal,
                    self.coowner_choices(
                        connection,
                        user["username"],
                        [
                            row["username"]
                            for row in connection.execute(
                                "SELECT username FROM goal_owners WHERE goal_id = ? AND username != ?",
                                (goal["id"], user["username"]),
                            )
                        ],
                        goal["owner"],
                    ),
                )
                for goal in goals
            ]
            create_coowner_choices = self.coowner_choices(connection, user["username"])
        content = f"""
        <section class="page-heading">
          <p class="eyebrow">Seu planejamento</p>
          <h1>Gerenciamento</h1>
          <p class="muted">Organize metas e acompanhe cada passo da sua ofensiva.</p>
        </section>
        <details class="create-goal">
          <summary class="button-link">Criar nova meta</summary>
          <form method="post" action="/metas/criar" class="card goal-form">
            <label class="goal-title">Título<input name="title" required maxlength="200"></label>
            <label class="goal-description">Descrição<textarea name="description" rows="3" maxlength="2000"></textarea></label>
            <label>Ano<input name="year" type="number" min="1" max="9999" value="{date.today().year}" required></label>
            <label>Pontuação<input name="score" type="number" value="0" required></label>
            <label>Visibilidade<select name="visibility">{self.options(VISIBILITIES, "privada")}</select></label>
            <fieldset class="coowner-fieldset"><legend>Compartilhar com</legend><p class="muted">Disponível somente para metas públicas.</p>{create_coowner_choices}</fieldset>
            <label>Status<select name="status">{self.options(GOAL_STATUSES, GOAL_STATUSES[0])}</select></label>
            <button type="submit">Criar meta</button>
          </form>
        </details>
        <div class="goal-grid">{''.join(cards) if cards else '<div class="empty-state"><h2>Você ainda não tem metas</h2><p>Crie sua primeira meta para começar a acompanhar seu progresso.</p></div>'}</div>
        """
        self.send_html(page("Gerenciamento", content, user))

    def management_goal_card(self, connection, goal, coowner_choices):
        steps = connection.execute(
            "SELECT * FROM steps WHERE goal_id = ? ORDER BY id",
            (goal["id"],),
        ).fetchall()
        step_markup = []
        for step in steps:
            step_markup.append(
                f"""
                <li class="step-row">
                  <div class="step-content">
                    <details class="step-edit">
                      <summary class="step-summary" aria-label="Editar step: {esc(step["title"])}" title="Clique no step para editar">
                        <strong>{esc(step["title"])}</strong>
                      </summary>
                      <form method="post" action="/steps/{step["id"]}/editar" class="step-form">
                        <label>Step<input name="title" value="{esc(step["title"])}" required maxlength="200"></label>
                        <label>Status<select name="status">{self.options(STEP_STATUSES, step["status"])}</select></label>
                        <button type="submit">Salvar</button>
                      </form>
                    </details>
                    <form method="post" action="/steps/{step["id"]}/status" class="step-status-form">
                      <button type="submit" class="status-cycle-button"
                        aria-label="Status do step {esc(step["title"])}: {esc(step["status"])}. Avançar para {esc(STEP_STATUSES[(STEP_STATUSES.index(step["status"]) + 1) % len(STEP_STATUSES)])}"
                        title="Clique para avançar o status">{esc(step["status"])}</button>
                    </form>
                  </div>
                  <div class="step-actions">
                    <form method="post" action="/steps/{step["id"]}/excluir">
                      <button type="submit" class="icon-delete" aria-label="Excluir step: {esc(step["title"])}" title="Excluir step" onclick="return confirm('Excluir este step?')">×</button>
                    </form>
                  </div>
                </li>
                """
            )
        return f"""
        <article class="card goal-card">
          <div class="goal-card-header">
            <details class="goal-edit">
              <summary class="goal-summary" aria-label="Editar meta: {esc(goal["title"])}" title="Clique na meta para editar">
                <div class="goal-copy">
                  <h2>{esc(goal["title"])}</h2>
                  <p>{esc(goal["description"]) or "Sem descrição."}</p>
                </div>
                <div class="goal-metadata">
                  <span><strong>Ano</strong>{esc(goal["year"])}</span>
                  <span><strong>Pontuação</strong>{esc(goal["score"])}</span>
                  <span><strong>Visibilidade</strong>{esc(goal["visibility"])}</span>
                </div>
              </summary>
              <form method="post" action="/metas/{goal["id"]}/editar" class="goal-form edit-goal-form">
                <label class="goal-title">Título<input name="title" value="{esc(goal["title"])}" required maxlength="200"></label>
                <label class="goal-description">Descrição<textarea name="description" rows="3" maxlength="2000">{esc(goal["description"])}</textarea></label>
                <label>Ano<input name="year" type="number" min="1" max="9999" value="{esc(goal["year"])}" required></label>
                <label>Pontuação<input name="score" type="number" value="{esc(goal["score"])}" required></label>
                <label>Visibilidade<select name="visibility">{self.options(VISIBILITIES, goal["visibility"])}</select></label>
                <fieldset class="coowner-fieldset"><legend>Compartilhar com</legend><p class="muted">Disponível somente para metas públicas. Co-proprietários podem editar e excluir esta meta.</p>{coowner_choices}</fieldset>
                <label>Status<select name="status">{self.options(GOAL_STATUSES, goal["status"])}</select></label>
                <button type="submit">Salvar</button>
              </form>
            </details>
            <div class="goal-actions">
              <form method="post" action="/metas/{goal["id"]}/status">
                <button type="submit" class="status-cycle-button"
                  aria-label="Status da meta {esc(goal["title"])}: {esc(goal["status"])}. Avançar para {esc(GOAL_STATUSES[(GOAL_STATUSES.index(goal["status"]) + 1) % len(GOAL_STATUSES)])}"
                  title="Clique para alternar o status">{esc(goal["status"])}</button>
              </form>
              <form method="post" action="/metas/{goal["id"]}/excluir">
                <button type="submit" class="icon-delete" aria-label="Excluir meta: {esc(goal["title"])}" title="Excluir meta" onclick="return confirm('Excluir esta meta e seus steps?')">×</button>
              </form>
            </div>
          </div>
          <section class="offensive">
            <h3>Ofensiva</h3>
            <ul class="step-list">{''.join(step_markup) if step_markup else '<li class="muted step-empty">Nenhum step adicionado.</li>'}</ul>
            <details class="add-step">
              <summary class="quiet-button">Adicionar step</summary>
              <form method="post" action="/metas/{goal["id"]}/steps/criar" class="step-form">
                <label>Step<input name="title" placeholder="Nome do step" required maxlength="200"></label>
                <label>Status<select name="status">{self.options(STEP_STATUSES, STEP_STATUSES[0])}</select></label>
                <button type="submit">Adicionar</button>
              </form>
            </details>
          </section>
        </article>
        """

    def can_view_target(self, connection, target_type, target_id, username):
        if target_type == "goal":
            row = connection.execute(
                """
                SELECT goals.visibility,
                       EXISTS (
                           SELECT 1 FROM goal_owners
                           WHERE goal_owners.goal_id = goals.id
                             AND goal_owners.username = ?
                       ) AS is_owner
                FROM goals WHERE goals.id = ?
                """,
                (username, target_id),
            ).fetchone()
        elif target_type == "step":
            row = connection.execute(
                """
                SELECT goals.visibility,
                       EXISTS (
                           SELECT 1 FROM goal_owners
                           WHERE goal_owners.goal_id = goals.id
                             AND goal_owners.username = ?
                       ) AS is_owner
                FROM steps JOIN goals ON goals.id = steps.goal_id
                WHERE steps.id = ?
                """,
                (username, target_id),
            ).fetchone()
        else:
            return False
        return bool(row and (row["is_owner"] or row["visibility"] == "pública"))

    def visualization_page(self, user):
        with database() as connection:
            goals = connection.execute(
                """
                SELECT goals.*, users.avatar
                FROM goals JOIN users ON users.username = goals.owner
                WHERE goals.visibility = 'pública'
                   OR EXISTS (
                       SELECT 1 FROM goal_owners
                       WHERE goal_owners.goal_id = goals.id
                         AND goal_owners.username = ?
                   )
                ORDER BY goals.year DESC, lower(goals.owner), lower(goals.title)
                """,
                (user["username"],),
            ).fetchall()
            by_year = {}
            for goal in goals:
                by_year.setdefault(goal["year"], {}).setdefault(goal["owner"], []).append(goal)
            year_groups = []
            for year in sorted(by_year, reverse=True):
                owners = []
                for owner in sorted(by_year[year], key=str.casefold):
                    owner_goals = by_year[year][owner]
                    avatar = esc(owner_goals[0]["avatar"])
                    cards = "".join(
                        self.visualization_goal_card(
                            connection,
                            goal,
                            user,
                            [
                                row["username"]
                                for row in connection.execute(
                                    "SELECT username FROM goal_owners WHERE goal_id = ? ORDER BY lower(username)",
                                    (goal["id"],),
                                )
                            ],
                        )
                        for goal in owner_goals
                    )
                    owners.append(
                        f'<section class="owner-group"><h3 class="owner-heading">'
                        f'<img src="/static/avatars/{avatar}" alt=""><span>{esc(owner)}</span>'
                        f'</h3>{cards}</section>'
                    )
                year_groups.append(f'<section class="year-group"><h2>{esc(year)}</h2>{"".join(owners)}</section>')
        content = f"""
        <section class="page-heading"><p class="eyebrow">Metas compartilhadas</p><h1>Visualização</h1><p class="muted">Acompanhe suas metas e as metas públicas da comunidade.</p></section>
        {''.join(year_groups) if year_groups else '<div class="empty-state"><h2>Nenhuma meta para exibir</h2><p>As suas metas e as metas públicas aparecerão aqui.</p></div>'}
        """
        self.send_html(page("Visualização", content, user))

    def visualization_goal_card(self, connection, goal, user, owners):
        steps = connection.execute(
            "SELECT * FROM steps WHERE goal_id = ? ORDER BY id",
            (goal["id"],),
        ).fetchall()
        return f"""
        <article class="card shared-goal">
          <div class="shared-goal-layout">
            <div class="shared-goal-content">
              <div class="shared-goal-heading">
                <div><h4>{esc(goal["title"])}</h4><p>{esc(goal["description"])}</p></div>
                {self.status_icon(goal["status"])}
              </div>
              <p class="score-line">{esc(goal["score"])} pontos</p>
              <p class="shared-owners"><strong>Responsáveis:</strong> {esc(", ".join(owners))}</p>
              <section class="offensive">
                <details class="shared-offensive">
                  <summary><h5>Ofensiva</h5></summary>
                  <ul class="shared-steps">
                    {''.join(self.visualization_step(connection, step, user) for step in steps) if steps else '<li class="muted">Nenhum step.</li>'}
                  </ul>
                </details>
              </section>
            </div>
            <aside class="shared-goal-actions" aria-label="Interações com a meta">
              {self.interaction_markup(connection, "goal", goal["id"], user)}
            </aside>
          </div>
        </article>
        """

    def visualization_step(self, connection, step, user):
        return f"""
        <li class="shared-step">
          <div class="shared-step-layout">
            <div class="shared-step-content">
              <div class="shared-step-heading"><strong>{esc(step["title"])}</strong>{self.status_icon(step["status"])}</div>
            </div>
            <aside class="shared-step-actions" aria-label="Interações com o step">
              {self.interaction_markup(connection, "step", step["id"], user)}
            </aside>
          </div>
        </li>
        """

    @staticmethod
    def status_icon(status):
        icon, state = {
            "Realizado": ("✓", "complete"),
            "Feito": ("✓", "complete"),
            "Em andamento": ("◐", "progress"),
            "Não realizado": ("○", "pending"),
            "Não iniciado": ("○", "pending"),
        }.get(status, ("•", "pending"))
        return (
            f'<span class="status-icon status-{state}" role="img" '
            f'aria-label="{esc(status)}" title="{esc(status)}">{icon}</span>'
        )

    def interaction_markup(self, connection, target_type, target_id, user):
        reactions = connection.execute(
            """
            SELECT reaction, username FROM likes
            WHERE target_type = ? AND target_id = ?
            ORDER BY lower(username)
            """,
            (target_type, target_id),
        ).fetchall()
        users_by_reaction = {reaction: [] for reaction in REACTIONS}
        for reaction in reactions:
            if reaction["reaction"] in users_by_reaction:
                users_by_reaction[reaction["reaction"]].append(reaction["username"])
        selected = connection.execute(
            """
            SELECT reaction FROM likes
            WHERE username = ? AND target_type = ? AND target_id = ?
            """,
            (user["username"], target_type, target_id),
        ).fetchone()
        buttons = []
        for reaction in REACTIONS:
            reacting_users = users_by_reaction[reaction]
            user_list = ", ".join(reacting_users)
            tooltip = f"{reaction}: {user_list}" if reacting_users else reaction
            accessible_label = (
                f"Curtir com {reaction}; {len(reacting_users)} reações"
                + (f". Usuários: {user_list}" if user_list else "")
            )
            buttons.append(
                f'<button type="submit" name="reaction" value="{esc(reaction)}" '
                f'class="emoji-button {"selected" if selected and selected["reaction"] == reaction else ""}" '
                f'aria-label="{esc(accessible_label)}" title="{esc(tooltip)}">'
                f'{esc(reaction)} <span>{len(reacting_users)}</span></button>'
            )
        reaction_buttons = "".join(buttons)
        comments = connection.execute(
            """
            SELECT username, text, created_at
            FROM comments WHERE target_type = ? AND target_id = ?
            ORDER BY id
            """,
            (target_type, target_id),
        ).fetchall()
        comment_markup = "".join(
            f'<li><strong>{esc(comment["username"])}</strong><span>{esc(comment["text"])}</span><time>{esc(comment["created_at"])}</time></li>'
            for comment in comments
        )
        return f"""
        <div class="interactions">
          <div class="interaction-actions">
            <form method="post" action="/interacao/{target_type}/{target_id}/likear" class="reaction-form">{reaction_buttons}</form>
            <details class="comment-toggle">
              <summary class="quiet-button">Comentar</summary>
              <form method="post" action="/interacao/{target_type}/{target_id}/comentar" class="comment-form">
                <label class="sr-only" for="comment-{target_type}-{target_id}">Adicionar comentário</label>
                <input id="comment-{target_type}-{target_id}" name="text" maxlength="500" placeholder="Escreva um comentário..." required>
                <button type="submit">Enviar</button>
              </form>
            </details>
          </div>
          <ul class="comments">{comment_markup}</ul>
        </div>
        """

    def interact(self, user, target_type, target_id, action):
        if target_id is None or action not in ("likear", "comentar"):
            self.redirect("/visualizacao")
            return
        try:
            values = self.read_form()
        except (UnicodeDecodeError, ValueError) as error:
            self.error_page(str(error), user=user)
            return
        with database() as connection:
            if not self.can_view_target(connection, target_type, target_id, user["username"]):
                self.error_page("O conteúdo solicitado não está disponível.", HTTPStatus.NOT_FOUND, user)
                return
            if action == "likear":
                reaction = values.get("reaction", "")
                if reaction not in REACTIONS:
                    self.error_page("Selecione uma reação válida.", user=user)
                    return
                existing = connection.execute(
                    """
                    SELECT id, reaction FROM likes
                    WHERE username = ? AND target_type = ? AND target_id = ?
                    """,
                    (user["username"], target_type, target_id),
                ).fetchone()
                if existing and existing["reaction"] == reaction:
                    connection.execute("DELETE FROM likes WHERE id = ?", (existing["id"],))
                elif existing:
                    connection.execute("UPDATE likes SET reaction = ? WHERE id = ?", (reaction, existing["id"]))
                else:
                    connection.execute(
                        "INSERT INTO likes(username, target_type, target_id, reaction) VALUES (?, ?, ?, ?)",
                        (user["username"], target_type, target_id, reaction),
                    )
            else:
                text = values.get("text", "").strip()
                if not text or len(text) > 500:
                    self.error_page("O comentário deve ter entre 1 e 500 caracteres.", user=user)
                    return
                connection.execute(
                    """
                    INSERT INTO comments(username, target_type, target_id, text)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user["username"], target_type, target_id, text),
                )
        self.redirect("/visualizacao")

    def results_page(self, user):
        current_year = date.today().year
        with database() as connection:
            owner_query = (
                """
                SELECT string_agg(username, ', ' ORDER BY lower(username))
                FROM goal_owners
                WHERE goal_owners.goal_id = goals.id
                """
                if connection.is_postgres
                else """
                    SELECT group_concat(username, ', ')
                    FROM (
                        SELECT username FROM goal_owners
                        WHERE goal_owners.goal_id = goals.id
                        ORDER BY lower(username)
                    )
                """
            )
            achieved = connection.execute(
                f"""
                SELECT ({owner_query}) AS owner,
                       goals.title, goals.year, goals.score
                FROM goals
                WHERE goals.status = 'Realizado'
                  AND (
                      goals.visibility = 'pública'
                      OR EXISTS (
                          SELECT 1 FROM goal_owners
                          WHERE goal_owners.goal_id = goals.id
                            AND goal_owners.username = ?
                      )
                  )
                ORDER BY goals.year DESC, lower(goals.owner), lower(goals.title)
                """,
                (user["username"],),
            ).fetchall()
            goal_rows = "".join(
                f'<li><span class="achieved-title">{esc(goal["title"])}</span><span>{esc(goal["owner"])}</span><span>{esc(goal["year"])}</span><strong>{esc(goal["score"])} pts</strong></li>'
                for goal in achieved
            )
            visible_years = {
                row["year"]
                for row in connection.execute(
                    """
                    SELECT DISTINCT goals.year FROM goals
                    JOIN goal_owners ON goal_owners.goal_id = goals.id
                    WHERE goals.status = 'Realizado'
                      AND (goal_owners.username = ? OR goals.visibility = 'pública')
                    """,
                    (user["username"],),
                )
            }
            years = sorted(visible_years | {current_year}, reverse=True)
            rankings = []
            for year in years:
                rows = connection.execute(
                    """
                    SELECT goal_owners.username AS owner, COUNT(*) AS goal_count,
                           COALESCE(SUM(goals.score), 0) AS points
                    FROM goals
                    JOIN goal_owners ON goal_owners.goal_id = goals.id
                    WHERE goals.status = 'Realizado' AND goals.year = ?
                      AND (goal_owners.username = ? OR goals.visibility = 'pública')
                    GROUP BY goal_owners.username
                    ORDER BY goal_count DESC, points DESC, lower(goal_owners.username)
                    """,
                    (year, user["username"]),
                ).fetchall()
                people = "".join(
                    f'<li><span class="rank-number">{position:02d}</span><strong>{esc(row["owner"])}</strong><span>{row["goal_count"]} metas</span><span>{row["points"]} pontos</span></li>'
                    for position, row in enumerate(rows, start=1)
                )
                rankings.append(
                    f'<article class="card ranking {"current-year" if year == current_year else ""}"><h3>{year}{" · Ano atual" if year == current_year else ""}</h3><ol>{people or "<li class=muted>Sem metas realizadas neste ano.</li>"}</ol></article>'
                )
        content = f"""
        <section class="page-heading"><p class="eyebrow">Conquistas</p><h1>Resultados</h1><p class="muted">Metas realizadas e pontuação por ano.</p></section>
        <section class="card results-list"><h2>Metas conquistadas</h2><ul>{goal_rows or '<li class="muted">Nenhuma meta realizada ainda.</li>'}</ul></section>
        <section><h2>Ranking por ano</h2><div class="ranking-grid">{''.join(rankings)}</div></section>
        """
        self.send_html(page("Resultados", content, user))

    def good_goals_page(self, user):
        content = """
        <section class="page-heading"><p class="eyebrow">Orientação</p><h1>Boas metas</h1><p class="muted">Transforme intenções em objetivos claros e realizáveis.</p></section>
        <article class="card prose">
          <p>Uma boa meta é <strong>quantitativa</strong>: ela define o que será medido e qual resultado você pretende alcançar. Assim, ao final do período, é possível saber claramente se a meta foi concluída.</p>
          <p>Defina também um <strong>prazo</strong>. Neste site, cada meta é associada a um ano, que determina quando você pretende concluí-la.</p>
          <h2>Exemplos ruins</h2>
          <ul><li>“Melhorar minha saúde.”</li><li>“Ler mais livros.”</li><li>“Economizar dinheiro.”</li><li>“Aprender um idioma.”</li></ul>
          <h2>Exemplos bons</h2>
          <ul><li>“Ler 12 livros até o fim de 2027.”</li><li>“Economizar R$ 6.000 até dezembro de 2027.”</li><li>“Fazer exercícios 3 vezes por semana durante 40 semanas de 2027.”</li><li>“Concluir um curso de idioma com 80 horas de estudo até o fim de 2027.”</li></ul>
        </article>
        """
        self.send_html(page("Boas metas", content, user))


def main():
    initialize_database()
    server = http.server.ThreadingHTTPServer((HOST, PORT), GoalTrackerHandler)
    print(f"Goal Tracker disponível em http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
