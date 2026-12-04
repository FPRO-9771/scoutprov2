"""add game scoring guide

Revision ID: b7c2f4a91d5e
Revises: 3a693e183962
Create Date: 2026-12-03 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7c2f4a91d5e'
down_revision = '3a693e183962'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('games', schema=None) as batch_op:
        batch_op.add_column(sa.Column('scoring_guide', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('games', schema=None) as batch_op:
        batch_op.drop_column('scoring_guide')
