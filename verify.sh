#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d .venv ]; then
    python3 -m venv .venv
fi

source .venv/bin/activate

echo "Running backend acceptance tests..."
python -m pytest -v tests/test_acceptance.py

echo "Building frontend..."
(
    cd frontend
    npm ci
    npm run build
)

echo "Backend tests and frontend build passed."
