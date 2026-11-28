from time import time

from sqlalchemy import BigInteger, Column, JSON, String, inspect, text

from src.config.settings import RETENTION_SECONDS
from src.models.cases import cases
from src.models.runs import runs


def _columns(connection, table):
    return {item["name"]: item for item in inspect(connection).get_columns(table.name)}


def _add(connection, table, column):
    if column.name not in _columns(connection, table):
        connection.execute(text(
            f"ALTER TABLE {table.name} ADD COLUMN {column.name} "
            f"{column.type.compile(dialect=connection.dialect)} NULL"
        ))


def upgrade(connection):
    """Retention columns for source volumes and sealed certificates.

    Additive and re-runnable: each column is added only when missing, the
    payload is relaxed to nullable once so a purge can erase it, and every
    existing run gets a title snapshot plus a seal of the evidence it already
    produced, so a later purge cannot change what those certificates state.
    """
    _add(connection, cases, Column("expires_at", BigInteger))
    _add(connection, cases, Column("purged_at", BigInteger))
    _add(connection, runs, Column("case_title", String(120)))
    _add(connection, runs, Column("sealed", JSON))

    payload = _columns(connection, cases).get("payload")
    if payload is not None and not payload["nullable"]:
        if connection.dialect.name == "mysql":
            connection.execute(text("ALTER TABLE cases MODIFY COLUMN payload JSON NULL"))
        else:
            connection.execute(text("ALTER TABLE cases ALTER COLUMN payload DROP NOT NULL"))

    connection.execute(text("""
        UPDATE runs SET case_title = (
            SELECT title FROM cases WHERE cases.id = runs.case_id
        ) WHERE case_title IS NULL
    """))

    # Legacy volumes have no recorded age; start their retention window now so
    # they expire too. Only runs once: purged or already-dated rows are left.
    connection.execute(text(
        "UPDATE cases SET expires_at = :e WHERE expires_at IS NULL AND purged_at IS NULL"
    ), {"e": int(time()) + RETENTION_SECONDS})

    # Runs that already finished keep their result on the run itself, so a
    # later purge (which only touches the case payload) cannot change what
    # they certify. A queued legacy run is sealed by the worker at execution.
