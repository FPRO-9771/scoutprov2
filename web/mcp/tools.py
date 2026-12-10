"""What Claude can do in ScoutPro. Each tool is a thin wrapper over the same
services the pages use; a tool that changes anything says so (`writes=True`).

Events carry their league, so tools take an event id rather than a league.
"""
import re
import time
from datetime import datetime, timezone

from flask import current_app

from web.extensions import db
from web.games import GameNotSetUp, get_definition
from web.games.fields import badges, fields_in, fields_in_tabs, parse_form
from web.mcp.answers import ToolError, describe_fields, read_answers
from web.models.event import Event
from web.models.game import Game
from web.models.match import Match
from web.services.analytics_service import AnalyticsService
from web.services.game_stats_service import GameStatsService
from web.services.import_service import ImportService
from web.services.outcome_service import OutcomeService
from web.services.priority_service import TARGET_REPORTS, PriorityService
from web.services.robot_service import RobotService
from web.services.strength_service import StrengthService
from web.services.team_service import TeamService
from web.services.team_summary_service import TeamSummaryService
from web.services.user_service import UserService

TOOLS = {}

EVENT_ID = {'type': 'integer', 'description': 'Event id, from list_events'}
TEAM_NUMBER = {'type': 'integer', 'description': 'Team number, e.g. 9771'}
OUR_TEAM = {'type': 'integer', 'description': "Team to answer for. Leave out for our own team: "
                                               "the home team of the event's league"}
TEAM_NUMBERS = {'type': 'array', 'items': {'type': 'integer'},
                'description': 'Only these teams, e.g. [9771, 254]. Leave out for every team at the event'}
ANSWERS = {'type': 'object', 'description': 'Field key to value, as get_scouting_fields describes them. '
                                            'Only the fields given are changed; null blanks one.'}


EMAIL = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')


def tool(description, properties, optional=(), writes=False, lead_mentor=False):
    """Register a function as a tool. It is called as fn(user, **arguments).
    A `lead_mentor` tool is listed for, and answers, lead mentors only."""
    def register(fn):
        TOOLS[fn.__name__] = {
            'handler': fn,
            'lead_mentor': lead_mentor,
            'listing': {
                'name': fn.__name__,
                'description': description,
                'inputSchema': {'type': 'object', 'properties': properties,
                                'required': [k for k in properties if k not in optional]},
                'annotations': {'readOnlyHint': not writes},
            },
        }
        return fn
    return register


def may_use(entry, user):
    """Whether this user's AI is offered a tool: all of them, for a lead mentor."""
    return not entry['lead_mentor'] or user.email.lower() in current_app.config['LEAD_MENTOR_EMAILS']


# --- Reading ---

@tool('Events in ScoutPro, newest first, with the id the other tools take.',
      {'league': {'type': 'string', 'enum': ['frc', 'ftc'], 'description': 'Only this league'}},
      optional=['league'])
def list_events(user, league=None):
    query = Event.query.join(Game).order_by(Event.date.desc())
    if league:
        query = query.filter(Game.league == league)
    return [_event(e) for e in query]


@tool("An event's teams and match schedule, with how much of each has been scouted. "
      "The schedule is brought up to date from the league's data source first.",
      {'event_id': EVENT_ID})
def get_event(user, event_id):
    event = _get_event(event_id)
    ImportService.sync_schedule(event)
    pit_scouted = RobotService.get_scouted_status(event.id, event.game_id)
    counts = OutcomeService.get_event_scout_counts(event.id)
    matches = Match.query.filter_by(event_id=event.id).order_by(Match.number)
    return {
        **_event(event),
        'teams': [{'number': t.number, 'name': t.name, 'pit_scouted': pit_scouted.get(t.id, False)}
                  for t in sorted(event.teams, key=lambda t: t.number)],
        'matches': [{'number': m.number, 'red': m.red_teams, 'blue': m.blue_teams,
                     'reports_per_team': counts.get(m.id, {})} for m in matches],
        'schedule': _schedule_freshness(event),
    }


