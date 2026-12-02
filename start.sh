#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
    if [ -n "$BACKEND_PID" ]; then
        kill "$BACKEND_PID" 2>/dev/null || true
    fi
    if [ -n "$FRONTEND_PID" ]; then
        kill "$FRONTEND_PID" 2>/dev/null || true
    fi
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Checking port availability..."

for PORT in 8000 5173; do
    if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
        echo "Error: port $PORT is already in use."
        echo "Stop the existing service before running start.sh."
        exit 1
    fi
done

echo "Checking development tools..."

command -v python3 >/dev/null
command -v node >/dev/null
command -v npm >/dev/null

if [ ! -d .venv ]; then
    python3 -m venv .venv
fi

source .venv/bin/activate

echo "Installing backend dependencies..."
python -m pip install -r requirements-lock.txt

echo "Installing frontend dependencies..."
(
    cd frontend
    npm ci
)

echo "Starting backend..."
python -m uvicorn backend.main:app \
    --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

echo "Waiting for backend..."
READY=0

for i in $(seq 1 30); do
    if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
        READY=1
        break
    fi

    if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
        echo "Backend failed to start."
        exit 1
    fi

    sleep 1
done

if [ "$READY" -ne 1 ]; then
    echo "Backend readiness check timed out."
    exit 1
fi

echo "Starting frontend..."
(
    cd frontend
    exec npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
) &
FRONTEND_PID=$!

echo ""
echo "Certificate Admin Console"
echo "Frontend: http://127.0.0.1:5173"
echo "Backend:  http://127.0.0.1:8000"
echo "API docs: http://127.0.0.1:8000/docs"
echo "Press Ctrl+C to stop."

while kill -0 "$BACKEND_PID" 2>/dev/null && \
      kill -0 "$FRONTEND_PID" 2>/dev/null; do
    sleep 1
done

echo "A service has stopped."
exit 1
