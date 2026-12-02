# AI Collaboration Decision Log

## D01 — Accepted AI suggestion

Decision:
Use FastAPI, SQLite and React for the assessment.

Rationale:
The stack supports rapid local development,
transactional database operations and a responsive UI.

Verification:
Nine automated business tests passed.

Evidence:
- ai/acceptance-test.txt
- Commits: c21e5e8, ae5cb8e, 7055dd8, d15cfb5

## D02 — Corrected AI suggestion

Decision:
Correct the original startup script to detect
occupied ports before starting the services.

Problem:
Existing backend and frontend processes occupied
ports 8000 and 5173. The original readiness check
could encounter an existing server.

Correction:
Stop the existing services and introduce port
availability checks before startup.

Verification:
The application subsequently started successfully.

Related commit: ac35ebe

## D03 — Design tradeoff

Decision:
Use a separate SQLite database for large-scale
CSV export verification.

Rationale:
Performance testing should not pollute the
normal demonstration dataset.

Verification:
100,000 certificates exported successfully.
Repeated exports were byte-identical.

Evidence:
- ai/data-generation.txt
- ai/export-test.txt
- Commit: 18a90a7

## D04 — Dependency security correction

Problem:
npm audit reported a high-severity vulnerability.

Decision:
Upgrade Vite from 6.3.5 to 6.4.6 instead of
forcing broad dependency upgrades.

Verification:
The subsequent audit reported zero vulnerabilities.
Regression tests and frontend build passed.

Evidence:
- ai/npm-audit.txt
- ai/npm-audit-after.txt
- ai/final-verification.txt
- Commit: ac35ebe