@tool("The questions on an event's pit (robot) form and match form: each field's key, "
      'type and allowed values. Read this before saving a report or interpreting one.',
      {'event_id': EVENT_ID})
def get_scouting_fields(user, event_id):
    definition = _definition(_get_event(event_id))
    return {
        'pit_report': describe_fields(definition.ROBOT_SECTIONS),
        'match_report': describe_fields([s for t in definition.MATCH_TABS for s in t['sections']]),
    }


@tool('Everything known about one team at an event: its rank here and at its other events '
      'this season (with how many teams were ranked there; null where it has not played yet), the pit report, stats averaged over its scouted matches, and each '
      "scout's match reports.",
      {'event_id': EVENT_ID, 'team_number': TEAM_NUMBER})
def get_team(user, event_id, team_number):
    event = _get_event(event_id)
    team = _get_team(event, team_number)
    definition = _definition(event)
    stats = GameStatsService.event_stats(event, definition)
    return {
        'number': team.number, 'name': team.name,
        **TeamSummaryService.standings(event.league, [team.number], event.external_key)[team.number],
        'pit_report': _pit_report(event, definition, team),
        'stats': _team_stats(stats, team),
        'metrics': _metrics(stats),
        'match_reports': [
            {'match': o.match.number, 'scout': o.user.username, 'answers': o.scouting_data,
             'saved': o.created_at.isoformat()}
            for o in AnalyticsService.get_team_outcomes(team.id, event.id)
        ],
    }


@tool('Stats for every team at an event as a table, for comparing teams or building a pick '
      'list: `rows` hold the values under `columns`, one row per scouted team. top_quarter_from '
      "is the value that puts a team in the event's top quarter for a metric; unreliable lists "
      'teams with problems in a quarter of their matches or more; not_scouted is [number, name]. '
      'Give team_numbers for just some teams; the top-quarter values still describe the whole event.',
      {'event_id': EVENT_ID, 'team_numbers': TEAM_NUMBERS}, optional=['team_numbers'])
def get_event_stats(user, event_id, team_numbers=None):
    event = _get_event(event_id)
    stats = GameStatsService.event_stats(event, _definition(event))
    keys = list(stats['metrics'])
    scouted, not_scouted = [], []
    for team in _teams(event, team_numbers):
        found = _team_stats(stats, team)
        (scouted if found['matches_scouted'] else not_scouted).append((team, found))
    return _without_empty({
        'metrics': _metrics(stats),
        'top_quarter_from': {k: _rounded(v) for k, v in stats['strong_at'].items() if v},
        'columns': ['number', 'name', 'matches_scouted', *keys],
        'rows': [[t.number, t.name, found['matches_scouted'], *(found['values'][k] for k in keys)]
                 for t, found in scouted],
        'problems': {t.number: found['problems'] for t, found in scouted if 'problems' in found},
        'unreliable': [t.number for t, found in scouted if found.get('unreliable')],
        'not_scouted': [[t.number, t.name] for t, _found in not_scouted],
    }, keep=('rows',))


@tool("Every pit report at an event as a table: `rows` hold each scouted team's answers "
      'under `columns` (the field keys of get_scouting_fields). not_scouted is [number, name]. '
      'Give team_numbers for just some teams, such as the robots in our next matches or '
      'the candidates for an alliance. Use this rather than get_team once per team.',
      {'event_id': EVENT_ID, 'team_numbers': TEAM_NUMBERS}, optional=['team_numbers'])
def get_pit_reports(user, event_id, team_numbers=None):
    event = _get_event(event_id)
    keys = [f['key'] for f in fields_in(_definition(event).ROBOT_SECTIONS)]
    robots = RobotService.get_event_robots(event)
    teams = _teams(event, team_numbers)
    return {
        'columns': ['number', 'name', *keys],
        'rows': [[t.number, t.name, *((robots[t.id].scouting_data or {}).get(k) for k in keys)]
                 for t in teams if t.id in robots],
        'not_scouted': [[t.number, t.name] for t in teams if t.id not in robots],
    }


