"""Supplier part numbers on product suppliers and purchase orders (P2I-36).

Revision ID: 20261226_0061
Revises: 20261226_0059
Create Date: 2026-12-26

Adds what a supplier calls a product to the supplier link and to each purchase
order line, and prints it under the description on the default purchase order.
Lines already saved have none. As in 0055, a template someone has edited is
kept: the layout changes only while it is exactly the seeded one, which is
recognised by its hash. The downgrade is guarded the same way and drops the
part numbers.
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
revision: str = "20261226_0061"
down_revision: str | None = "20261226_0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEMPLATE_ID = uuid.UUID("fdea46c5-2e89-54fe-bff1-8d3ed580fae3")
_OLD_HASH = "16789a6b3a800828fe7da4ac3b7dd3c5dbc6b0521bb3c37c3fb5097d47bf0eb6"
_NEW_HASH = "cbf9a6a0dbd140a417992b0d634ae5081b8798f535430b38e6465b1b5bb5ee07"
_OLD_COLUMN = {"field": "product_description", "label": None}
_NEW_COLUMN = {"field": "description_and_part_number", "label": "Description"}
_CHECK = "ck_item_supplier_supplier_part_number_present"

_document_template = sa.table(
    "document_template",
    sa.column("id", postgresql.UUID(as_uuid=True)),
    sa.column("layout", postgresql.JSONB),
    sa.column("version", sa.Integer),
)


def _hash(layout: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(layout, sort_keys=True).encode()).hexdigest()


def _swap_column(expected_hash: str, old: dict[str, Any], new: dict[str, Any]) -> None:
    """Change one column of the seeded layout, leaving an edited template alone."""
    is_seeded = _document_template.c.id == _TEMPLATE_ID
    connection = op.get_bind()
    layout = connection.execute(
        sa.select(_document_template.c.layout).where(is_seeded)
    ).scalar_one_or_none()
    if layout is None or _hash(layout) != expected_hash:
        return
    for block in layout["sections"]["grid"]:
        for column in block.get("columns", []):
            if column["field"] == old["field"]:
                column.update(new)
    connection.execute(
        sa.update(_document_template)
        .where(is_seeded)
        .values(layout=layout, version=_document_template.c.version + 1)
    )


def upgrade() -> None:
    for table in ("item_supplier", "purchase_order_line"):
        op.add_column(table, sa.Column("supplier_part_number", sa.String(60), nullable=True))
    op.create_check_constraint(
        op.f(_CHECK),
        "item_supplier",
        "supplier_part_number IS NULL OR length(btrim(supplier_part_number)) BETWEEN 1 AND 60",
    )
    _swap_column(_OLD_HASH, _OLD_COLUMN, _NEW_COLUMN)


def downgrade() -> None:
    _swap_column(_NEW_HASH, _NEW_COLUMN, _OLD_COLUMN)
    op.drop_constraint(op.f(_CHECK), "item_supplier", type_="check")
    for table in ("purchase_order_line", "item_supplier"):
        op.drop_column(table, "supplier_part_number")
