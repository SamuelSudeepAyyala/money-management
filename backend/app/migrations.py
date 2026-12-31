from sqlalchemy import Engine, inspect, text


def run_startup_migrations(engine: Engine) -> None:
    """Add columns that create_all cannot add to tables that already exist.

    Keep in step with backend/migrations. This runs before the API serves requests, so a
    deploy never queries a column that the database does not have yet.
    """
    columns = {column["name"] for column in inspect(engine).get_columns("recurring_bills")}
    if "schedule_anchor" in columns:
        return
    # SQLite has no ADD COLUMN IF NOT EXISTS; Postgres needs it in case two instances start together.
    guard = "IF NOT EXISTS " if engine.dialect.name == "postgresql" else ""
    with engine.begin() as connection:
        connection.execute(text(f"ALTER TABLE recurring_bills ADD COLUMN {guard}schedule_anchor TEXT"))
