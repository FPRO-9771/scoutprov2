"""Rebuilt (FRC 2026) scouting data points and how they roll up into team stats.

The season is over; this keeps its scouting data readable through the same
screens as every other game. Field keys match the data already stored.
"""
from web.games import stats
from web.games.fields import choice, defense, rating, section, tab, yesno

NAME = 'Rebuilt'
PROBLEMS = None  # this game had no "problems" field

# --- Pit interview (one per robot) ---
ROBOT_SECTIONS = [
    section(
        'Robot build',
        choice('drive_system', 'Drive system', ['Tank', 'Swerve'], short=''),
        yesno('ground_intake', 'Ground intake?', short='Intake'),
        choice('shooter_system', 'Shooter', ['Fixed', 'Turret'], short=''),
        choice('climb', 'Climb', [('none', 'None'), ('L1', 'L1'), ('L2', 'L2'), ('L3', 'L3')],
               short='Climb'),
    ),
]


# --- Match scouting (one per robot per match) ---

def _fuel(key):
    return rating(key, 'Fuel scored', low="Didn't shoot", high='Overwhelming', minimum=0)


def _climb(key):
    return rating(key, 'Climb level', low='No climb', high='L3', minimum=0, maximum=3)


MATCH_TABS = [
    tab('auton', 'Auton', section('Auton', _fuel('auton_balls'), _climb('auton_climb'))),
    tab('teleop', 'Teleop', section('Teleop', _fuel('teleop_balls'),
                                    defense('teleop_defense', 'Defense'),
                                    _climb('teleop_climb'))),
]


# --- Team stats (analytics, team cards, match prep) ---

def counts_for_stats(row):
    return True


METRICS = [
    stats.active_average('auto_fuel', 'Auton fuel', 'auton_balls', 5,
                         short='Fuel', color='warning', confidence=True),
    stats.active_average('auto_climb', 'Auton climb', 'auton_climb', 3, short='Climb', color='info'),
    stats.active_average('teleop_fuel', 'Teleop fuel', 'teleop_balls', 5,
                         short='Fuel', color='warning', confidence=True),
    stats.active_average('teleop_climb', 'Teleop climb', 'teleop_climb', 3,
                         short='Climb', color='info'),
    stats.frequency('defense_freq', 'Defense played', 'teleop_defense',
                    short='Freq.', color='success'),
    stats.active_average('defense_strength', 'Defense strength', 'teleop_defense', 3,
                         short='Str.', color='success', confidence=True),
]

# What a robot can be good at. A team ranked well above its best place among
# the scouted robots at these is marked as a lucky bot (LuckService)
STRENGTHS = ['auto_fuel', 'teleop_fuel', 'teleop_climb', 'defense_strength']

# Team card: (title, metric drawn as the bar, metrics listed under it, pit
# interview answers listed under those)
SUMMARY_BARS = [
    ('Auton', 'auto_fuel', ['auto_climb'], []),
    ('Teleop', 'teleop_fuel', ['teleop_climb'], ['ground_intake', 'shooter_system', 'climb']),
    ('Defense', 'defense_strength', ['defense_freq'], ['drive_system']),
]

# Analytics table: (metric key, column heading)
DASHBOARD_COLUMNS = [
    ('auto_fuel', 'A-Fuel'), ('teleop_fuel', 'T-Fuel'), ('defense_strength', 'T-Def'),
]
DASHBOARD_SORT = 'teleop_fuel'  # the column the table opens sorted by, best first

# Match prep: side-by-side alliance comparison
PREP_COLUMNS = [
    ('auto_fuel', 'A-Fuel'), ('teleop_fuel', 'T-Fuel'), ('defense_freq', 'Def%'),
]

# Team page match history
HISTORY_COLUMNS = [
    stats.value('A-Fuel', 'auton_balls'),
    stats.value('A-Climb', 'auton_climb'),
    stats.value('T-Fuel', 'teleop_balls'),
    stats.value('T-Def', 'teleop_defense'),
    stats.value('T-Clmb', 'teleop_climb'),
]
