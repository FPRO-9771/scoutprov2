"""BioBuzz scouting data points."""
from web.games.fields import (
    choice, counter, defense, multi, rating, section, tab, text, yesno,
)

NAME = 'BioBuzz'

START_POSITIONS = [('near', 'Near wall'), ('side', 'Side'), ('far', 'Far wall')]
CAN_LAUNCH = {'key': 'launch_type', 'values': ['flywheel', 'catapult', 'other']}

# --- Pit interview (one per robot) ---
ROBOT_SECTIONS = [
    section(
        'Drive',
        choice('drivetrain', 'Drivetrain', ['Swerve', 'Mecanum', 'Tank', 'Other']),
        rating('drive_speed', 'Speed', low='Slow', high='Very fast'),
    ),
    section(
        'Launching into a CELL',
        choice('launch_type', 'Launcher',
               [('none', "Can't launch"), 'Flywheel', 'Catapult', 'Other']),
        choice('launch_range', 'Where can they score from?',
               ['Close', 'Mid', 'Anywhere'], show_if=CAN_LAUNCH),
        multi('aiming', 'Aiming',
              [('apriltags', 'AprilTags on CELLs'), ('odometry', 'Odometry'),
               ('manual', 'Manual')],
              help='Tap all that apply', show_if=CAN_LAUNCH),
    ),
    section(
        'Game pieces',
        multi('pieces', 'Which pieces can they handle?',
              [('pollen', 'POLLEN (small)'), ('nectar', 'NECTAR (big)')]),
        choice('capacity', 'How many can they hold at once?',
               [(str(n), str(n)) for n in range(5)]),
        multi('pickup_sources', 'Where do they pick up from?',
              [('floor', 'Floor'), ('flower', 'Bottom of FLOWER'),
               ('garden', 'GARDEN'), ('loading_zone', 'LOADING ZONE')],
              help='Tap all that apply'),
    ),
    section(
        'Other skills',
        yesno('flower_top', 'Can place into the top of a FLOWER?'),
        yesno('garden_push', 'Can push pieces into the GARDEN?'),
        yesno('hive_guard', 'Has a guard so HIVE pieces don\'t land in the robot?',
              help='Catching falling pieces is a penalty'),
    ),
    section(
        'Auto',
        multi('auto_start', 'Where can they start?', START_POSITIONS,
              help='Tap all that apply'),
        yesno('auto_preloads', 'Scores preloaded pieces?'),
        counter('auto_tips', 'TIPs they say they can get', 9),
        yesno('auto_park', 'Parks in the LOADING ZONE?'),
    ),
    section(
        'Strategy',
        choice('role', 'Favorite role',
               ['Tipper', ('flower_closer', 'FLOWER closer'),
                ('garden_support', 'GARDEN / support'), 'Defense']),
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
            multi('problems', 'Problems',
                  [('no_show', 'No show'), ('died', 'Stopped working'),
                   ('tipped', 'Tipped over'), ('penalties', 'Penalties')],
                  help='Leave blank if all good', color='danger'),
            text('notes', 'Notes (optional)'),
        ),
    ),
]
