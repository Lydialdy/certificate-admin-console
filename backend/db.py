import os
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

DB = os.getenv("CERT_DB", "certificates.db")


def connect():
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def local_time(timestamp, timezone):
    return datetime.fromisoformat(
        timestamp.replace("Z", "+00:00")
    ).astimezone(
        ZoneInfo(timezone)
    ).strftime("%Y-%m-%d %H:%M")


def init_db():
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS tenants (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            timezone TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admins (
            email TEXT PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id)
        );

        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id),
            title TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS learners (
            id INTEGER PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id),
            name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS enrollments (
            course_id INTEGER REFERENCES courses(id),
            learner_id INTEGER REFERENCES learners(id),
            completed INTEGER NOT NULL,
            PRIMARY KEY(course_id, learner_id)
        );

        CREATE TABLE IF NOT EXISTS certificates (
            id INTEGER PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id),
            course_id INTEGER NOT NULL REFERENCES courses(id),
            learner_id INTEGER NOT NULL REFERENCES learners(id),
            serial TEXT NOT NULL UNIQUE,
            issued_at TEXT NOT NULL,
            local_issued_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'ACTIVE'
                CHECK(status IN ('ACTIVE', 'REVOKED')),
            UNIQUE(tenant_id, course_id, learner_id)
        );

        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY,
            tenant_id INTEGER NOT NULL,
            certificate_id INTEGER NOT NULL
                REFERENCES certificates(id),
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(certificate_id, action)
        );

        CREATE TABLE IF NOT EXISTS operations (
            tenant_id INTEGER NOT NULL,
            actor TEXT NOT NULL,
            idem_key TEXT NOT NULL,
            payload TEXT NOT NULL,
            result TEXT NOT NULL,
            PRIMARY KEY(tenant_id, actor, idem_key)
        );

        CREATE INDEX IF NOT EXISTS idx_cert_date
        ON certificates(tenant_id, local_issued_at, id);

        CREATE INDEX IF NOT EXISTS idx_cert_serial
        ON certificates(tenant_id, serial);
        """)

        conn.execute("BEGIN IMMEDIATE")

        if conn.execute(
            "SELECT COUNT(*) FROM tenants"
        ).fetchone()[0]:
            conn.commit()
            return

        for tid, name, tz, email in [
            (1, "East", "Australia/Sydney", "alice@east.test"),
            (2, "West", "Australia/Perth", "bob@west.test")
        ]:
            conn.execute(
                "INSERT INTO tenants VALUES (?,?,?)",
                (tid, name, tz)
            )
            conn.execute(
                "INSERT INTO admins VALUES (?,?)",
                (email, tid)
            )

            course = tid * 10

            conn.execute(
                "INSERT INTO courses VALUES (?,?,?)",
                (course, tid, "Safety 101")
            )
            conn.execute(
                "INSERT INTO courses VALUES (?,?,?)",
                (course + 1, tid, "Safety 102")
            )

            for offset, learner, completed in [
                (1, "Alex Lee", 1),
                (2, "Jamie Chen", 0),
                (3, "Sam Taylor", 1)
            ]:
                lid = tid * 100 + offset

                conn.execute(
                    "INSERT INTO learners VALUES (?,?,?)",
                    (lid, tid, learner)
                )
                conn.execute(
                    "INSERT INTO enrollments VALUES (?,?,?)",
                    (course, lid, completed)
                )

            stamp = "2026-01-10T13:30:00Z"

            cursor = conn.execute("""
                INSERT INTO certificates
                (tenant_id,course_id,learner_id,serial,
                 issued_at,local_issued_at,status)
                VALUES (?,?,?,?,?,?,'ACTIVE')
            """, (
                tid, course, tid * 100 + 3,
                f"DEMO-{name}", stamp,
                local_time(stamp, tz)
            ))

            conn.execute("""
                INSERT INTO audit_events
                (tenant_id,certificate_id,actor,action,created_at)
                VALUES (?,?,?,'ISSUED',?)
            """, (tid, cursor.lastrowid, email, stamp))

        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
