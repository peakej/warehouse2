"""Purchase order addresses side by side (DOC-49).

Revision ID: 20261226_0065
Revises: 20261226_0064
Create Date: 2026-12-27

Moves the invoice address up beside the supplier and delivery addresses on the
default purchase order, with the order details and delivery instructions in one
row below. As in 0063, the layout changes only while it is exactly the seeded
one, and the downgrade is guarded the same way.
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
revision: str = "20261226_0065"
down_revision: str | None = "20261226_0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEMPLATE_ID = uuid.UUID("fdea46c5-2e89-54fe-bff1-8d3ed580fae3")
_OLD_HASH = "616fb0491372bc86b4077e5e3b71fceccf8fc389f7476e97b773b92e7b2be637"
_NEW_HASH = "f9708083fc68a40e8ad8e7548e22fa8d28c1548c66d008c6c80e4c5d27643938"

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
    if (layout := _seeded_layout(_OLD_HASH)) is None:
        return
    supplier, deliver_to, details, gap, invoices, instructions, end = layout["sections"]["pre_grid"]
    reference, buyer, email, payment, terms, currency, status = details["blocks"]
    order = {**details, "width_pct": 32, "blocks": [reference, buyer, email, status]}
    money = {**details, "width_pct": 32, "blocks": [payment, terms, currency]}
    instructions["width_pct"] = 36
    layout["sections"]["pre_grid"] = [
        supplier,
        deliver_to,
        invoices,
        gap,
        order,
        money,
        instructions,
        end,
    ]
    _save_layout(layout)


def downgrade() -> None:
    if (layout := _seeded_layout(_NEW_HASH)) is None:
        return
    supplier, deliver_to, invoices, gap, order, money, instructions, end = layout["sections"][
        "pre_grid"
    ]
    reference, buyer, email, status = order["blocks"]
    details = {
        **order,
        "width_pct": 36,
        "blocks": [reference, buyer, email, *money["blocks"], status],
    }
    instructions["width_pct"] = 68
    layout["sections"]["pre_grid"] = [
        supplier,
        deliver_to,
        details,
        gap,
        invoices,
        instructions,
        end,
    ]
    _save_layout(layout)
