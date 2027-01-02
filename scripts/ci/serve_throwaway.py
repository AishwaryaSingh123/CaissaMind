"""Runs the backend for the browser checks, with a new empty database each time.

Reads no .env file and keeps everything it writes in one temporary folder, so
it cannot reach real data or keys.
"""

from __future__ import annotations

import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(tempfile.gettempdir()) / "caissaminds-browser-check"


def main() -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    database = f"sqlite:///{(WORK / 'throwaway.db').as_posix()}"
    os.environ.update(
        POSTGRES_URL=database,
        DATABASE_URL=database,
        JWT_SECRET=secrets.token_hex(32),
        ADMIN_USERNAME="throwaway-admin",
        ADMIN_PASSWORD=secrets.token_hex(16),
        ADMIN_JWT_SECRET=secrets.token_hex(32),
        SUPPORT_TICKET_KEY_PATH=str(WORK / "ticket.key"),
        SECURITY_DB_PATH=str(WORK / "security.db"),
        FORENSICS_DIR=str(WORK / "forensics"),
        CORS_ORIGINS="http://localhost:3000",
        SKIP_MONGO_STARTUP="true",
        PREMIUM_MODE="false",
        REPLAY_ENGINE="python",
        NN_EVAL_ENABLED="false",
    )

    import dotenv

    dotenv.load_dotenv = lambda *args, **kwargs: False
    sys.path.insert(0, str(ROOT))

    import uvicorn

    from backend.database.postgres import init_postgres
    from backend.main import app

    init_postgres()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
