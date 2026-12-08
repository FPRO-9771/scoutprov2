"""user email

The Google account a user may connect Claude to ScoutPro with (web/mcp).
Blank for everyone until set by hand.

Revision ID: d1e5f6a7b8c9
Revises: c8d2e3f4a5b6
Create Date: 2026-12-07 00:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'd1e5f6a7b8c9'
down_revision = 'c8d2e3f4a5b6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('email', sa.String(length=255), nullable=True))
        batch.create_unique_constraint('uq_users_email', ['email'])


def downgrade():
    with op.batch_alter_table('users') as batch:
        batch.drop_constraint('uq_users_email', type_='unique')
        batch.drop_column('email')
