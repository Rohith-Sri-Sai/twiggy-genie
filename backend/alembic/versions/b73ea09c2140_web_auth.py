"""Registered web users and hashed expiring bearer sessions.

Revision ID: b73ea09c2140
Revises: 9b452d13a801
"""
from alembic import op
import sqlalchemy as sa
revision = 'b73ea09c2140'
down_revision = '9b452d13a801'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('email', sa.String(254), nullable=True))
    op.add_column('users', sa.Column('password_hash', sa.Text(), nullable=True))
    op.add_column('users', sa.Column('address', sa.Text(), nullable=True))
    op.create_unique_constraint('uq_users_email', 'users', ['email'])
    op.create_table('auth_sessions',
        sa.Column('token_hash', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_auth_sessions_user_id', 'auth_sessions', ['user_id'])


def downgrade():
    op.drop_table('auth_sessions')
    op.drop_constraint('uq_users_email', 'users', type_='unique')
    for name in ('address', 'password_hash', 'email'):
        op.drop_column('users', name)
