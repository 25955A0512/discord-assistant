"""Persist private interactive form submissions."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "form_submissions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("scope", sa.String(100), nullable=False),
        sa.Column("template", sa.String(32), nullable=False),
        sa.Column("title", sa.String(45), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_form_scope_created", "form_submissions", ["scope", "created_at"])


def downgrade():
    op.drop_table("form_submissions")
