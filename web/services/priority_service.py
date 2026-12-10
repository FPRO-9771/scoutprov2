from collections import Counter

from flask import current_app

from web.models.match import Match
from web.providers import get_provider
from web.services.outcome_service import OutcomeService

# A team is thinly scouted until it has been watched in this many matches
TARGET_REPORTS = 2


def _teams(match):
    return (match.red_teams or []) + (match.blue_teams or [])


class PriorityService:
    """Who the scouts should watch next (`scouting_plan`), for the pages and Claude alike,
    from the teams we still have to play and how much has been scouted of each.
    Also our own next match, and which matches the league's data provider says are played.
    """

    @staticmethod
    def get_priority_teams(event, team_number):
        """Map of {team_number: 'A'|'O'} for teams we'll meet in future matches.

        'A' = alliance partner in at least one future match (takes precedence).
        'O' = opponent only.
        """
        if not event or not team_number:
            return {}
        return {t['number']: 'A' if t['partner_in'] else 'O'
                for t in PriorityService.scouting_targets(event, team_number)}

    @staticmethod
    def reports_by_team(event, scout_counts=None):
        """How many of its matches each team has been scouted in: {team_number: matches}.
        Two scouts on one match are one report. Pass OutcomeService.get_event_scout_counts
        when the page already has it."""
        if scout_counts is None:
            scout_counts = OutcomeService.get_event_scout_counts(event.id)
        return Counter(number for teams in scout_counts.values() for number in teams)

    @staticmethod
    def scouting_plan(event, team_number, scout_counts=None):
        """Who to scout next. A team is thin until it has TARGET_REPORTS reports. Thin teams
        we still have to play are tier 1, every other thin team is tier 2, and a team
        with enough reports is nobody's priority, even one we are about to play.

        {'target': TARGET_REPORTS,
         'teams': {number: {'reports', 'tier': 1, 2 or None, 'role': 'A', 'O' or None,
                            'meet_in': number of our next match with them, or None}},
         'matches': {match id: tier} for the unplayed matches worth scouting. 1 is a chance
             to watch a tier 1 team before we meet it; 2 has some other thin team in it,
         'next': the first of those, a tier 1 before any tier 2: {'match', 'predicted_time',
             'tier', 'teams': [the teams it is for, as above plus 'number']} or None,
         'caught_up': there are matches left to play and no thin team in any of them}
        """
        plan = {'target': TARGET_REPORTS, 'teams': {}, 'matches': {}, 'next': None, 'caught_up': False}
        if not event:
            return plan
        schedule = PriorityService.schedule(event)
        reports = PriorityService.reports_by_team(event, scout_counts)
        targets = {t['number']: t for t in PriorityService.scouting_targets(event, team_number, schedule)}

        teams = plan['teams']
        for number in {n for entry in schedule for n in _teams(entry['match'])}:
            target = targets.get(number)
            thin = reports[number] < TARGET_REPORTS and number != team_number    # we are never our own priority
            teams[number] = {
                'reports': reports[number],
                'tier': (1 if target else 2) if thin else None,
                'role': target and ('A' if target['partner_in'] else 'O'),
                'meet_in': target and min(target['partner_in'] + target['opponent_in']),
            }

        first = {}
        for entry in schedule:
            if entry['played']:
                continue
            match = entry['match']
            thin = [{'number': n, **teams[n]} for n in _teams(match) if n in teams and teams[n]['tier']]
            urgent = [t for t in thin if t['tier'] == 1 and match.number < t['meet_in']]
            if not thin:
                continue
            tier = 1 if urgent else 2
            plan['matches'][match.id] = tier
            first.setdefault(tier, {
                'match': match, 'predicted_time': entry['predicted_time'], 'tier': tier,
                'teams': sorted(urgent or thin, key=lambda t: (t['meet_in'] or 0, t['reports'], t['number'])),
            })
        plan['next'] = first.get(1) or first.get(2)
        plan['caught_up'] = not plan['matches'] and any(not entry['played'] for entry in schedule)
        return plan

    @staticmethod
    def get_next_match(event, team_number):
        """Next uncompleted match for the given team, with predicted start time.

        Returns {'match': Match, 'predicted_time': int|None} or None.
        """
        if not event or not team_number:
            return None
        return PriorityService._first_uncompleted(
            event, PriorityService._our_matches(event, team_number),
        )

    @staticmethod
    def schedule(event):
        """Every match of the event in order, with whether it has been played and
        its predicted start: [{'match': Match, 'played': bool, 'predicted_time': unix or None}]."""
        completed = PriorityService.get_completed_match_keys(event)
        ext_by_key = {m.key: m for m in PriorityService._ext_matches(event)}
        matches = Match.query.filter_by(event_id=event.id).order_by(Match.number).all()
        return [{
            'match': m,
            'played': bool(m.external_key and m.external_key in completed),
            'predicted_time': getattr(ext_by_key.get(m.external_key), 'scheduled_time', None),
        } for m in matches]

    @staticmethod
    def scouting_targets(event, team_number, schedule=None):
        """The teams we still have to play with or against, and the chances left to
        watch each before we first meet them:
        [{'number', 'partner_in': [match numbers], 'opponent_in': [...], 'watch': [schedule entries]}]."""
        if schedule is None:
            schedule = PriorityService.schedule(event)
        upcoming = [s for s in schedule if not s['played']]

        targets = {}
        for entry in upcoming:
            match = entry['match']
            if team_number not in _teams(match):
                continue
            partners = match.red_teams if team_number in (match.red_teams or []) else match.blue_teams
            for number in _teams(match):
                if number == team_number:
                    continue
                target = targets.setdefault(
                    number, {'number': number, 'partner_in': [], 'opponent_in': [], 'watch': []})
                target['partner_in' if number in partners else 'opponent_in'].append(match.number)
        for entry in upcoming:
            if team_number in _teams(entry['match']):
                continue
            for number in _teams(entry['match']):
                target = targets.get(number)
                if target and entry['match'].number < min(target['partner_in'] + target['opponent_in']):
                    target['watch'].append(entry)
        return list(targets.values())

    @staticmethod
    def get_completed_match_keys(event):
        """Set of external match keys the event has already finished playing."""
        if current_app.config.get('DEV_PRETEND_UNPLAYED'):
            return set()
        return {m.key for m in PriorityService._ext_matches(event) if m.completed} - {None}

    @staticmethod
    def schedule_freshness(event):
        """How current the event's schedule from the data provider is:
        {'fetched_at': unix time or None, 'failing': bool, 'source': name}, or
        None when the event has no provider data to speak of."""
        if not event or not event.external_key:
            return None
        provider = get_provider(event.league)
        if not provider.available:
            return None
        provider.get_event_matches(event.external_key)      # make sure it has been read
        return {**provider.freshness('get_event_matches', event.external_key),
                'source': provider.display_name}

    @staticmethod
    def _first_uncompleted(event, matches):
        """Return the first uncompleted match from the list, with predicted_time, or None."""
        completed = PriorityService.get_completed_match_keys(event)
        ext_by_key = {m.key: m for m in PriorityService._ext_matches(event)}
        for m in matches:
            if m.external_key and m.external_key in completed:
                continue
            ext = ext_by_key.get(m.external_key)
            return {
                'match': m,
                'predicted_time': ext.scheduled_time if ext else None,
            }
        return None

    @staticmethod
    def _our_matches(event, team_number):
        matches = (
            Match.query
            .filter_by(event_id=event.id)
            .order_by(Match.number)
            .all()
        )
        return [
            m for m in matches
            if team_number in (m.red_teams or []) or team_number in (m.blue_teams or [])
        ]

    @staticmethod
    def _ext_matches(event):
        """The event's matches per its data provider (cached). Empty if unavailable."""
        if not event or not event.external_key:
            return []
        return get_provider(event.league).get_event_matches(event.external_key)
