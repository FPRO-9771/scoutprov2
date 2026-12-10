"""team purple alliance

Marks the other purple teams, which scouts tag on the robot form.

Revision ID: e2f6a7b8c9d0
Revises: d1e5f6a7b8c9
Create Date: 2026-12-09 00:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'e2f6a7b8c9d0'
down_revision = 'd1e5f6a7b8c9'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('teams') as batch:
        batch.add_column(sa.Column('purple_alliance', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    with op.batch_alter_table('teams') as batch:
        batch.drop_column('purple_alliance')
