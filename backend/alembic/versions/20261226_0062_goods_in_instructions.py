"""Goods-in instructions on warehouses and purchase orders (X-33).

Revision ID: 20261226_0062
Revises: 20261226_0061
Create Date: 2026-12-26

Adds what suppliers must do when delivering to a warehouse, and prints it beside
the invoice address on the default purchase order. As in 0061, the layout changes
only while it is exactly the seeded one. The downgrade is guarded the same way
and drops the instructions.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261226_0062"
down_revision: str | None = "20261226_0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEMPLATE_ID = uuid.UUID("fdea46c5-2e89-54fe-bff1-8d3ed580fae3")
_OLD_HASH = "cbf9a6a0dbd140a417992b0d634ae5081b8798f535430b38e6465b1b5bb5ee07"
_NEW_HASH = "5b6698166e8338b0bb985517edb02ee8a7abb0709454766155487797c3f4747b"
_CHECK = "ck_warehouse_goods_in_instructions_present"
# The instructions go straight after the invoice address, which makes room.
_POSITION = 5
_COLUMN: dict[str, Any] = {
    "width_pct": 68,
    "position": "left",
    "visible_when": {"field": "goods_in_instructions", "op": "is_set", "value": None},
    "type": "column",
    "blocks": [
        {
            "font_family": "sans",
            "size_pt": 10,
            "bold": True,
            "italic": False,
            "align": "left",
            "colour": "#000000",
            "width_pct": 100,
            "position": "left",
            "visible_when": None,
            "type": "text",
            "text": "Delivery instructions",
        },
        {
            "font_family": "sans",
            "size_pt": 10,
            "bold": False,
            "italic": False,
            "align": "left",
            "colour": "#000000",
            "width_pct": 100,
            "position": "left",
            "visible_when": None,
            "type": "field",
            "field": "goods_in_instructions",
            "label": None,
            "show_label": False,
            "format": None,
        },
    ],
}

_document_template = sa.table(
    "document_template",
    sa.column("id", postgresql.UUID(as_uuid=True)),
    sa.column("layout", postgresql.JSONB),
    sa.column("version", sa.Integer),
)


def _hash(layout: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(layout, sort_keys=True).encode()).hexdigest()


def _seeded_layout(expected_hash: str) -> dict[str, Any] | None:
    layout = (
        op.get_bind()
        .execute(
            sa.select(_document_template.c.layout).where(_document_template.c.id == _TEMPLATE_ID)
        )
        .scalar_one_or_none()
    )
    return layout if layout is not None and _hash(layout) == expected_hash else None


def _save_layout(layout: dict[str, Any]) -> None:
    op.get_bind().execute(
        sa.update(_document_template)
        .where(_document_template.c.id == _TEMPLATE_ID)
        .values(layout=layout, version=_document_template.c.version + 1)
    )


def upgrade() -> None:
    op.add_column("warehouse", sa.Column("goods_in_instructions", sa.String(500), nullable=True))
    op.create_check_constraint(
        op.f(_CHECK),
        "warehouse",
        "goods_in_instructions IS NULL OR length(btrim(goods_in_instructions)) BETWEEN 1 AND 500",
    )
    if (layout := _seeded_layout(_OLD_HASH)) is not None:
        blocks = layout["sections"]["pre_grid"]
        blocks[_POSITION - 1]["width_pct"] = 32
        blocks.insert(_POSITION, _COLUMN)
        _save_layout(layout)


def downgrade() -> None:
    if (layout := _seeded_layout(_NEW_HASH)) is not None:
        blocks = layout["sections"]["pre_grid"]
        del blocks[_POSITION]
        blocks[_POSITION - 1]["width_pct"] = 100
        _save_layout(layout)
    op.drop_constraint(op.f(_CHECK), "warehouse", type_="check")
    op.drop_column("warehouse", "goods_in_instructions")