@tool("Every team's rank at an event as a table, best first, from the league's data source "
      '(null until the event has played matches). with_history adds other_events: every other '
      'event this season that any of these teams is in, oldest first, each with `teams` (how '
      'many were ranked there, so a rank can be read as "6th of 37") and `ranks` as team number '
      'to rank there (null where it has not played yet). The first such call for an event is slow.',
      {'event_id': EVENT_ID,
       'with_history': {'type': 'boolean', 'description': "Include the teams' other events this season"}},
      optional=['with_history'])
def get_event_rankings(user, event_id, with_history=False):
    event = _get_event(event_id)
    teams = sorted(event.teams, key=lambda t: t.number)
    standings = TeamSummaryService.standings(
        event.league, [t.number for t in teams], event.external_key, history=bool(with_history))
    rows = sorted(([standings[t.number]['rank'], t.number, t.name] for t in teams),
                  key=lambda r: (r[0] is None, r[0] or 0))
    answer = {'columns': ['rank', 'number', 'name'], 'rows': rows}
    if with_history:
        events = {}
        for team in teams:
            for e in standings[team.number]['season_events']:
                found = events.setdefault((e['date'] or '', e['name']), {
                    **{k: e[k] for k in ('name', 'date', 'teams') if k in e}, 'ranks': {}})
                found['ranks'][team.number] = e['rank']
        answer['other_events'] = [events[key] for key in sorted(events)]
    return answer


@tool('How strong each team has looked this season, for sizing up a field or a rival: one row '
      'per team per event it has played, from the league\'s data source. `event` is a position '
      'in `events` (each with how many teams were ranked there; `here` marks this event). '
      'record is wins-losses-ties. avg_score is the average score of the alliances the team '
      'played on, so it flatters a weak robot with strong partners; opr estimates the points '
      'per match the team itself accounted for (opr_auto and opr_teleop are its parts) and is '
      'the better guide to a tough opponent, though not every source has it. The first call '
      'for an event is slow.',
      {'event_id': EVENT_ID, 'team_numbers': TEAM_NUMBERS}, optional=['team_numbers'])
def get_field_strength(user, event_id, team_numbers=None):
    event = _get_event(event_id)
    teams = _teams(event, team_numbers)
    seasons = StrengthService.season(event.league, [t.number for t in teams], event.external_key)
    played = [(t, row) for t in teams for row in seasons[t.number] if row['standing']]
    events = {}
    for _team, row in sorted(played, key=lambda p: (p[1]['event'].start_date is None,
                                                    p[1]['event'].start_date, p[1]['event'].name)):
        e = row['event']
        events.setdefault(e.key, _without_empty({
            'name': e.name, 'date': e.start_date and e.start_date.isoformat(),
            'teams': row['teams'], 'here': row['here']}))
    position = {key: index for index, key in enumerate(events)}
    extras = list(dict.fromkeys(k for _team, row in played for k in row['standing'].extras))
    with_results = {t.id for t, _row in played}

    def values(team, row):
        standing, rating = row['standing'], row['rating']
        record = [standing.wins, standing.losses, standing.ties]
        return [team.number, position[row['event'].key], standing.rank,
                None if None in record else '-'.join(map(str, record)),
                _rounded(standing.ranking_points), _rounded(standing.avg_score),
                *(_rounded(standing.extras.get(k)) for k in extras),
                *(_rounded(rating and getattr(rating, part), 1) for part in ('total', 'auto', 'teleop'))]

    return _without_empty({
        'events': list(events.values()),
        'columns': ['number', 'event', 'rank', 'record', 'ranking_points', 'avg_score', *extras,
                    'opr', 'opr_auto', 'opr_teleop'],
        'rows': [values(team, row) for team, row in played],
        'names': {t.number: t.name for t in teams},
        'no_results': [t.number for t in teams if t.id not in with_results],
    }, keep=('rows',))


@tool("A team's next unplayed match: when it starts, which alliance the team is on, its "
      'partners and its opponents. Times are UTC. Follow with get_match for the detail.',
      {'event_id': EVENT_ID, 'team_number': OUR_TEAM}, optional=['team_number'])
