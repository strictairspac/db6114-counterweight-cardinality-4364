from time import time

from fastapi import HTTPException
from sqlalchemy import insert, select

from src.constants.job_state import JobState
from src.domain import scenario
from src.models.runs import runs
from src.utils.serial import content_digest
from . import audit
from . import cases as case_service


def query():
    # The certificate lives on the run itself, so a purged source volume
    # never breaks the execution list, evidence, or export.
    return select(runs)


def get(db, run_id):
    run = db.execute(query().where(runs.c.id == run_id)).mappings().first()
    if run is None:
        raise HTTPException(404, "执行批次不存在")
    return dict(run)


def list_entries(db):
    return [dict(row) for row in db.execute(query().order_by(runs.c.id.desc()).limit(100)).mappings()]


def enqueue(db, case_id, parameter, actor):
    if parameter > scenario.CONFIG["max_parameter"]:
        raise HTTPException(422, f"参数不能超过 {scenario.CONFIG['max_parameter']}")
    # Race with the cleanup sweep on the case row lock. If acceptance wins,
    # the certificate computed from the still-present source volume is
    # committed before cleanup can erase it; if cleanup won, the payload is
    # gone and the new order is refused. Either way an accepted order keeps
    # certification identical to when the volume was still in the library.
    entry = case_service.get(db, case_id, lock=True)
    if case_service.is_purged(entry):
        raise HTTPException(409, "原卷已清理，不再受理新的复检单")
    try:
        sealed = scenario.run(entry["payload"], parameter, db)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    change = db.execute(insert(runs).values(
        case_id=entry["id"],
        case_title=entry["title"],
        status=JobState.QUEUED,
        parameter=parameter,
        actor=actor,
        created_at=int(time()),
        sealed=sealed,
        digest=content_digest(sealed),
    ))
    run_id = change.inserted_primary_key[0]
    audit.record(db, "enqueue", actor, "run", run_id)
    return get(db, run_id)
