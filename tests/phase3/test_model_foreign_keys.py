"""Foreign keys must use the type of the column they point to.

SQLite accepts mismatched types, but Postgres refuses to create the table.
"""

from __future__ import annotations

import importlib
import pkgutil

from sqlalchemy.dialects import postgresql

import backend.models
from backend.database.postgres import Base


def test_foreign_key_types_match_their_targets():
    for module in pkgutil.iter_modules(backend.models.__path__):
        importlib.import_module(f"backend.models.{module.name}")

    dialect = postgresql.dialect()
    foreign_keys = [fk for table in Base.metadata.tables.values() for fk in table.foreign_keys]
    assert foreign_keys

    mismatches = []
    for fk in foreign_keys:
        source = fk.parent.type.compile(dialect=dialect)
        target = fk.column.type.compile(dialect=dialect)
        if source != target:
            mismatches.append(f"{fk.parent} is {source}, but {fk.column} is {target}")
    assert not mismatches, "; ".join(mismatches)
