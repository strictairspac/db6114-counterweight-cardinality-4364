from time import time
from uuid import uuid4

from sqlalchemy import insert, select, update
from fastapi import HTTPException

from src.config.resources import engine
from src.config.settings import RETENTION_SECONDS
from src.domain import scenario
from src.models.cases import cases
from src.services.audit import record


def create(db, data, actor):
    validator = getattr(scenario, "validate", None)
    if validator is not None:
        try:
            validator(data.payload)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    now = int(time())
    change = db.execute(insert(cases).values(
        **data.model_dump(),
        code=f"CASE-{uuid4().hex[:12].upper()}",
        created_by=actor,
        expires_at=now + RETENTION_SECONDS,
    ))
    case_id = change.inserted_primary_key[0]
    record(db, "create_case", actor, "case", case_id)
    return get(db, case_id)


def get(db, case_id, lock=False):
    statement = select(cases).where(cases.c.id == case_id)
    if lock:
        statement = statement.with_for_update()
    entry = db.execute(statement).mappings().first()
    if entry is None:
        raise HTTPException(404, "资料不存在")
    return dict(entry)


def list_entries(db):
    return [dict(row) for row in db.execute(select(cases).order_by(cases.c.id.desc()).limit(100)).mappings()]


def is_purged(entry):
    return entry.get("purged_at") is not None or entry.get("payload") is None


def due_ids(db, now):
    statement = select(cases.c.id).where(
        cases.c.payload.is_not(None),
        cases.c.expires_at.is_not(None),
        cases.c.expires_at <= now,
    ).order_by(cases.c.id)
    return [row[0] for row in db.execute(statement)]


def purge_due(actor="librarian"):
    """Erase every expired source volume, one case per transaction.

    Each case is committed on its own so an interrupted sweep can be re-run:
    already purged volumes stay tombstones and are skipped, remaining ones are
    retried. Nothing here reads the run queue, so cleanup never waits for it.
    """
    with engine.connect() as db:
        pending = due_ids(db, int(time()))
    purged, skipped = [], []
    for case_id in pending:
        with engine.begin() as db:
            entry = db.execute(
                select(cases).where(cases.c.id == case_id).with_for_update()
            ).mappings().first()
            if entry is None or entry["payload"] is None:
                skipped.append(case_id)
                continue
            if entry["expires_at"] is None or entry["expires_at"] > int(time()):
                skipped.append(case_id)
                continue
            db.execute(update(cases).where(cases.c.id == case_id).values(
                payload=None, purged_at=int(time()),
            ))
            record(db, "purge_case", actor, "case", case_id)
        purged.append(case_id)
    return {"purged": purged, "skipped": skipped, "now": int(time())}
