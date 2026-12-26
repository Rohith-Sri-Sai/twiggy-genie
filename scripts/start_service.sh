#!/bin/sh
set -eu

case "${TWIGGY_SERVICE:-backend}" in
  backend)
    python -m alembic upgrade head
    python backend/scripts/seed_data.py --if-empty
    exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log
    ;;
  mcp)
    exec python -m uvicorn mcp_server.server:app --host 0.0.0.0 --port "${PORT:-8001}" --no-access-log
    ;;
  *)
    printf 'TWIGGY_SERVICE must be backend or mcp\n' >&2
    exit 1
    ;;
esac
