"""Retention invariants: purge erases source volumes, yet accepted orders
still certify identically, purged volumes refuse new orders, and an
interrupted sweep resumes without disturbing published evidence.
"""
import json
from time import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import src.config.settings as settings

settings.RETENTION_SECONDS = 3600
from src.main import app  # noqa: E402
from src.config.resources import engine  # noqa: E402
from src.services import cases as case_service  # noqa: E402
from src.services.execution import service_one  # noqa: E402

PAYLOAD = {
    "calibration": [
        {"mass": "轻档", "slot": "紧槽", "count": 45},
        {"mass": "轻档", "slot": "宽槽", "count": 5},
        {"mass": "重档", "slot": "紧槽", "count": 5},
        {"mass": "重档", "slot": "宽槽", "count": 45},
    ],
    "inspection": [
        {"mass": "轻档", "slot": "紧槽", "count": 54},
        {"mass": "轻档", "slot": "宽槽", "count": 6},
        {"mass": "重档", "slot": "紧槽", "count": 6},
        {"mass": "重档", "slot": "宽槽", "count": 54},
    ],
    "checks": [
        {"code": "A", "mass": "轻档", "slot": "紧槽"},
        {"code": "B", "mass": "轻档", "slot": "宽槽"},
        {"code": "C", "mass": "重档", "slot": "紧槽"},
        {"code": "D", "mass": "重档", "slot": "宽槽"},
    ],
}


@pytest.fixture()
def client():
    return TestClient(app)


def _headers(client, name):
    token = client.post("/auth/login", json={
        "username": name, "password": "Demo-DbWorkbench-2026",
    }).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _new_case(code, expires_at):
    with engine.begin() as db:
        db.execute(text(
            "INSERT INTO cases(code,title,description,payload,created_by,expires_at) "
            "VALUES(:c,'保留测试','x',:p,'test',:e)"
        ), {"c": code, "p": json.dumps(PAYLOAD, ensure_ascii=False), "e": expires_at})
        return db.exec_driver_sql("SELECT LAST_INSERT_ID()").scalar()


def _drain():
    while service_one():
        pass


def test_accepted_order_certifies_identically_after_purge(client):
    op, lib = _headers(client, "operator"), _headers(client, "librarian")
    case_id = _new_case(f"KEEP-{time()}", int(time()) + 3600)

    first = client.post(f"/cases/{case_id}/runs", json={"parameter": 2}, headers=op).json()
    second = client.post(f"/cases/{case_id}/runs", json={"parameter": 2}, headers=op).json()

    with engine.begin() as db:
        db.execute(text("UPDATE cases SET expires_at=1 WHERE id=:i"), {"i": case_id})
    assert case_id in client.post("/retention/purge", headers=lib).json()["purged"]

    with engine.begin() as db:
        payload, purged = db.execute(
            text("SELECT payload, purged_at FROM cases WHERE id=:i"), {"i": case_id}
        ).one()
    assert payload is None and purged is not None

    _drain()
    a = client.get(f"/runs/{first['id']}", headers=op).json()
    b = client.get(f"/runs/{second['id']}", headers=op).json()
    assert a["status"] == b["status"] == "done"
    assert a["result"] == b["result"]
    assert a["digest"] == b["digest"]
    assert a["result"]["rows"][0]["数据库实测"] == 54
    assert a["result"]["metrics"]["联合平均误差"] == 1.0

    refused = client.post(f"/cases/{case_id}/runs", json={"parameter": 2}, headers=op)
    assert refused.status_code == 409


def test_published_evidence_survives_resumed_sweep(client):
    op, rv, lib = _headers(client, "operator"), _headers(client, "reviewer"), _headers(client, "librarian")
    case_id = _new_case(f"EVID-{time()}", int(time()) + 3600)
    run = client.post(f"/cases/{case_id}/runs", json={"parameter": 2}, headers=op).json()
    _drain()
    before = client.get(f"/runs/{run['id']}", headers=op).json()
    assert client.post(f"/runs/{run['id']}/review", json={"note": "先签后清"}, headers=rv).status_code == 201

    with engine.begin() as db:
        db.execute(text("UPDATE cases SET expires_at=1 WHERE id=:i"), {"i": case_id})

    original = case_service.record
    calls = {"n": 0}

    def interrupted(db, action, actor, entity, entity_id):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("sweep interrupted")
        return original(db, action, actor, entity, entity_id)

    case_service.record = interrupted
    try:
        with pytest.raises(RuntimeError):
            case_service.purge_due("librarian")
    finally:
        case_service.record = original

    with engine.begin() as db:
        assert db.execute(text("SELECT payload FROM cases WHERE id=:i"), {"i": case_id}).scalar() is not None

    assert case_id in case_service.purge_due("librarian")["purged"]
    after = client.get(f"/runs/{run['id']}", headers=op).json()
    assert after["result"] == before["result"] and after["digest"] == before["digest"]
    review = client.get(f"/runs/{run['id']}/review", headers=rv).json()
    assert review["note"] == "先签后清"
    assert client.get(f"/runs/{run['id']}/export", headers=rv).status_code == 200


def test_non_librarian_cannot_purge(client):
    assert client.post("/retention/purge", headers=_headers(client, "operator")).status_code == 403


def test_reseed_does_not_resurrect_purged_volume(client):
    from scripts.seed_demo import seed

    lib = _headers(client, "librarian")
    with engine.begin() as db:
        db.execute(text("UPDATE cases SET expires_at=1 WHERE code LIKE 'FL-2411-%' AND purged_at IS NULL"))
    client.post("/retention/purge", headers=lib)
    seed()
    with engine.begin() as db:
        rows = dict(db.execute(text(
            "SELECT code, payload IS NULL FROM cases WHERE code LIKE 'FL-2411-%'"
        )).all())
    assert all(rows.values())
