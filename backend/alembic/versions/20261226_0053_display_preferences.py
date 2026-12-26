"""Replace COBALT and PETROL with the modern themes and add density.

Revision ID: 20261226_0053
Revises: 20261225_0052
Create Date: 2026-12-26

``app_user.theme`` now selects the colour set (``standard`` or
``colour-blind``); ``theme_mode`` still selects light or dark, which gives the
four ready-made themes. Existing non-null themes map to ``standard``; NULL rows
stay NULL. Adds the nullable ``app_user.density`` preference (``comfy`` or
``compact``).

Downgrade drops ``density``, maps both colour sets to ``cobalt`` and restores
the previous two-value theme constraint.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261226_0053"
down_revision: str | None = "20261225_0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_app_user_theme_allowed", "app_user", type_="check")
    op.execute("UPDATE app_user SET theme = 'standard' WHERE theme IS NOT NULL")
    # Dark was the default until now, so users who never chose keep it.
    op.execute("UPDATE app_user SET theme_mode = 'dark' WHERE theme_mode IS NULL")
    op.create_check_constraint(
        "ck_app_user_theme_allowed",
        "app_user",
        "theme IS NULL OR theme IN ('standard', 'colour-blind')",
    )
    op.add_column("app_user", sa.Column("density", sa.String(length=10), nullable=True))
    op.create_check_constraint(
        "ck_app_user_density_allowed",
        "app_user",
        "density IS NULL OR density IN ('comfy', 'compact')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_app_user_density_allowed", "app_user", type_="check")
    op.drop_column("app_user", "density")
    op.drop_constraint("ck_app_user_theme_allowed", "app_user", type_="check")
    op.execute("UPDATE app_user SET theme = 'cobalt' WHERE theme IS NOT NULL")
    op.create_check_constraint(
        "ck_app_user_theme_allowed",
        "app_user",
        "theme IS NULL OR theme IN ('cobalt', 'petrol')",
    )