def get_next_match(user, event_id, team_number=None):
    event = _get_event(event_id)
    number = _our_team(event, team_number).number
    ImportService.sync_schedule(event)
    answer = {'team': number, 'now': _utc(time.time()), 'schedule': _schedule_freshness(event)}
    found = PriorityService.get_next_match(event, number)
    if not found:
        scheduled = Match.query.filter_by(event_id=event.id).count()
        return {**answer, 'match': None,
                'why': f'Team {number} has no match left to play' if scheduled
                       else 'No match schedule has been published for this event yet'}
    match = found['match']
    ours = 'red' if number in (match.red_teams or []) else 'blue'
    partners, opponents = ((match.red_teams, match.blue_teams) if ours == 'red'
                           else (match.blue_teams, match.red_teams))
    return {**answer, 'match': match.number, **_when(found['predicted_time']), 'alliance': ours,
            'partners': [n for n in partners or [] if n != number], 'opponents': opponents or []}


@tool('Match prep: both alliances of one match side by side. For each team its rank, other '
      'events this season, pit report and scouted stats; for each alliance the totals of the stats that '
      'add up. Times are UTC.',
      {'event_id': EVENT_ID, 'match_number': {'type': 'integer', 'description': 'Qualification match number'}})
def get_match(user, event_id, match_number):
    event = _get_event(event_id)
    ImportService.sync_schedule(event)
    entry = next((s for s in PriorityService.schedule(event) if s['match'].number == match_number), None)
    if not entry:
        raise ToolError(f'{event.name} has no match {match_number}')
    match, definition = entry['match'], _definition(event)
    stats = GameStatsService.event_stats(event, definition)
    red = TeamService.get_by_numbers(event.league, match.red_teams or [])
    blue = TeamService.get_by_numbers(event.league, match.blue_teams or [])
    standings = TeamSummaryService.standings(
        event.league, [t.number for t in red + blue], event.external_key)
    matchup = GameStatsService.matchup(event, definition, red, blue)
    keys = [key for key, _heading in definition.PREP_COLUMNS]

    def alliance(teams, compared):
        return {
            'totals': {k: t['value'] for k, t in zip(keys, compared['totals']) if t['value'] is not None},
            'teams': [{'number': t.number, 'name': t.name, **standings[t.number],
                       'pit_report': _pit_report(event, definition, t, answers=False),
                       'stats': _team_stats(stats, t)} for t in teams],
        }

    return {
        'match': match.number, 'played': entry['played'], **_when(entry['predicted_time']),
        'now': _utc(time.time()), 'metrics': _metrics(stats),
        'red': alliance(red, matchup['alliances'][0]),
        'blue': alliance(blue, matchup['alliances'][1]),
    }


@tool('Who to scout next. We want every team watched in at least reports_wanted matches. '
      '"teams" are the ones a team still has to play with or against: those still short of '
      'that first, soonest meeting first, with the matches left to watch them in before we '
      'meet. "other_thin_teams" are the rest of the event still short of it, which matter '
      'less than any thin team we are about to play. Times are UTC.',
      {'event_id': EVENT_ID, 'team_number': OUR_TEAM}, optional=['team_number'])
def get_scouting_priorities(user, event_id, team_number=None):
    event = _get_event(event_id)
    number = _our_team(event, team_number).number
    ImportService.sync_schedule(event)
    plan = PriorityService.scouting_plan(event, number)['teams']
    pit_scouted = RobotService.get_scouted_status(event.id, event.game_id)
    targets = PriorityService.scouting_targets(event, number)
    others = sorted((team['reports'], n) for n, team in plan.items() if team['tier'] == 2)
    known = {t.number: t for t in TeamService.get_by_numbers(
        event.league, [t['number'] for t in targets] + [n for _, n in others])}

    def name(team_number):
        return known[team_number].name if team_number in known else None

    def row(target):
        team = known.get(target['number'])
        return {
            'number': target['number'], 'name': name(target['number']),
            'matches_scouted': plan[target['number']]['reports'],
            'pit_scouted': bool(team and pit_scouted.get(team.id)),
            'partner_in': target['partner_in'], 'opponent_in': target['opponent_in'],
            'can_watch_in': [{'match': w['match'].number, **_when(w['predicted_time'])}
                             for w in target['watch']],
        }

    rows = sorted(map(row, targets), key=lambda r: (
        r['matches_scouted'] >= TARGET_REPORTS, min(r['partner_in'] + r['opponent_in']),
        r['matches_scouted'], r['pit_scouted']))
    return {'team': number, 'now': _utc(time.time()), 'schedule': _schedule_freshness(event),
            'reports_wanted': TARGET_REPORTS, 'teams': rows,
            'other_thin_teams': [{'number': n, 'name': name(n), 'matches_scouted': reports}
                                 for reports, n in others]}


