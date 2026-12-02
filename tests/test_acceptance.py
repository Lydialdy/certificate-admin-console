import csv
import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.main import app


EAST = {"X-Actor": "alice@east.test"}
WEST = {"X-Actor": "bob@west.test"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        db, "DB", str(tmp_path / "test.db")
    )

    with TestClient(app) as c:
        yield c


def issue(client, key, course=10):
    return client.post(
        "/api/bulk-issue",
        headers={
            **EAST,
            "Idempotency-Key": key
        },
        json={"course_id": course}
    )


def test_a1_tenant_isolation(client):
    east = client.get(
        "/api/certificates", headers=EAST
    ).json()

    west = client.get(
        "/api/certificates", headers=WEST
    ).json()

    assert east["total"] == 1
    assert west["total"] == 1

    assert east["items"][0]["serial"] == "DEMO-East"
    assert west["items"][0]["serial"] == "DEMO-West"

    assert client.get(
        "/api/certificates/1", headers=WEST
    ).status_code == 404

    assert client.post(
        "/api/certificates/1/revoke",
        headers=WEST
    ).status_code == 404

    assert issue(
        client, "foreign-course", 20
    ).status_code == 404

    exported = client.get(
        "/api/certificates/export", headers=EAST
    ).text

    assert "DEMO-East" in exported
    assert "DEMO-West" not in exported


def test_a2_concurrent_idempotency(client):
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(
            lambda _: issue(client, "same-key"),
            range(8)
        ))

    assert all(r.status_code == 200 for r in responses)

    first = responses[0].json()

    assert all(
        r.json() == first for r in responses
    )

    conn = db.connect()

    try:
        assert conn.execute("""
            SELECT COUNT(*) FROM certificates
            WHERE tenant_id=1 AND learner_id=101
        """).fetchone()[0] == 1

        assert conn.execute("""
            SELECT COUNT(*) FROM audit_events a
            JOIN certificates c
            ON c.id=a.certificate_id
            WHERE c.tenant_id=1
            AND c.learner_id=101
            AND a.action='ISSUED'
        """).fetchone()[0] == 1

        assert conn.execute("""
            SELECT COUNT(*) FROM operations
            WHERE idem_key='same-key'
        """).fetchone()[0] == 1

    finally:
        conn.close()


def test_a3_payload_conflict(client):
    assert issue(
        client, "conflict-key", 10
    ).status_code == 200

    assert issue(
        client, "conflict-key", 11
    ).status_code == 409


def test_a4_learner_outcomes(client):
    response = issue(client, "outcomes-key")

    assert response.status_code == 200

    outcomes = {
        x["learner_name"]: x
        for x in response.json()["outcomes"]
    }

    assert outcomes["Alex Lee"]["status"] == "issued"
    assert outcomes["Jamie Chen"]["status"] == "skipped"
    assert outcomes["Sam Taylor"]["status"] == "skipped"

    assert outcomes["Jamie Chen"]["reason"]
    assert outcomes["Sam Taylor"]["reason"]


def test_a4_failed_learner_is_reported(client):
    conn = db.connect()

    try:
        conn.executescript("""
            CREATE TRIGGER simulate_issuance_failure
            BEFORE INSERT ON certificates
            WHEN NEW.learner_id=101
            BEGIN
                SELECT RAISE(ABORT, 'Simulated failure');
            END;
        """)
        conn.commit()
    finally:
        conn.close()

    response = issue(client, "failure-key")
    assert response.status_code == 200

    outcomes = {
        x["learner_name"]: x
        for x in response.json()["outcomes"]
    }

    assert outcomes["Alex Lee"]["status"] == "failed"
    assert outcomes["Jamie Chen"]["status"] == "skipped"
    assert outcomes["Sam Taylor"]["status"] == "skipped"

    conn = db.connect()

    try:
        assert conn.execute("""
            SELECT COUNT(*) FROM certificates
            WHERE learner_id=101
        """).fetchone()[0] == 0
    finally:
        conn.close()


def test_a5_timezone_and_csv(client):
    cases = [
        (EAST, "2026-01-11 00:30", "2026-01-11"),
        (WEST, "2026-01-10 21:30", "2026-01-10")
    ]

    for headers, expected_time, expected_date in cases:
        response = client.get(
            "/api/certificates", headers=headers
        )

        row = response.json()["items"][0]

        assert row["issued_at"] == "2026-01-10T13:30:00Z"
        assert row["local_issued_at"] == expected_time

        exported = client.get(
            "/api/certificates/export",
            headers=headers
        )

        rows = list(csv.DictReader(
            io.StringIO(exported.text)
        ))

        assert len(rows) == 1
        assert rows[0]["local_issue_date"] == expected_date


def test_a7_repeat_revocation(client):
    for _ in range(3):
        response = client.post(
            "/api/certificates/1/revoke",
            headers=EAST
        )

        assert response.status_code == 200
        assert response.json()["status"] == "REVOKED"

    detail = client.get(
        "/api/certificates/1", headers=EAST
    ).json()

    assert detail["status"] == "REVOKED"

    revoked = [
        a for a in detail["audit"]
        if a["action"] == "REVOKED"
    ]

    assert len(revoked) == 1


def test_search_sort_pagination(client):
    assert issue(
        client, "pagination-key"
    ).status_code == 200

    first = client.get(
        "/api/certificates",
        headers=EAST,
        params={
            "sort": "learner_name",
            "direction": "asc",
            "page": 1,
            "page_size": 1
        }
    ).json()

    assert first["total"] == 2
    assert len(first["items"]) == 1
    assert first["items"][0]["learner_name"] == "Alex Lee"

    second = client.get(
        "/api/certificates",
        headers=EAST,
        params={
            "sort": "learner_name",
            "direction": "asc",
            "page": 2,
            "page_size": 1
        }
    ).json()

    assert second["items"][0]["learner_name"] == "Sam Taylor"

    result = client.get(
        "/api/certificates",
        headers=EAST,
        params={"search": "DEMO-East"}
    ).json()

    assert result["total"] == 1

    empty = client.get(
        "/api/certificates",
        headers=EAST,
        params={"search": "nonexistent"}
    ).json()

    assert empty["total"] == 0


def test_invalid_actor_and_sort(client):
    assert client.get(
        "/api/certificates",
        headers={"X-Actor": "unknown"}
    ).status_code == 401

    assert client.get(
        "/api/certificates",
        headers=EAST,
        params={"sort": "invalid"}
    ).status_code == 400
