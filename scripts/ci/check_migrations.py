"""Checks a database after `alembic upgrade head`.

Fails unless the database is at the newest migration and has every table and
column that the SQLAlchemy models define. Uses POSTGRES_URL / DATABASE_URL.
"""

from __future__ import annotations

import importlib
import pkgutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from alembic.config import Config  # noqa: E402
from alembic.runtime.migration import MigrationContext  # noqa: E402
from alembic.script import ScriptDirectory  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

import backend.models  # noqa: E402
from backend.database.postgres import Base, engine  # noqa: E402

for _module in pkgutil.iter_modules(backend.models.__path__):
    importlib.import_module(f"backend.models.{_module.name}")


def main() -> int:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    heads = set(ScriptDirectory.from_config(config).get_heads())

    problems: list[str] = []
    with engine.connect() as connection:
        current = set(MigrationContext.configure(connection).get_current_heads())
        if current != heads:
            problems.append(f"database is at {sorted(current)}, newest migration is {sorted(heads)}")
        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        for name, table in Base.metadata.tables.items():
            if name not in tables:
                problems.append(f"missing table {name}")
                continue
            columns = {column["name"] for column in inspector.get_columns(name)}
            problems += [f"missing column {name}.{c.name}" for c in table.columns if c.name not in columns]

    for problem in problems:
        print(f"FAIL: {problem}")
    if problems:
        return 1
    print(f"OK: {engine.dialect.name} at {sorted(heads)} with {len(Base.metadata.tables)} tables")
    return 0


if __name__ == "__main__":
    sys.exit(main())
