import os
import sqlite3

from app import DATABASE_FILE, database, initialize_database


TABLES = {
    "users": (("username", "age", "avatar"), ("username",)),
    "sessions": (("token", "username"), ("token",)),
    "pending_profiles": (("token", "username"), ("token",)),
    "goals": (
        ("id", "owner", "title", "description", "year", "status", "visibility", "score"),
        ("id",),
    ),
    "goal_owners": (("goal_id", "username"), ("goal_id", "username")),
    "steps": (("id", "goal_id", "title", "status"), ("id",)),
    "likes": (("id", "username", "target_type", "target_id", "reaction"), ("id",)),
    "comments": (
        ("id", "username", "target_type", "target_id", "text", "created_at"),
        ("id",),
    ),
}


def migrate():
    if not os.environ.get("DATABASE_URL"):
        raise RuntimeError("Set DATABASE_URL to the Supabase PostgreSQL connection string.")
    if not DATABASE_FILE.is_file():
        raise FileNotFoundError(f"SQLite database not found: {DATABASE_FILE}")

    source = sqlite3.connect(f"file:{DATABASE_FILE}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    try:
        rows_by_table = {
            table: source.execute(f"SELECT * FROM {table}").fetchall()
            for table in TABLES
        }
    finally:
        source.close()

    initialize_database()
    with database() as destination:
        for table, rows in rows_by_table.items():
            columns, keys = TABLES[table]
            placeholders = ", ".join("?" for _ in columns)
            key_columns = ", ".join(keys)
            updates = [column for column in columns if column not in keys]
            if updates:
                action = "DO UPDATE SET " + ", ".join(
                    f"{column} = EXCLUDED.{column}" for column in updates
                )
            else:
                action = "DO NOTHING"
            statement = (
                f"INSERT INTO {table} ({', '.join(columns)}) "
                f"VALUES ({placeholders}) "
                f"ON CONFLICT ({key_columns}) {action}"
            )
            values = [tuple(row[column] for column in columns) for row in rows]
            if values:
                destination.executemany(statement, values)

        for table in ("goals", "steps", "likes", "comments"):
            destination.execute(
                f"""
                SELECT setval(
                    pg_get_serial_sequence('{table}', 'id'),
                    COALESCE(MAX(id), 1),
                    MAX(id) IS NOT NULL
                )
                FROM {table}
                """
            )

    counts = ", ".join(f"{table}: {len(rows)}" for table, rows in rows_by_table.items())
    print(f"SQLite data migrated to Supabase ({counts}).")


if __name__ == "__main__":
    migrate()
