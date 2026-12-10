"""BioBuzz scouting data points and how they roll up into team stats."""
from web.games import stats
from web.games.fields import (
    choice, counter, defense, multi, rating, section, tab, text, yesno,
)

NAME = 'BioBuzz'

START_POSITIONS = [('near', 'Near wall'), ('side', 'Side'), ('far', 'Far wall')]
CAN_LAUNCH = {'key': 'launch_type', 'values': ['flywheel', 'catapult', 'other']}
PROBLEMS = multi('problems', 'Problems',
                 [('no_show', 'No show'), ('died', 'Stopped working'),
                  ('tipped', 'Tipped over'), ('penalties', 'Penalties')],
                 help='Leave blank if all good', color='danger')

# --- Pit interview (one per robot) ---
ROBOT_SECTIONS = [
    section(
        'Drive',
        choice('drivetrain', 'Drivetrain', ['Swerve', 'Mecanum', 'Tank', 'Other'], short=''),
        rating('drive_speed', 'Speed', low='Slow', high='Very fast', short='Speed'),
    ),
    section(
        'Launching into a CELL',
        choice('launch_type', 'Launcher',
               [('none', "Can't launch"), 'Flywheel', 'Catapult', 'Other'],
               short='Launcher'),
        choice('launch_range', 'Where can they score from?',
               ['Close', 'Mid', 'Anywhere'], show_if=CAN_LAUNCH, short='Range'),
        multi('aiming', 'Aiming',
              [('apriltags', 'AprilTags on CELLs'), ('odometry', 'Odometry'),
               ('manual', 'Manual')],
              help='Tap all that apply', show_if=CAN_LAUNCH, short='Aim'),
    ),
    section(
        'Game pieces',
        multi('pieces', 'Which pieces can they handle?',
              [('pollen', 'POLLEN (small)'), ('nectar', 'NECTAR (big)')], short='Handles'),
        choice('capacity', 'How many can they hold at once?',
               [(str(n), str(n)) for n in range(5)], short='Holds'),
        multi('pickup_sources', 'Where do they pick up from?',
              [('floor', 'Floor'), ('flower', 'Bottom of FLOWER'),
               ('garden', 'GARDEN'), ('loading_zone', 'LOADING ZONE')],
              help='Tap all that apply', short='Pickup'),
    ),
    section(
        'Other skills',
        yesno('flower_top', 'Can place into the top of a FLOWER?', short='FLOWER top'),
        yesno('garden_push', 'Can push pieces into the GARDEN?', short='GARDEN push'),
        yesno('hive_guard', 'Has a guard so HIVE pieces don\'t land in the robot?',
              help='Catching falling pieces is a penalty', short='HIVE guard'),
    ),
    section(
        'Auto',
        multi('auto_start', 'Where can they start?', START_POSITIONS,
              help='Tap all that apply', short='Start'),
        yesno('auto_preloads', 'Scores preloaded pieces?', short='Preloads'),
        counter('auto_tips', 'TIPs they say they can get', 9, short='TIPs'),
        yesno('auto_park', 'Parks in the LOADING ZONE?', short='Park'),
    ),
    section(
        'Strategy',
        choice('role', 'Favorite role',
               ['Tipper', ('flower_closer', 'FLOWER closer'),
                ('garden_support', 'GARDEN / support'), 'Defense'], short='Role'),
        text('notes', 'Notes (optional)'),
    ),
]

# --- Match scouting (one per robot per match) ---
MATCH_TABS = [
    tab(
        'auton', 'Auto',
        section(
            'Start',
            choice('auton_start', 'Start position', START_POSITIONS),
            yesno('auton_leave', 'LEAVE (moved off the start)?'),
        ),
        section(
            'Scoring',
            counter('auton_preload_made', 'Preload POLLEN scored in CELL', 4),
            counter('auton_extra_collected', 'Extra pieces picked up', 8),
            counter('auton_extra_made', 'Extra pieces scored in CELL', 8),
        ),
        section(
            'Finish',
            yesno('auton_park', 'Parked in LOADING ZONE?'),
            choice('auton_outcome', 'How did auto go?',
                   ['Clean', 'Stalled', 'Collided', ('none', 'No auto')]),
        ),
    ),
    tab(
        'teleop', 'Teleop',
        section(
            'CELL launches',
            counter('teleop_cell_made', 'Made', 99, color='success', size='lg'),
            counter('teleop_cell_missed', 'Missed', 99, color='danger', size='lg'),
        ),
        section(
            'FLOWER and GARDEN',
            yesno('teleop_flower_pulled', 'Pulled pieces out of a FLOWER?'),
            counter('teleop_flower_placed', 'Pieces placed in a FLOWER', 30),
            counter('teleop_garden_pushed', 'Pieces pushed into GARDEN', 30),
        ),
    ),
    tab(
        'wrapup', 'Wrap-up',
        section(
            'End of match',
            yesno('teleop_park', 'Parked in LOADING ZONE?'),
            rating('teleop_driving', 'Driving', low='Slow / clumsy', high='Fast / smooth'),
            defense('teleop_defense', 'Defense'),
        ),
        section(
            'Anything else?',
            PROBLEMS,
            text('notes', 'Notes (optional)'),
        ),
    ),
]


