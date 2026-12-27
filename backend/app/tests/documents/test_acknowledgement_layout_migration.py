"""Default template migrations: 0055 to 0057 (DOC-32) and 0058 to 0065 (DOC-39 to DOC-49)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

from app.domains.documents.fields import SEED_TEMPLATES

_BACKEND_DIR = Path(__file__).resolve().parents[3]
_REVISIONS = ("20261226_0055", "20261226_0056", "20261226_0057")
_PURCHASE_ORDER_ID = next(str(s.id) for s in SEED_TEMPLATES if s.document_type == "purchase_order")
_SEED = next(s for s in SEED_TEMPLATES if s.document_type == "sales_order_acknowledgement")


def _alembic_config() -> Config:
    config = Config(str(_BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    return config


def _layouts(engine: Engine) -> dict[str, Any]:
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT id, layout FROM document_template"))
        return {str(row.id): row.layout for row in rows}


@pytest.mark.parametrize("revision", _REVISIONS)
def test_DOC_32_layout_migration_keeps_an_edited_template(
    test_database_url: str, platform_engine: Engine, revision: str
) -> None:
    from app.core.config import get_settings

    _ = platform_engine
    config = _alembic_config()
    dummy_url = os.environ["WAREHOUSE2_DATABASE_URL"]
    os.environ["WAREHOUSE2_DATABASE_URL"] = test_database_url
    get_settings.cache_clear()
    engine = create_engine(test_database_url)
    seed_id = str(_SEED.id)
    try:
        command.downgrade(config, "base")
        command.upgrade(config, revision)
        upgraded = _layouts(engine)

        # Down one step: only the documents this revision changed go back.
        command.downgrade(config, "-1")
        previous = _layouts(engine)
        assert previous[seed_id] != upgraded[seed_id]
        # 0057 also changes the purchase order; the labels never change.
        changed = {seed_id, _PURCHASE_ORDER_ID} if revision == _REVISIONS[-1] else {seed_id}
        assert {k for k in previous if previous[k] != upgraded[k]} == changed

        # An edited template survives both directions.
        edited = json.loads(json.dumps(previous[seed_id]))
        edited["sections"]["document_footer"] = []
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE document_template SET layout = CAST(:layout AS jsonb) WHERE id = :id"),
                {"layout": json.dumps(edited), "id": seed_id},
            )
        command.upgrade(config, revision)
        assert _layouts(engine)[seed_id] == edited
        command.downgrade(config, "-1")
        assert _layouts(engine)[seed_id] == edited
    finally:
        try:
            command.downgrade(config, "base")
            command.upgrade(config, "head")
        finally:
            engine.dispose()
            os.environ["WAREHOUSE2_DATABASE_URL"] = dummy_url
            get_settings.cache_clear()


def test_DOC_39_invoice_migration_seeds_one_template(
    test_database_url: str, platform_engine: Engine
) -> None:
    from app.core.config import get_settings

    _ = platform_engine
    config = _alembic_config()
    dummy_url = os.environ["WAREHOUSE2_DATABASE_URL"]
    os.environ["WAREHOUSE2_DATABASE_URL"] = test_database_url
    get_settings.cache_clear()
    engine = create_engine(test_database_url)
    seed = next(s for s in SEED_TEMPLATES if s.document_type == "sales_invoice")
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "20261226_0058")
        upgraded = _layouts(engine)
        assert upgraded[str(seed.id)]
        command.downgrade(config, "-1")
        assert _layouts(engine) == {k: v for k, v in upgraded.items() if k != str(seed.id)}
        command.upgrade(config, "20261226_0058")
        assert _layouts(engine) == upgraded
    finally:
        try:
            command.downgrade(config, "base")
            command.upgrade(config, "head")
        finally:
            engine.dispose()
            os.environ["WAREHOUSE2_DATABASE_URL"] = dummy_url
            get_settings.cache_clear()


@pytest.mark.parametrize(
    ("revision", "types"),
    [
        (
            "20261226_0059",
            {"purchase_order", "sales_order_acknowledgement", "sales_invoice"},
        ),
        ("20261226_0061", {"purchase_order"}),
        ("20261226_0062", {"purchase_order"}),
        ("20261226_0063", {"purchase_order"}),
        ("20261226_0065", {"purchase_order"}),
    ],
)
def test_DOC_43_DOC_46_to_DOC_49_document_details_migration_keeps_an_edited_template(
    test_database_url: str, platform_engine: Engine, revision: str, types: set[str]
) -> None:
    from app.core.config import get_settings

    _ = platform_engine
    config = _alembic_config()
    dummy_url = os.environ["WAREHOUSE2_DATABASE_URL"]
    os.environ["WAREHOUSE2_DATABASE_URL"] = test_database_url
    get_settings.cache_clear()
    engine = create_engine(test_database_url)
    changed = {str(s.id) for s in SEED_TEMPLATES if s.document_type in types}
    try:
        command.downgrade(config, "base")
        command.upgrade(config, revision)
        upgraded = _layouts(engine)
        # From an empty database the defaults are the application's layouts.
        if revision == "20261226_0065":
            current = {
                str(s.id): s.layout for s in SEED_TEMPLATES if "label" not in s.document_type
            }
            assert {k: upgraded[k] for k in current} == current
        command.downgrade(config, "-1")
        previous = _layouts(engine)
        assert {k for k in previous if previous[k] != upgraded[k]} == changed
        edited = json.loads(json.dumps(previous[_PURCHASE_ORDER_ID]))
        edited["sections"]["document_footer"] = []
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE document_template SET layout = CAST(:layout AS jsonb) WHERE id = :id"),
                {"layout": json.dumps(edited), "id": _PURCHASE_ORDER_ID},
            )
        command.upgrade(config, revision)
        assert _layouts(engine)[_PURCHASE_ORDER_ID] == edited
    finally:
        try:
            command.downgrade(config, "base")
            command.upgrade(config, "head")
        finally:
            engine.dispose()
            os.environ["WAREHOUSE2_DATABASE_URL"] = dummy_url
            get_settings.cache_clear()
