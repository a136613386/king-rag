from __future__ import annotations

from pathlib import Path
import sys
from urllib.parse import parse_qsl, unquote, urlparse

import pymysql

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from app.auth.service import initialize_auth
from app.core.config import get_settings
from app.db.session import reset_database_state


INIT_SQL_DIR = ROOT_DIR / "database" / "init"


def parse_mysql_url(url: str) -> dict[str, object]:
    parsed = urlparse(url)
    if parsed.scheme not in {"mysql+pymysql", "mysql"}:
        raise ValueError(f"Unsupported MySQL URL scheme: {parsed.scheme}")

    return {
        "host": parsed.hostname or "localhost",
        "port": parsed.port or 3306,
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
        "database": parsed.path.lstrip("/"),
        "charset": dict(parse_qsl(parsed.query)).get("charset", "utf8mb4"),
    }


def split_sql_statements(sql: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    in_single_quote = False
    previous = ""

    for char in sql:
        if char == "'" and previous != "\\":
            in_single_quote = not in_single_quote
        if char == ";" and not in_single_quote:
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
        else:
            current.append(char)
        previous = char

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def execute_sql_file(connection, path: Path) -> int:
    sql = path.read_text(encoding="utf-8")
    statements = split_sql_statements(sql)
    with connection.cursor() as cursor:
        for statement in statements:
            cursor.execute(statement)
    connection.commit()
    return len(statements)


def main() -> None:
    settings = get_settings()
    mysql_url = settings.database_url or settings.mysql_url
    if not mysql_url:
        raise RuntimeError("DATABASE_URL or MYSQL_URL is required")

    config = parse_mysql_url(mysql_url)
    database = str(config["database"])
    if not database:
        raise RuntimeError("Database name is required in DATABASE_URL or MYSQL_URL")

    print(f"Connecting MySQL: {config['host']}:{config['port']} as {config['user']}")
    server_connection = pymysql.connect(
        host=str(config["host"]),
        port=int(config["port"]),
        user=str(config["user"]),
        password=str(config["password"]),
        charset=str(config["charset"]),
        autocommit=True,
    )
    try:
        with server_connection.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{database}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        print(f"Database ready: {database}")
    finally:
        server_connection.close()

    db_connection = pymysql.connect(
        host=str(config["host"]),
        port=int(config["port"]),
        user=str(config["user"]),
        password=str(config["password"]),
        database=database,
        charset=str(config["charset"]),
        autocommit=False,
    )
    try:
        for path in sorted(INIT_SQL_DIR.glob("*.sql")):
            count = execute_sql_file(db_connection, path)
            print(f"Executed {path.relative_to(ROOT_DIR)} ({count} statements)")
    finally:
        db_connection.close()

    reset_database_state()
    initialize_auth(settings)
    print(
        "Auth initialized: "
        f"tenant={settings.initial_admin_tenant_id}, "
        f"admin={settings.initial_admin_username}"
    )


if __name__ == "__main__":
    main()