# --- Team stats (analytics, team cards, match prep) ---

def counts_for_stats(row):
    """No-shows are reported as a problem, not averaged in as zeros."""
    return 'no_show' not in (row.get('problems') or [])


METRICS = [
    stats.average('auto_cells', 'Auto CELLs', 'auton_preload_made', 'auton_extra_made',
                  short='CELLs', confidence=True),
    stats.percent('auto_leave', 'LEAVE', 'auton_leave', short='Leave'),
    stats.percent('auto_park', 'Auto park', 'auton_park', short='Park'),
    stats.percent('auto_clean', 'Clean auto', 'auton_outcome', equals='clean', short='Clean'),
    # From the scoring guide: PARK 5, LEAVE 3, and a 20-point TIP takes about 8 pieces
    stats.points('auto_points', 'Auto points', {'auto_cells': 2.5, 'auto_park': 5, 'auto_leave': 3},
                 suffix=' pts', color='info'),
    stats.average('teleop_cells', 'Teleop CELLs', 'teleop_cell_made',
                  color='warning', confidence=True),
    stats.accuracy('teleop_accuracy', 'CELL accuracy', 'teleop_cell_made', 'teleop_cell_missed',
                   short='Accuracy'),
    stats.average('flower', 'FLOWER placed', 'teleop_flower_placed', color='success'),
    stats.average('garden', 'GARDEN pushed', 'teleop_garden_pushed', short='GARDEN pushed'),
    stats.percent('flower_pull', 'Pulled from FLOWER', 'teleop_flower_pulled',
                  short='Pulled from FLOWER'),
    stats.active_average('driving', 'Driving', 'teleop_driving', 5, suffix='/5'),
    stats.percent('end_park', 'End park', 'teleop_park'),
    # Strength averaged over every match, so a robot that rarely defends scores low
    stats.average('defense', 'Defense', 'teleop_defense', scale=3, suffix='/3',
                  color='primary', additive=False),
    stats.frequency('defense_freq', 'Defense played', 'teleop_defense', short='Played'),
    stats.active_average('defense_strength', 'Defense strength', 'teleop_defense', 3,
                         short='Strength when played', suffix='/3', confidence=True),
]

# What a robot can be good at. A team ranked well above its best place among
# the scouted robots at these is marked as a lucky bot (LuckService)
STRENGTHS = ['auto_points', 'teleop_cells', 'flower', 'garden', 'defense']

# Team card: (title, metric drawn as the bar, metrics listed under it, pit
# interview answers listed under those). No bar metric = lines of text only.
SUMMARY_BARS = [
    ('Auto', 'auto_points', ['auto_cells', 'auto_leave', 'auto_park', 'auto_clean'],
     ['auto_start', 'auto_preloads', 'auto_tips', 'auto_park']),
    ('Teleop CELLs', 'teleop_cells', ['teleop_accuracy'],
     ['launch_type', 'launch_range', 'aiming', 'capacity', 'pieces', 'pickup_sources']),
    ('FLOWER', 'flower', ['flower_pull', 'garden'], ['flower_top', 'garden_push']),
    ('Defense', 'defense', ['defense_freq', 'defense_strength'], []),
    ('Also', None, ['driving', 'end_park'], ['drivetrain', 'drive_speed', 'role', 'hive_guard']),
]

# Analytics table: (metric key, column heading)
DASHBOARD_COLUMNS = [
    ('auto_cells', 'Auto'), ('teleop_cells', 'Tele'), ('teleop_accuracy', 'Acc%'),
    ('flower', 'Flwr'), ('garden', 'Gdn'), ('driving', 'Drv'), ('defense_strength', 'Def'),
]
DASHBOARD_SORT = 'teleop_cells'  # the column the table opens sorted by, best first

# Match prep: side-by-side alliance comparison, the same four as the team card's bars
PREP_COLUMNS = [
    ('auto_points', 'Auto'), ('teleop_cells', 'CELLs'), ('flower', 'FLOWER'),
    ('defense', 'Defense'),
]

# Team page match history
HISTORY_COLUMNS = [
    stats.total('A-CELL', 'auton_preload_made', 'auton_extra_made'),
    stats.mark('Leave', 'auton_leave'),
    stats.value('Made', 'teleop_cell_made'),
    stats.value('Miss', 'teleop_cell_missed'),
    stats.value('Flwr', 'teleop_flower_placed'),
    stats.value('Gdn', 'teleop_garden_pushed'),
    stats.value('Drv', 'teleop_driving'),
    stats.value('Def', 'teleop_defense'),
    stats.mark('Park', 'teleop_park'),
    stats.labels('Issues', PROBLEMS),
]
