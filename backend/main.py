import csv
import io
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from backend.db import connect, init_db, local_time


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(
    title="Certificate Admin Console",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_methods=["*"],
    allow_headers=["*"]
)


def now():
    return datetime.now(timezone.utc).isoformat()


def actor(x_actor: str = Header(...)):
    conn = connect()
    try:
        row = conn.execute("""
            SELECT a.email, a.tenant_id, t.timezone
            FROM admins a
            JOIN tenants t ON t.id=a.tenant_id
            WHERE a.email=?
        """, (x_actor,)).fetchone()

        if not row:
            raise HTTPException(401, "Unknown actor")

        return dict(row)
    finally:
        conn.close()


BASE = """
SELECT c.id, c.serial, c.status, c.issued_at,
       c.local_issued_at,
       l.name AS learner_name,
       co.title AS course_title
FROM certificates c
JOIN learners l ON l.id=c.learner_id
    AND l.tenant_id=c.tenant_id
JOIN courses co ON co.id=c.course_id
    AND co.tenant_id=c.tenant_id
WHERE c.tenant_id=?
"""

SORTS = {
    "learner_name": "l.name",
    "serial": "c.serial",
    "course_title": "co.title",
    "issue_date": "c.local_issued_at",
    "status": "c.status"
}


def build_query(a, search, sort, direction):
    if sort not in SORTS or direction not in ("asc", "desc"):
        raise HTTPException(400, "Invalid sort")

    sql = BASE
    args = [a["tenant_id"]]

    if search:
        sql += " AND (l.name LIKE ? OR c.serial LIKE ?)"
        args += [f"%{search}%", f"%{search}%"]

    order = f" ORDER BY {SORTS[sort]} {direction}, c.id ASC"
    return sql, args, order


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/courses")
def courses(a=Depends(actor)):
    conn = connect()
    try:
        return [
            dict(r) for r in conn.execute(
                "SELECT id,title FROM courses WHERE tenant_id=?",
                (a["tenant_id"],)
            )
        ]
    finally:
        conn.close()


@app.get("/api/certificates")
def certificates(
    search: str = "",
    sort: str = "issue_date",
    direction: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    a=Depends(actor)
):
    sql, args, order = build_query(
        a, search, sort, direction
    )

    conn = connect()
    try:
        conn.execute("BEGIN")

        total = conn.execute(
            f"SELECT COUNT(*) FROM ({sql})", args
        ).fetchone()[0]

        rows = conn.execute(
            sql + order + " LIMIT ? OFFSET ?",
            args + [page_size, (page-1)*page_size]
        ).fetchall()

        return {
            "items": [dict(r) for r in rows],
            "total": total,
            "page": page,
            "page_size": page_size
        }
    finally:
        conn.close()


@app.get("/api/certificates/export")
def export_csv(
    search: str = "",
    sort: str = "issue_date",
    direction: str = "desc",
    a=Depends(actor)
):
    sql, args, order = build_query(
        a, search, sort, direction
    )

    def generate():
        import sqlite3
        from backend import db

        conn = sqlite3.connect(
            db.DB,
            timeout=30,
            check_same_thread=False
        )
        conn.row_factory = sqlite3.Row

        buffer = io.StringIO()
        writer = csv.writer(buffer)

        def drain():
            value = buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
            return value

        try:
            writer.writerow([
                "learner_name",
                "course_title",
                "serial",
                "local_issue_date"
            ])
            yield drain()

            cursor = conn.execute(sql + order, args)

            while True:
                rows = cursor.fetchmany(1000)
                if not rows:
                    break

                for row in rows:
                    writer.writerow([
                        row["learner_name"],
                        row["course_title"],
                        row["serial"],
                        row["local_issued_at"][:10]
                    ])

                yield drain()
        finally:
            conn.close()

    return StreamingResponse(
        generate(),
        media_type="text/csv",
        headers={
            "Content-Disposition":
                "attachment; filename=certificates.csv"
        }
    )


@app.get("/api/certificates/{cid}")
def detail(cid: int, a=Depends(actor)):
    conn = connect()
    try:
        conn.execute("BEGIN")

        row = conn.execute(
            BASE + " AND c.id=?",
            (a["tenant_id"], cid)
        ).fetchone()

        if not row:
            raise HTTPException(404, "Not found")

        result = dict(row)

        result["audit"] = [
            dict(r) for r in conn.execute("""
                SELECT actor,action,created_at
                FROM audit_events
                WHERE tenant_id=? AND certificate_id=?
                ORDER BY id
            """, (a["tenant_id"], cid))
        ]

        return result
    finally:
        conn.close()


class BulkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: int


@app.post("/api/bulk-issue")
def bulk_issue(
    body: BulkRequest,
    idempotency_key: str = Header(
        ..., min_length=1, max_length=200
    ),
    a=Depends(actor)
):
    conn = connect()
    tid = a["tenant_id"]
    payload = json.dumps(body.model_dump(), sort_keys=True)

    try:
        conn.execute("BEGIN IMMEDIATE")

        previous = conn.execute("""
            SELECT payload,result FROM operations
            WHERE tenant_id=? AND actor=? AND idem_key=?
        """, (
            tid, a["email"], idempotency_key
        )).fetchone()

        if previous:
            if previous["payload"] != payload:
                raise HTTPException(
                    409, "Idempotency key conflict"
                )

            conn.commit()
            return json.loads(previous["result"])

        course = conn.execute("""
            SELECT id FROM courses
            WHERE id=? AND tenant_id=?
        """, (body.course_id, tid)).fetchone()

        if not course:
            raise HTTPException(404, "Course not found")

        learners = conn.execute("""
            SELECT l.id,l.name,e.completed
            FROM enrollments e
            JOIN learners l ON l.id=e.learner_id
            WHERE e.course_id=? AND l.tenant_id=?
            ORDER BY l.id
        """, (body.course_id, tid)).fetchall()

        outcomes = []

        for learner in learners:
            item = {
                "learner_id": learner["id"],
                "learner_name": learner["name"]
            }

            existing = conn.execute("""
                SELECT id FROM certificates
                WHERE tenant_id=? AND course_id=?
                AND learner_id=?
            """, (
                tid, body.course_id, learner["id"]
            )).fetchone()

            if not learner["completed"]:
                item.update(
                    status="skipped",
                    reason="Incomplete enrollment"
                )

            elif existing:
                item.update(
                    status="skipped",
                    reason="Already certified"
                )

            else:
                conn.execute("SAVEPOINT learner_issue")

                try:
                    stamp = now()
                    serial = uuid.uuid4().hex

                    cursor = conn.execute("""
                        INSERT INTO certificates
                        (tenant_id,course_id,learner_id,serial,
                         issued_at,local_issued_at)
                        VALUES (?,?,?,?,?,?)
                    """, (
                        tid,
                        body.course_id,
                        learner["id"],
                        serial,
                        stamp,
                        local_time(stamp, a["timezone"])
                    ))

                    cid = cursor.lastrowid

                    conn.execute("""
                        INSERT INTO audit_events
                        (tenant_id,certificate_id,actor,
                         action,created_at)
                        VALUES (?,?,?,'ISSUED',?)
                    """, (
                        tid, cid, a["email"], stamp
                    ))

                    item.update(
                        status="issued",
                        certificate_id=cid,
                        serial=serial
                    )

                except Exception:
                    conn.execute("ROLLBACK TO learner_issue")

                    item.update(
                        status="failed",
                        reason="Issuance failed"
                    )

                finally:
                    conn.execute("RELEASE learner_issue")

            outcomes.append(item)

        result = {
            "operation_id": uuid.uuid4().hex,
            "outcomes": outcomes
        }

        conn.execute("""
            INSERT INTO operations VALUES (?,?,?,?,?)
        """, (
            tid,
            a["email"],
            idempotency_key,
            payload,
            json.dumps(result)
        ))

        conn.commit()
        return result

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


@app.post("/api/certificates/{cid}/revoke")
def revoke(cid: int, a=Depends(actor)):
    conn = connect()

    try:
        conn.execute("BEGIN IMMEDIATE")

        row = conn.execute("""
            SELECT status FROM certificates
            WHERE id=? AND tenant_id=?
        """, (cid, a["tenant_id"])).fetchone()

        if not row:
            raise HTTPException(404, "Not found")

        if row["status"] == "ACTIVE":
            conn.execute("""
                UPDATE certificates SET status='REVOKED'
                WHERE id=? AND tenant_id=?
            """, (cid, a["tenant_id"]))

            conn.execute("""
                INSERT INTO audit_events
                (tenant_id,certificate_id,actor,
                 action,created_at)
                VALUES (?,?,?,'REVOKED',?)
            """, (
                a["tenant_id"], cid, a["email"], now()
            ))

        conn.commit()

        return {
            "id": cid,
            "status": "REVOKED"
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
