"""spoken replies sealed in the case store

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "spoken_responses",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("case_id", sa.String(32), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assessment_id", sa.String(32), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_spoken_responses_case_id", "spoken_responses", ["case_id"])
    op.create_index("ix_spoken_responses_assessment_id", "spoken_responses", ["assessment_id"])
    op.create_index("ix_spoken_responses_expires_at", "spoken_responses", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_spoken_responses_expires_at", table_name="spoken_responses")
    op.drop_index("ix_spoken_responses_assessment_id", table_name="spoken_responses")
    op.drop_index("ix_spoken_responses_case_id", table_name="spoken_responses")
    op.drop_table("spoken_responses")
