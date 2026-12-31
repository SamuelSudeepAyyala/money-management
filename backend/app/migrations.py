from sqlalchemy import Engine, inspect, text


# Table, column, type on Postgres, type on SQLite.
COLUMNS = [
    ("recurring_bills", "schedule_anchor", "TEXT", "TEXT"),
    ("bank_connections", "refresh_started_at", "TIMESTAMPTZ", "DATETIME"),
    ("bank_connections", "refresh_available_at", "TIMESTAMPTZ", "DATETIME"),
    ("bank_connections", "refresh_error", "VARCHAR(64)", "VARCHAR(64)"),
    ("bank_accounts", "available", "TEXT", "TEXT"),
    ("bank_accounts", "balance_at", "TIMESTAMPTZ", "DATETIME"),
]


def run_startup_migrations(engine: Engine) -> None:
    """Add columns that create_all cannot add to tables that already exist.

    Keep in step with backend/migrations. This runs before the API serves requests, so a
    deploy never queries a column that the database does not have yet.
    """
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    existing = {table: {column["name"] for column in inspector.get_columns(table)} for table in {item[0] for item in COLUMNS} & tables}
    missing = [item for item in COLUMNS if item[0] in existing and item[1] not in existing[item[0]]]
    if not missing:
        return
    is_postgres = engine.dialect.name == "postgresql"
    # SQLite has no ADD COLUMN IF NOT EXISTS; Postgres needs it in case two instances start together.
    guard = "IF NOT EXISTS " if is_postgres else ""
    with engine.begin() as connection:
        for table, column, postgres_type, sqlite_type in missing:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {guard}{column} {postgres_type if is_postgres else sqlite_type}"))
