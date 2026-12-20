"""follow-up date and outcome on cases; de-identified outcome rows for the quality figures

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cases", sa.Column("follow_up_on", sa.Date()))
    op.add_column("cases", sa.Column("outcome", sa.String(16)))
    op.add_column("cases", sa.Column("outcome_at", sa.DateTime()))
    op.add_column("cases", sa.Column("outcome_stat_id", sa.String(32)))
    op.create_index("ix_cases_follow_up_on", "cases", ["follow_up_on"])
    op.create_table(
        "outcome_stats",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("recorded_on", sa.Date(), nullable=False),
        sa.Column("week", sa.String(8), nullable=False),
        sa.Column("urgency", sa.String(8), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("age_band", sa.String(8), nullable=False),
        sa.Column("sex", sa.String(16), nullable=False),
        sa.Column("language", sa.String(8), nullable=False),
    )
    op.create_index("ix_outcome_stats_recorded_on", "outcome_stats", ["recorded_on"])


def downgrade() -> None:
    op.drop_index("ix_outcome_stats_recorded_on", table_name="outcome_stats")
    op.drop_table("outcome_stats")
    op.drop_index("ix_cases_follow_up_on", table_name="cases")
    for column in ("outcome_stat_id", "outcome_at", "outcome", "follow_up_on"):
        op.drop_column("cases", column)
