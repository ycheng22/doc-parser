"""The connection pool and migrations: numbered .sql files applied in order, once, under an advisory lock so the api
and the worker can both start at the same time."""

from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from docparser.service.settings import get_settings

MIGRATIONS = Path(__file__).parent / "migrations"
LOCK_ID = 640_601  # any constant; one per application
_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            get_settings().database_url,
            min_size=1,
            max_size=8,
            kwargs={"row_factory": dict_row, "autocommit": True},
            open=True,
        )
    return _pool


def migrate() -> list[str]:
    """Apply what is new; returns the names applied."""
    applied: list[str] = []
    with pool().connection() as conn:
        conn.execute("select pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            conn.execute(
                "create table if not exists schema_migrations (name text primary key, at timestamptz default now())"
            )
            done = {row["name"] for row in conn.execute("select name from schema_migrations")}
            for path in sorted(MIGRATIONS.glob("*.sql")):
                if path.name in done:
                    continue
                with conn.transaction():
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute("insert into schema_migrations (name) values (%s)", (path.name,))
                applied.append(path.name)
        finally:
            conn.execute("select pg_advisory_unlock(%s)", (LOCK_ID,))
    return applied
