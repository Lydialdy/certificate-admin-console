import argparse
import time
from backend import db


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="large.db")
    parser.add_argument("--rows", type=int, default=100000)
    args = parser.parse_args()

    db.DB = args.db
    db.init_db()

    start = time.perf_counter()
    conn = db.connect()

    try:
        conn.execute("BEGIN IMMEDIATE")

        current = conn.execute("""
            SELECT COUNT(*) FROM certificates
            WHERE tenant_id=1
        """).fetchone()[0]

        missing = max(0, args.rows-current)

        base = conn.execute("""
            SELECT COALESCE(MAX(id), 1000)
            FROM learners
        """).fetchone()[0] + 1

        stamp = "2026-01-10T13:30:00Z"
        local = "2026-01-11 00:30"

        for offset in range(0, missing, 5000):
            batch = min(5000, missing-offset)
            ids = [
                base+offset+i
                for i in range(batch)
            ]

            conn.executemany("""
                INSERT INTO learners
                (id,tenant_id,name)
                VALUES (?,1,?)
            """, [
                (lid, f"Export Learner {lid:07d}")
                for lid in ids
            ])

            conn.executemany("""
                INSERT INTO enrollments
                (course_id,learner_id,completed)
                VALUES (10,?,1)
            """, [(lid,) for lid in ids])

            conn.executemany("""
                INSERT INTO certificates
                (tenant_id,course_id,learner_id,
                 serial,issued_at,local_issued_at,status)
                VALUES (1,10,?,?,?,?,'ACTIVE')
            """, [
                (lid, f"LOAD-{lid:07d}", stamp, local)
                for lid in ids
            ])

        conn.commit()

        total = conn.execute("""
            SELECT COUNT(*) FROM certificates
            WHERE tenant_id=1
        """).fetchone()[0]

        print(f"Database: {args.db}")
        print(f"East certificates: {total:,}")
        print(f"Generation time: {time.perf_counter()-start:.3f}s")

        assert total == args.rows

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
