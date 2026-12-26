"""Delivery terms on suppliers and purchase orders (P2P-01, P2P-07).

Revision ID: 20261226_0063
Revises: 20261226_0062
Create Date: 2026-12-26

Adds the delivery terms agreed with a supplier and the terms on each purchase
order, and prints them on the default purchase order. Existing orders start
without terms. As in 0062, the layout changes only while it is exactly the
seeded one. The downgrade is guarded the same way and drops the terms.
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
revision: str = "20261226_0063"
down_revision: str | None = "20261226_0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEMPLATE_ID = uuid.UUID("fdea46c5-2e89-54fe-bff1-8d3ed580fae3")
_OLD_HASH = "5b6698166e8338b0bb985517edb02ee8a7abb0709454766155487797c3f4747b"
_NEW_HASH = "616fb0491372bc86b4077e5e3b71fceccf8fc389f7476e97b773b92e7b2be637"
_TABLES = ("supplier", "purchase_order")
# The terms go after the payment terms, in the order details column.
_COLUMN, _POSITION = 2, 4
_BLOCK: dict[str, Any] = {
    "font_family": "sans",
    "size_pt": 10,
    "bold": False,
    "italic": False,
    "align": "left",
    "colour": "#000000",
    "width_pct": 100,
    "position": "left",
    "visible_when": {"field": "delivery_terms", "op": "is_set", "value": None},
    "type": "field",
    "field": "delivery_terms",
    "label": None,
    "show_label": True,
    "format": None,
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
    for table in _TABLES:
        op.add_column(table, sa.Column("delivery_terms", sa.String(100), nullable=True))
        op.create_check_constraint(
            op.f(f"ck_{table}_delivery_terms_present"),
            table,
            "delivery_terms IS NULL OR length(btrim(delivery_terms)) BETWEEN 1 AND 100",
        )
    if (layout := _seeded_layout(_OLD_HASH)) is not None:
        layout["sections"]["pre_grid"][_COLUMN]["blocks"].insert(_POSITION, _BLOCK)
        _save_layout(layout)


def downgrade() -> None:
    if (layout := _seeded_layout(_NEW_HASH)) is not None:
        del layout["sections"]["pre_grid"][_COLUMN]["blocks"][_POSITION]
        _save_layout(layout)
    for table in reversed(_TABLES):
        op.drop_constraint(op.f(f"ck_{table}_delivery_terms_present"), table, type_="check")
        op.drop_column(table, "delivery_terms")
