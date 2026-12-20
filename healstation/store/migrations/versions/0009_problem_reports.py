"""scrubbed, sealed snapshots for "report a problem with this assessment"

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "problem_reports",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_on", sa.Date(), nullable=False),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("snapshot_enc", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_problem_reports_created_on", "problem_reports", ["created_on"])


def downgrade() -> None:
    op.drop_index("ix_problem_reports_created_on", table_name="problem_reports")
    op.drop_table("problem_reports")
