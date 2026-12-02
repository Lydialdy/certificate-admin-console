import csv
import hashlib
import io
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx


BASE = "http://127.0.0.1:8001/api"
HEADERS = {"X-Actor": "alice@east.test"}

PARAMS = {
    "search": "Export Learner",
    "sort": "issue_date",
    "direction": "asc"
}

started = Event()
list_finished = Event()


def download(check_concurrency=False, params=None):
    start = time.perf_counter()
    chunks = []

    with httpx.stream(
        "GET",
        BASE + "/certificates/export",
        headers=HEADERS,
        params=PARAMS if params is None else params,
        timeout=60
    ) as response:
        response.raise_for_status()

        for chunk in response.iter_bytes():
            chunks.append(chunk)

            if check_concurrency and not started.is_set():
                started.set()

                if not list_finished.wait(timeout=15):
                    raise RuntimeError(
                        "Concurrent list request did not finish"
                    )

    return b"".join(chunks), time.perf_counter()-start


def list_request():
    if not started.wait(timeout=15):
        raise RuntimeError("Export did not start")

    start = time.perf_counter()

    try:
        response = httpx.get(
            BASE + "/certificates",
            headers=HEADERS,
            params={
                **PARAMS,
                "page": 1,
                "page_size": 20
            },
            timeout=15
        )

        response.raise_for_status()
        result = response.json()

        assert result["total"] == 99999
        assert len(result["items"]) == 20

        return time.perf_counter()-start

    finally:
        list_finished.set()


with ThreadPoolExecutor(max_workers=2) as pool:
    export_future = pool.submit(download, True)
    list_future = pool.submit(list_request)

    first, elapsed1 = export_future.result()
    list_elapsed = list_future.result()

second, elapsed2 = download()

assert elapsed1 < 60
assert elapsed2 < 60
assert first == second

rows = list(csv.DictReader(
    io.StringIO(first.decode("utf-8"))
))

assert len(rows) == 99999
assert len({r["serial"] for r in rows}) == 99999

assert all(
    r["local_issue_date"] == "2026-01-11"
    for r in rows
)

assert all(
    r["serial"].startswith("LOAD-")
    for r in rows
)

conn = sqlite3.connect("large.db")

try:
    expected = conn.execute("""
        SELECT c.serial
        FROM certificates c
        JOIN learners l ON l.id=c.learner_id
        WHERE c.tenant_id=1
        AND l.name LIKE '%Export Learner%'
        ORDER BY c.local_issued_at ASC, c.id ASC
    """).fetchall()
finally:
    conn.close()

assert [r["serial"] for r in rows] == [
    r[0] for r in expected
]

full_params = {
    "search": "",
    "sort": "issue_date",
    "direction": "asc"
}

full1, full_elapsed1 = download(params=full_params)
full2, full_elapsed2 = download(params=full_params)

full_rows = list(csv.DictReader(
    io.StringIO(full1.decode("utf-8"))
))

assert len(full_rows) == 100000
assert len({r["serial"] for r in full_rows}) == 100000
assert full1 == full2
assert full_elapsed1 < 60
assert full_elapsed2 < 60
assert "DEMO-West" not in {
    r["serial"] for r in full_rows
}

print("A6 PERFORMANCE VERIFICATION")
print("-" * 40)
print(f"Matching exported rows: {len(rows):,}")
print(f"First filtered export: {elapsed1:.3f}s")
print(f"Second filtered export: {elapsed2:.3f}s")
print(f"Concurrent list: {list_elapsed:.3f}s")
print(f"Full exported rows: {len(full_rows):,}")
print(f"First full export: {full_elapsed1:.3f}s")
print(f"Second full export: {full_elapsed2:.3f}s")
print(f"CSV size: {len(full1)/1024/1024:.2f} MiB")
print(f"SHA256: {hashlib.sha256(full1).hexdigest()}")
print("Deterministic output: PASS")
print("Expected filtered sort order: PASS")
print("Tenant isolation: PASS")
print("Local calendar dates: PASS")
print("Concurrent list request: PASS")
print("A6: PASS")
