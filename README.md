# Certify — Certificate Admin Console

A multi-tenant certificate administration console
developed for the Ocean AI Labs technical assessment.

## Technology Stack

- Python 3.14.7, FastAPI and SQLite
- React and Vite 6.4.6
- pytest and HTTPX
- Git

## Quick Start

Prerequisites: Python 3, Node.js, npm, Bash, curl and lsof.

From the repository root, run:

    ./start.sh

Open http://127.0.0.1:5173

API documentation: http://127.0.0.1:8000/docs

Press Ctrl+C to stop the services.

If ports 8000 or 5173 are occupied, stop the existing
services before starting the application.

## Demo Workspaces

| Workspace | Administrator | Timezone |
|---|---|---|
| East | alice@east.test | Australia/Sydney |
| West | bob@west.test | Australia/Perth |

Switch administrators using the workspace selector.

Both workspaces contain independent demo data,
including Safety 101 and learners with different
certificate eligibility states.

## Features

- Tenant-scoped certificate access
- Search by learner name or certificate serial
- Sorting and pagination
- Bulk certificate issuance
- Per-learner issuance outcomes
- Concurrent idempotency protection
- Idempotency payload conflict detection
- Certificate details and audit history
- Repeat-safe certificate revocation
- Tenant-local timestamps
- Deterministic streaming CSV export
- Responsive administration interface
- Loading, empty and error states

## Architecture

    React / Vite
         |
         | HTTP / JSON / CSV
         |
       FastAPI
         |
       SQLite

The backend resolves the selected actor to its tenant.
Tenant isolation is enforced by the backend rather
than relying on frontend filtering.

## Automated Verification

Run:

    ./verify.sh

This runs the backend acceptance tests and builds
the frontend.

## Acceptance Results

| Requirement | Observed result |
|---|---|
| A1 Tenant isolation | PASS |
| A2 Concurrent idempotency | PASS |
| A3 Idempotency payload conflict | PASS |
| A4 Per-learner outcomes | PASS |
| A5 Timezone and CSV dates | PASS |
| A6 Large-scale CSV export | PASS |
| A7 Repeat-safe revocation | PASS |

Nine automated business tests passed.

Original test output: ai/acceptance-test.txt
Final verification: ai/final-verification.txt

## Large Dataset Verification

Activate the Python environment:

    source .venv/bin/activate

Generate an independent performance database:

    python -m scripts.generate_large --db large.db --rows 100000

Start the performance API:

    CERT_DB=large.db python -m uvicorn backend.main:app --port 8001

In another terminal, activate the virtual environment
and run:

    python -m scripts.verify_export

## Observed Performance

Measured locally on macOS.

| Metric | Result |
|---|---:|
| East certificates | 100,000 |
| Filtered CSV rows | 99,999 |
| First filtered export | 0.146 s |
| Second filtered export | 0.118 s |
| First full export | 0.115 s |
| Second full export | 0.116 s |
| Concurrent list request | 0.017 s |
| Full CSV size | 5.63 MiB |

Repeated full exports were byte-identical.

The concurrent test demonstrates overlapping client
requests, not proven database-level execution overlap.

Evidence:

- ai/data-generation.txt
- ai/export-test.txt

## Dependency Security

Vite was upgraded from 6.3.5 to 6.4.6 following
an npm audit finding.

The subsequent audit reported zero known vulnerabilities
at the time of testing.

Evidence:

- ai/npm-audit.txt
- ai/npm-audit-after.txt

## Limitations

- Demo actor selection is not production authentication.
- SQLite is intended for this local assessment.
- Performance measurements are machine-specific.
- Dependency deprecation warnings remain under Python 3.14.
- Production deployment and distributed load testing
  are outside the verified scope.

## AI Collaboration

AI collaboration records and verification evidence
are maintained under ai/.

## Official Assessment Timing

- Official start: 2026-12-02 18:57:14 (UTC+8)
- Deadline: 2026-12-02 19:57:14 (UTC+8)
- Recorded end: 2026-12-02 19:57:15 (UTC+8)
- Total elapsed time: 1 hour and 1 second.

Timing evidence:
- `ai/assessment-start-time.txt`
- `ai/assessment-end-time.txt`
- `ai/assessment-timing.md`

Note: `ai/repository-init.txt` records repository
initialization, not the official assessment start.
