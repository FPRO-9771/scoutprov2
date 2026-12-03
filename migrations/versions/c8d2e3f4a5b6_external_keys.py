"""external keys

Event and match keys no longer belong to one data source: renames
events.tba_event_key and matches.tba_match_key to external_key, and drops
teams.tba_key (providers build team keys from the team number).

Revision ID: c8d2e3f4a5b6
Revises: b7c1d2e3f4a5
Create Date: 2026-12-03 00:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'c8d2e3f4a5b6'
down_revision = 'b7c1d2e3f4a5'
branch_labels = None
depends_on = None

# SQLite reflects the initial migration's unnamed constraints with name=None;
# batch mode names them with this convention so they can be dropped.
NAMING = {'uq': 'uq_%(table_name)s_%(column_0_name)s'}


def _unique_name(table, column):
    for uc in sa.inspect(op.get_bind()).get_unique_constraints(table):
        if uc['column_names'] == [column]:
            return uc['name'] or f'uq_{table}_{column}'
    return None


def _rename_key(table, old, new, length):
    """Rename a unique key column, keeping its unique constraint named after it."""
    constraint = _unique_name(table, old)
    with op.batch_alter_table(table) as batch:
        batch.alter_column(old, new_column_name=new, existing_type=sa.String(length=length),
                           existing_nullable=True)
    # Postgres keeps the old auto-generated name (e.g. events_tba_event_key_key)
    if op.get_bind().dialect.name == 'postgresql' and constraint == f'{table}_{old}_key':
        op.execute(f'ALTER TABLE {table} RENAME CONSTRAINT {constraint} TO {table}_{new}_key')


def upgrade():
    _rename_key('events', 'tba_event_key', 'external_key', 50)
    _rename_key('matches', 'tba_match_key', 'external_key', 50)

    tba_key_uq = _unique_name('teams', 'tba_key')
    with op.batch_alter_table('teams', naming_convention=NAMING) as batch:
        if tba_key_uq:
            batch.drop_constraint(tba_key_uq, type_='unique')
        batch.drop_column('tba_key')


def downgrade():
    with op.batch_alter_table('teams') as batch:
        batch.add_column(sa.Column('tba_key', sa.String(length=20), nullable=True))
        batch.create_unique_constraint('teams_tba_key_key', ['tba_key'])
    # The cast keeps the concatenation portable (SQLite and Postgres)
    op.execute("UPDATE teams SET tba_key = 'frc' || CAST(number AS VARCHAR) WHERE league = 'frc'")

    _rename_key('matches', 'external_key', 'tba_match_key', 50)
    _rename_key('events', 'external_key', 'tba_event_key', 50)
