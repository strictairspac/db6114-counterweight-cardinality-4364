from sqlalchemy import JSON, BigInteger, Column, Integer, String, Table
from .base import metadata


cases = Table(
    "cases",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(48), unique=True, nullable=False),
    Column("title", String(120), nullable=False),
    Column("description", String(420), nullable=False),
    # Null once the original volume expires and is purged. The calibration
    # and inspection records are then gone for good; no copy is kept.
    Column("payload", JSON(none_as_null=True), nullable=True),
    Column("created_by", String(48), nullable=False),
    # When the original volume reaches end of retention.
    Column("expires_at", BigInteger, nullable=True),
    # Set in the same transaction that erases the payload. Also marks the
    # tombstone that refuses new re-inspection orders.
    Column("purged_at", BigInteger, nullable=True),
)
