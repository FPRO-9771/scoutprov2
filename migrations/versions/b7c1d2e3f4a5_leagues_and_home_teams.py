"""leagues and home teams

Adds league to games and teams, makes team numbers unique per league, marks
home teams (FPRO, FPROTO), detaches users from teams, and removes the unused
Reefscape game if nothing references it.

Revision ID: b7c1d2e3f4a5
Revises: c4e8a1b63f20
Create Date: 2026-12-02 00:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'b7c1d2e3f4a5'
down_revision = 'c4e8a1b63f20'
branch_labels = None
depends_on = None

# SQLite reflects the initial migration's unnamed constraints with name=None;
# batch mode names them with this convention so they can be dropped.
NAMING = {
    'uq': 'uq_%(table_name)s_%(column_0_name)s',
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
}


def _unique_name(table, columns):
    for uc in sa.inspect(op.get_bind()).get_unique_constraints(table):
        if uc['column_names'] == columns:
            return uc['name'] or f'uq_{table}_{columns[0]}'
    return None


def _fk_name(table, column, referred):
    for fk in sa.inspect(op.get_bind()).get_foreign_keys(table):
        if fk['constrained_columns'] == [column]:
            return fk['name'] or f'fk_{table}_{column}_{referred}'
    return None


def upgrade():
    conn = op.get_bind()

    # --- games.league ---
    op.add_column('games', sa.Column('league', sa.String(length=10), nullable=True))
    conn.execute(sa.text("UPDATE games SET league = 'frc'"))
    # BioBuzz (seeded by c4e8a1b63f20) is the FTC game
    conn.execute(sa.text("UPDATE games SET league = 'ftc' WHERE lower(replace(name, ' ', '')) = 'biobuzz'"))
    with op.batch_alter_table('games') as batch:
        batch.alter_column('league', existing_type=sa.String(length=10), nullable=False)

    # --- teams.league, teams.is_home, unique (league, number) ---
    number_uq = _unique_name('teams', ['number'])
    op.add_column('teams', sa.Column('league', sa.String(length=10), nullable=True))
    op.add_column('teams', sa.Column('is_home', sa.Boolean(), nullable=True))
    conn.execute(sa.text("UPDATE teams SET league = 'frc', is_home = (number = 9771)"))
    with op.batch_alter_table('teams', naming_convention=NAMING) as batch:
        batch.alter_column('league', existing_type=sa.String(length=10), nullable=False)
        batch.alter_column('is_home', existing_type=sa.Boolean(), nullable=False)
        if number_uq:
            batch.drop_constraint(number_uq, type_='unique')
        batch.create_unique_constraint('uq_team_league_number', ['league', 'number'])

    # FPROTO, the FTC home team
    exists = conn.execute(sa.text(
        "SELECT 1 FROM teams WHERE league = 'ftc' AND number = 39391"
    )).first()
    if exists:
        conn.execute(sa.text("UPDATE teams SET is_home = :t WHERE league = 'ftc' AND number = 39391"),
                     {'t': True})
    else:
        conn.execute(sa.text(
            "INSERT INTO teams (league, number, name, is_home) VALUES ('ftc', 39391, 'FPROTO', :t)"
        ), {'t': True})

    # --- users: no longer tied to a team; usernames globally unique ---
    team_fk = _fk_name('users', 'team_id', 'teams')
    with op.batch_alter_table('users', naming_convention=NAMING) as batch:
        batch.drop_constraint('uq_user_team_username', type_='unique')
        if team_fk:
            batch.drop_constraint(team_fk, type_='foreignkey')
        batch.drop_column('team_id')
        batch.create_unique_constraint('uq_user_username', ['username'])

    # --- Reefscape: drop only if nothing references it ---
    for (game_id,) in conn.execute(sa.text("SELECT id FROM games WHERE name = 'Reefscape'")).all():
        events = conn.execute(sa.text("SELECT COUNT(*) FROM events WHERE game_id = :g"), {'g': game_id}).scalar()
        robots = conn.execute(sa.text("SELECT COUNT(*) FROM robots WHERE game_id = :g"), {'g': game_id}).scalar()
        if events or robots:
            print(f'NOTE: kept game Reefscape (id={game_id}) — referenced by '
                  f'{events} event(s) and {robots} robot record(s).')
        else:
            conn.execute(sa.text("DELETE FROM games WHERE id = :g"), {'g': game_id})


def downgrade():
    conn = op.get_bind()

    # FTC data can't be represented in the old schema (team numbers were globally unique)
    ftc_teams = conn.execute(sa.text(
        "SELECT COUNT(*) FROM teams WHERE league = 'ftc' AND NOT (number = 39391 AND is_home = :t)"
    ), {'t': True}).scalar()
    ftc_events = conn.execute(sa.text(
        "SELECT COUNT(*) FROM events WHERE game_id IN (SELECT id FROM games WHERE league = 'ftc')"
    )).scalar()
    if ftc_teams or ftc_events:
        raise RuntimeError('Cannot downgrade: FTC teams or events exist. Remove them first.')

    conn.execute(sa.text("DELETE FROM teams WHERE league = 'ftc'"))

    # users.team_id → FPRO
    with op.batch_alter_table('users') as batch:
        batch.drop_constraint('uq_user_username', type_='unique')
        batch.add_column(sa.Column('team_id', sa.Integer(), nullable=True))
    conn.execute(sa.text("UPDATE users SET team_id = (SELECT id FROM teams WHERE number = 9771)"))
    with op.batch_alter_table('users') as batch:
        batch.alter_column('team_id', existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key('users_team_id_fkey', 'teams', ['team_id'], ['id'])
        batch.create_unique_constraint('uq_user_team_username', ['team_id', 'username'])

    with op.batch_alter_table('teams') as batch:
        batch.drop_constraint('uq_team_league_number', type_='unique')
        batch.create_unique_constraint('teams_number_key', ['number'])
        batch.drop_column('is_home')
        batch.drop_column('league')

    with op.batch_alter_table('games') as batch:
        batch.drop_column('league')