# --- Writing ---

@tool("Add to or correct a team's pit (robot) report. The report is shared by all scouts.",
      {'event_id': EVENT_ID, 'team_number': TEAM_NUMBER, 'answers': ANSWERS}, writes=True)
def save_pit_report(user, event_id, team_number, answers):
    event = _get_event(event_id)
    team = _get_team(event, team_number)
    fields = fields_in(_definition(event).ROBOT_SECTIONS)
    changed = read_answers(fields, answers)
    robot = RobotService.get_robot(team.id, event.game_id)
    data = {**(robot.scouting_data if robot else parse_form(fields, {})), **changed}
    RobotService.save_robot(team.id, event.game_id, data)
    return {'saved': True, 'team': team.number, 'answers': data}


@tool('Save your own report on one robot in one match (created if you have none, '
      "otherwise updated). Other scouts' reports of the same robot are not touched.",
      {'event_id': EVENT_ID, 'match_number': {'type': 'integer', 'description': 'Qualification match number'},
       'team_number': TEAM_NUMBER, 'answers': ANSWERS}, writes=True)
def save_match_report(user, event_id, match_number, team_number, answers):
    event = _get_event(event_id)
    match = Match.query.filter_by(event_id=event.id, number=match_number).first()
    if not match:
        raise ToolError(f'{event.name} has no match {match_number}')
    if team_number not in (match.red_teams or []) + (match.blue_teams or []):
        raise ToolError(f'Team {team_number} is not in match {match_number}')
    team = _get_team(event, team_number)
    fields = fields_in_tabs(_definition(event).MATCH_TABS)
    changed = read_answers(fields, answers)
    outcome = OutcomeService.get_outcome(match.id, team.id, user.id)
    data = {**(outcome.scouting_data if outcome else parse_form(fields, {})), **changed}
    OutcomeService.save_outcome(match.id, team.id, user.id, data)
    return {'saved': True, 'match': match.number, 'team': team.number,
            'scout': user.username, 'answers': data}


# --- Who can connect (lead mentors only) ---

@tool('Everyone with a ScoutPro name, and the Google address of those who can connect their AI.',
      {}, lead_mentor=True)
def list_users(user):
    return [{'name': u.username, **({'email': u.email} if u.email else {})}
            for u in UserService.get_all()]


@tool("Let someone connect their AI to ScoutPro, by giving their ScoutPro name their Google "
      "account's address; or take that away, with an empty email. Ends or changes their access at once.",
      {'name': {'type': 'string', 'description': 'Their ScoutPro name, as list_users gives it'},
       'email': {'type': 'string', 'description': 'The address they sign in to Google with. '
                                                  '"" takes their access away'}},
      writes=True, lead_mentor=True)
def set_user_email(user, name, email):
    target = UserService.find(name)
    if not target:
        raise ToolError(f'No one in ScoutPro is called "{name}". list_users has every name; '
                        'someone new gets one by signing in to ScoutPro once.')
    if target.id == user.id:
        raise ToolError('That is you. Your own address is changed by another lead mentor, '
                        'so you cannot lock yourself out.')
    email = str(email).strip().lower()
    if email and not EMAIL.fullmatch(email):
        raise ToolError(f'"{email}" is not an email address')
    holder = UserService.get_by_email(email) if email else None
    if holder and holder.id != target.id:
        raise ToolError(f'{email} already belongs to {holder.username}')
    before = target.email
    UserService.set_email(target, email)
    return {'saved': True, 'name': target.username, 'email': target.email, 'was': before}


