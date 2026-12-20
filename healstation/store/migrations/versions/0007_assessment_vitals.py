"""vital signs kept with each assessment

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assessments", sa.Column("vitals_enc", sa.LargeBinary()))


def downgrade() -> None:
    op.drop_column("assessments", "vitals_enc")
