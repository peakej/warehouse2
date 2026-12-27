"""Migration 0064 turns typed delivery terms into listed ones (SIT-06)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

_BACKEND_DIR = Path(__file__).resolve().parents[3]
# Typed text and what it becomes.
_CASES: tuple[tuple[str, tuple[str | None, str | None, str | None]], ...] = (
    ("DAP Crewe", ("DAP", "2020", "Crewe")),
    ("fob: Port of Felixstowe, Incoterms 2020", ("FOB", "2020", "Port of Felixstowe")),
    ("CIF Hull (Incoterms® 2020)", ("CIF", "2020", "Hull")),
    ("EXW", ("EXW", "2020", None)),
    ("DDP Crewe Incoterms 2010", (None, None, None)),
    ("DAPPER Crewe", (None, None, None)),
    ("Delivered to our door", (None, None, None)),
)


def test_SIT_06_typed_delivery_terms_are_converted(
    test_database_url: str, platform_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.core.config import get_settings

    _ = platform_engine
    config = Config(str(_BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    dummy_url = os.environ["WAREHOUSE2_DATABASE_URL"]
    os.environ["WAREHOUSE2_DATABASE_URL"] = test_database_url
    get_settings.cache_clear()
    engine = create_engine(test_database_url)
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "20261226_0063")
        with engine.begin() as connection:
            for number, (typed, _new) in enumerate(_CASES):
                connection.execute(
                    text(
                        "INSERT INTO supplier (id, code, name, delivery_terms, created_by, "
                        "updated_by) VALUES (gen_random_uuid(), :code, 'S', :typed, 't', 't')"
                    ),
                    {"code": f"S{number}", "typed": typed},
                )
        command.upgrade(config, "20261226_0064")
        with engine.connect() as connection:
            converted = connection.execute(
                text(
                    "SELECT incoterm_code, incoterm_version, incoterm_location "
                    "FROM supplier ORDER BY code"
                )
            ).all()
        assert [tuple(row) for row in converted] == [new for _typed, new in _CASES]
        printed = capsys.readouterr().out
        for number, (typed, new) in enumerate(_CASES):
            assert (f"supplier S{number}: {typed}" in printed) == (new[0] is None)

        command.downgrade(config, "20261226_0063")
        with engine.connect() as connection:
            restored = connection.execute(
                text("SELECT delivery_terms FROM supplier ORDER BY code")
            ).scalars()
            assert list(restored) == [
                " ".join(filter(None, (new[0], new[2]))) or None for _typed, new in _CASES
            ]
    finally:
        try:
            command.downgrade(config, "base")
            command.upgrade(config, "head")
        finally:
            engine.dispose()
            os.environ["WAREHOUSE2_DATABASE_URL"] = dummy_url
            get_settings.cache_clear()
