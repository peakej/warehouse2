"""Delivery terms picked from the Incoterms list (SIT-06).

Revision ID: 20261226_0064
Revises: 20261226_0063
Create Date: 2026-12-27

Seeds the 11 Incoterms 2020 rules and replaces the free-text delivery terms on
suppliers and purchase orders with a code, version and named place. Text that
starts with a listed code, such as "DAP Crewe, Incoterms 2020", is converted.
Anything else is printed when the migration runs and is not kept. The downgrade
writes the three values back as one text.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261226_0064"
down_revision: str | None = "20261226_0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VERSION = "2020"
# (code, name, transport mode, seller unloads)
_RULES = (
    ("EXW", "Ex Works", "ANY", False),
    ("FCA", "Free Carrier", "ANY", False),
    ("CPT", "Carriage Paid To", "ANY", False),
    ("CIP", "Carriage and Insurance Paid To", "ANY", False),
    ("DAP", "Delivered at Place", "ANY", False),
    ("DPU", "Delivered at Place Unloaded", "ANY", True),
    ("DDP", "Delivered Duty Paid", "ANY", False),
    ("FAS", "Free Alongside Ship", "SEA", False),
    ("FOB", "Free On Board", "SEA", False),
    ("CFR", "Cost and Freight", "SEA", False),
    ("CIF", "Cost, Insurance and Freight", "SEA", False),
)
# Table and the column that names a record to a person.
_TABLES = (("supplier", "code"), ("purchase_order", "document_number"))
_CHECKS = {
    "incoterm_complete": "(incoterm_code IS NULL) = (incoterm_version IS NULL)",
    "incoterm_location_present": (
        "incoterm_location IS NULL OR (incoterm_code IS NOT NULL "
        "AND length(btrim(incoterm_location)) BETWEEN 1 AND 100)"
    ),
}
_TEXT = re.compile(
    rf"\s*(?P<code>{'|'.join(rule[0] for rule in _RULES)})\b[\s,:-]*(?P<place>.*?)"
    r"[\s,]*\(?(?:incoterms\W*(?P<version>\d{4})?)?\)?\s*",
    re.IGNORECASE | re.DOTALL,
)


def _parse(text: str) -> tuple[str, str | None] | None:
    """The code and place in the text, or None when it is not a 2020 rule."""

    match = _TEXT.fullmatch(text)
    if match is None or match["version"] not in (None, _VERSION):
        return None
    return match["code"].upper(), match["place"].strip() or None


def upgrade() -> None:
    incoterm = op.create_table(
        "incoterm",
        sa.Column("code", sa.String(3), nullable=False),
        sa.Column("version", sa.String(4), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("transport_mode", sa.String(3), nullable=False),
        sa.Column("seller_unloads", sa.Boolean(), nullable=False),
        sa.Column("requires_named_place", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("code", "version", name=op.f("pk_incoterm")),
        sa.CheckConstraint("code ~ '^[A-Z]{3}$'", name=op.f("ck_incoterm_code_format")),
        sa.CheckConstraint("version ~ '^[0-9]{4}$'", name=op.f("ck_incoterm_version_format")),
        sa.CheckConstraint(
            "transport_mode IN ('ANY', 'SEA')", name=op.f("ck_incoterm_transport_mode_allowed")
        ),
    )
    op.bulk_insert(
        incoterm,
        [
            {
                "code": code,
                "version": _VERSION,
                "name": name,
                "transport_mode": mode,
                "seller_unloads": unloads,
                "requires_named_place": True,
                "is_active": True,
                "sort_order": position,
            }
            for position, (code, name, mode, unloads) in enumerate(_RULES, start=1)
        ],
    )
    connection = op.get_bind()
    for table, label in _TABLES:
        op.add_column(table, sa.Column("incoterm_code", sa.String(3), nullable=True))
        op.add_column(table, sa.Column("incoterm_version", sa.String(4), nullable=True))
        op.add_column(table, sa.Column("incoterm_location", sa.String(100), nullable=True))
        rows = connection.execute(
            sa.text(
                f"SELECT id, {label}, delivery_terms FROM {table} "
                f"WHERE delivery_terms IS NOT NULL ORDER BY {label}"
            )
        ).all()
        for record_id, name, text in rows:
            parsed = _parse(text)
            if parsed is None:
                print(f"Delivery terms not recognised, please choose again: {table} {name}: {text}")
                continue
            connection.execute(
                sa.text(
                    f"UPDATE {table} SET incoterm_code = :code, incoterm_version = :version, "
                    "incoterm_location = :place WHERE id = :id"
                ),
                {"code": parsed[0], "version": _VERSION, "place": parsed[1], "id": record_id},
            )
        op.create_foreign_key(
            op.f(f"fk_{table}_incoterm"),
            table,
            "incoterm",
            ["incoterm_code", "incoterm_version"],
            ["code", "version"],
            ondelete="RESTRICT",
        )
        for check, condition in _CHECKS.items():
            op.create_check_constraint(op.f(f"ck_{table}_{check}"), table, condition)
        op.drop_constraint(op.f(f"ck_{table}_delivery_terms_present"), table, type_="check")
        op.drop_column(table, "delivery_terms")


def downgrade() -> None:
    for table, _label in reversed(_TABLES):
        op.add_column(table, sa.Column("delivery_terms", sa.String(100), nullable=True))
        op.execute(
            f"UPDATE {table} SET delivery_terms = "
            "left(concat_ws(' ', incoterm_code, incoterm_location), 100) "
            "WHERE incoterm_code IS NOT NULL"
        )
        op.create_check_constraint(
            op.f(f"ck_{table}_delivery_terms_present"),
            table,
            "delivery_terms IS NULL OR length(btrim(delivery_terms)) BETWEEN 1 AND 100",
        )
        for check in _CHECKS:
            op.drop_constraint(op.f(f"ck_{table}_{check}"), table, type_="check")
        op.drop_constraint(op.f(f"fk_{table}_incoterm"), table, type_="foreignkey")
        for column in ("incoterm_location", "incoterm_version", "incoterm_code"):
            op.drop_column(table, column)
    op.drop_table("incoterm")
