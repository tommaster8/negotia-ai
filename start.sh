#!/bin/bash
# Starts Negotia: the Python API (port 8000, also watches the inbox) and the web UI (port 3000).
# Stop with Ctrl+C.
cd "$(dirname "$0")"
trap 'kill 0' EXIT
.venv/bin/uvicorn api.server:app --host 127.0.0.1 --port 8000 &
(cd web && npm run dev -- --port 3000) &
sleep 4
open http://localhost:3000
wait
