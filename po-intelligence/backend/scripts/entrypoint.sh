#!/bin/sh
set -e

echo "[entrypoint] Waiting for database..."
python - <<'PY'
import os
import time
import sys

from sqlalchemy import create_engine, text

url = os.environ.get("DATABASE_URL")
if not url:
    print("DATABASE_URL is not set", file=sys.stderr)
    sys.exit(1)

for attempt in range(1, 31):
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print(f"[entrypoint] Database ready (attempt {attempt})")
        break
    except Exception as exc:  # noqa: BLE001 — startup wait loop
        print(f"[entrypoint] DB not ready ({attempt}/30): {exc}")
        time.sleep(2)
else:
    print("[entrypoint] Database never became ready", file=sys.stderr)
    sys.exit(1)
PY

echo "[entrypoint] Running Alembic migrations..."
alembic upgrade head

echo "[entrypoint] Starting application: $*"
exec "$@"
