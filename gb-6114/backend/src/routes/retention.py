from fastapi import APIRouter, Depends
from sqlalchemy import select

from src.config.resources import engine
from src.config.settings import RETENTION_SECONDS
from src.controllers.access import identity, librarian
from src.models.cases import cases
from src.services import cases as case_service

router = APIRouter(prefix="/retention", tags=["Retention"])


@router.get("", dependencies=[Depends(identity)])
def status():
    """List every source volume with its expiry and purge state."""
    with engine.connect() as db:
        rows = db.execute(
            select(cases.c.id, cases.c.code, cases.c.title, cases.c.expires_at, cases.c.purged_at)
            .order_by(cases.c.id)
        ).mappings()
        return {
            "retention_seconds": RETENTION_SECONDS,
            "volumes": [{
                "id": row["id"],
                "code": row["code"],
                "title": row["title"],
                "expires_at": row["expires_at"],
                "purged_at": row["purged_at"],
                "purged": case_service.is_purged(dict(row)),
            } for row in rows],
        }


@router.post("/purge")
def purge(user=Depends(librarian)):
    """Erase expired source volumes immediately, without draining the queue."""
    return case_service.purge_due(user["username"])
