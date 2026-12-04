"""seed biobuzz scoring guide

Revision ID: c4e8a1b63f20
Revises: b7c2f4a91d5e
Create Date: 2026-12-04 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4e8a1b63f20'
down_revision = 'b7c2f4a91d5e'
branch_labels = None
depends_on = None

GAME_NAME = 'BioBuzz'

# Snapshot of scoring_guides/biobuzz.md at the time of this migration.
# Later edits to the guide belong in the admin Games page or a new migration.
GUIDE = """\
Robots launch **POLLEN** (small, yellow) and **NECTAR** (big, red or blue) into their HIVE's CELL. Enough pieces (about 8 POLLEN) and the HIVE tips. **HIVE TIPs are the big points** — 20 each, in auto or teleop.

## Auto

| Action | Points |
| --- | --: |
| HIVE TIP | 20 |
| PARK in the LOADING ZONE | 5 |
| LEAVE | 3 |

## Teleop

| Action | Points |
| --- | --: |
| HIVE TIP | 20 |
| PARK | 5 |
| Bottom NECTAR bonus | 5 per FLOWER |
| POLLEN or NECTAR in an owned FLOWER | 2 |
| POLLEN or NECTAR left in an upward CELL at the end | 2 |
| POLLEN or NECTAR in your GARDEN | 1 |

**Owning a FLOWER:** the alliance whose colour of NECTAR is on top owns it, and scores every piece inside. The Bottom NECTAR bonus goes to the alliance whose NECTAR is lowest in that FLOWER.

## Ranking points

| RP | How to earn it |
| --- | --- |
| SWARM | 16+ combined LEAVE + PARK points |
| POLLINATOR 1 | 4+ TIPs |
| POLLINATOR 2 | 7+ TIPs |
"""

games = sa.table(
    'games',
    sa.column('id', sa.Integer),
    sa.column('name', sa.String),
    sa.column('score_config', sa.JSON),
    sa.column('scoring_guide', sa.Text),
)


def _normalise(name):
    return ''.join(c for c in (name or '').lower() if c.isalnum())


def _biobuzz_rows(conn):
    rows = conn.execute(sa.select(games.c.id, games.c.name, games.c.scoring_guide)).fetchall()
    return [row for row in rows if _normalise(row.name) == _normalise(GAME_NAME)]


def upgrade():
    """Create the BioBuzz game if missing and give it a guide if it has none."""
    conn = op.get_bind()
    guide = GUIDE.strip()
    rows = _biobuzz_rows(conn)
    if not rows:
        conn.execute(games.insert().values(name=GAME_NAME, score_config=[], scoring_guide=guide))
        return
    for row in rows:
        if not (row.scoring_guide or '').strip():
            conn.execute(games.update().where(games.c.id == row.id).values(scoring_guide=guide))


def downgrade():
    """Clear the guide only where it is still the text this migration wrote."""
    conn = op.get_bind()
    for row in _biobuzz_rows(conn):
        if (row.scoring_guide or '').strip() == GUIDE.strip():
            conn.execute(games.update().where(games.c.id == row.id).values(scoring_guide=None))
