"""Add server-owned high value confirmation state.

Revision ID: 9b452d13a801
Revises: 6c8997bdff39
"""
from alembic import op
import sqlalchemy as sa

revision = "9b452d13a801"
down_revision = "6c8997bdff39"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("order_confirmations", sa.Column(
        "high_value_approved", sa.Boolean(), nullable=False, server_default=sa.false(),
    ))


def downgrade():
    op.drop_column("order_confirmations", "high_value_approved")