# --- Helpers ---

def _get_event(event_id):
    event = db.session.get(Event, event_id)
    if not event:
        raise ToolError(f'No event {event_id}. list_events shows the ids.')
    return event


def _get_team(event, number):
    team = TeamService.get_by_number(event.league, number)
    if not team or team not in event.teams:
        raise ToolError(f'Team {number} is not at {event.name}')
    return team


def _teams(event, numbers=None):
    """The event's teams in number order: all of them, or only those asked for."""
    teams = sorted(event.teams, key=lambda t: t.number)
    if numbers is None:
        return teams
    if not isinstance(numbers, list) or not numbers:
        raise ToolError('team_numbers must be a list of team numbers')
    missing = sorted(set(numbers) - {t.number for t in teams}, key=str)
    if missing:
        raise ToolError(f'Not at {event.name}: {", ".join(map(str, missing))}')
    return [t for t in teams if t.number in numbers]


def _our_team(event, number):
    """The team a question is about: the one named, else the league's home team."""
    if number:
        return _get_team(event, number)
    home = [t for t in TeamService.get_home_teams() if t.league == event.league]
    if len(home) != 1:
        raise ToolError(f'Say which team: give team_number ({event.league.upper()} has '
                        f'{len(home) or "no"} home teams).')
    return _get_team(event, home[0].number)


def _pit_report(event, definition, team, answers=True):
    """A team's pit report: the answers as saved, and as the short lines the pages show."""
    robot = RobotService.get_robot(team.id, event.game_id)
    data = (robot and robot.scouting_data) or {}
    return robot and _without_empty({
        'answers' if answers else 'notes': robot.scouting_data if answers else data.get('notes'),
        'summary': [b['text'] for b in badges(definition.ROBOT_SECTIONS, data)],
    }, keep=('summary',))


def _utc(unix):
    return datetime.fromtimestamp(unix, timezone.utc).isoformat(timespec='seconds')


def _when(unix):
    """A predicted start, and how far off it is (negative once it has passed)."""
    if not unix:
        return {'starts_at': None}
    return {'starts_at': _utc(unix), 'starts_in_minutes': round((unix - time.time()) / 60)}


def _schedule_freshness(event):
    """Where the match times came from and when they were last read."""
    fresh = PriorityService.schedule_freshness(event)
    return fresh and {'source': fresh['source'], 'failing': fresh['failing'],
                      'read_at': fresh['fetched_at'] and _utc(fresh['fetched_at'])}


def _definition(event):
    try:
        return get_definition(event.game)
    except GameNotSetUp as e:
        raise ToolError(str(e)) from None


def _event(event):
    return {'id': event.id, 'name': event.name, 'league': event.league, 'game': event.game.name,
            'location': event.location, 'date': event.date and event.date.isoformat()}


def _metrics(stats):
    """What each stat key means, once per answer rather than once per team."""
    return {key: m['label'] + (f" ({m['suffix'].strip()})" if m['suffix'] else '')
            for key, m in stats['metrics'].items()}


def _team_stats(stats, team):
    team_stats = stats['teams'].get(team.id)
    if not team_stats or not team_stats['count']:
        return {'matches_scouted': 0}
    return _without_empty({
        'matches_scouted': team_stats['count'],
        'unreliable': team_stats['unreliable'],
        'problems': {f['label']: f['count'] for f in team_stats['flags']},
        'values': {k: _rounded(v) for k, v in team_stats['values'].items()},
        'top_quarter': [k for k, v in team_stats['values'].items()
                        if v and stats['strong_at'][k] and v >= stats['strong_at'][k]],
    })


def _rounded(value, places=2):
    return value if value is None else round(value, places)


def _without_empty(answer, keep=()):
    """Leave out what says nothing (false, null, an empty list or map), to keep answers short."""
    return {k: v for k, v in answer.items() if k in keep or v or (v == 0 and v is not False)}
