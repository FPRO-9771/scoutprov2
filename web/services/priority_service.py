from flask import current_app

from web.models.match import Match
from web.providers import get_provider


class PriorityService:
    """Priority highlighting for scouts based on a team's future matches.

    A team is "priority" if our team will play with or against them in a match that
    has not yet been completed (per the league's data provider). Also identifies our next upcoming match.
    """

    @staticmethod
    def get_priority_teams(event, team_number):
        """Map of {team_number: 'A'|'O'} for teams we'll meet in future matches.

        'A' = alliance partner in at least one future match (takes precedence).
        'O' = opponent only.
        """
        if not event or not team_number:
            return {}
        completed = PriorityService.get_completed_match_keys(event)
        roles = {}
        for m in PriorityService._our_matches(event, team_number):
            if m.external_key and m.external_key in completed:
                continue
            red = m.red_teams or []
            blue = m.blue_teams or []
            partners = red if team_number in red else blue
            opponents = blue if team_number in red else red
            for t in partners:
                if t != team_number:
                    roles[t] = 'A'
            for t in opponents:
                if roles.get(t) != 'A':
                    roles[t] = 'O'
        return roles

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
    def get_next_scouting_match(event, team_number):
        """Next uncompleted match (not ours) that contains at least one priority team.

        Useful for prompting scouts to catch matches where future partners/opponents
        are on the field. Returns {match, predicted_time, priority_count} or None.
        """
        if not event or not team_number:
            return None
        priority = set(PriorityService.get_priority_teams(event, team_number).keys())
        if not priority:
            return None

        matches = (
            Match.query
            .filter_by(event_id=event.id)
            .order_by(Match.number)
            .all()
        )
        candidates = [
            m for m in matches
            if team_number not in (m.red_teams or [])
            and team_number not in (m.blue_teams or [])
            and any(t in priority for t in (m.red_teams or []) + (m.blue_teams or []))
        ]
        result = PriorityService._first_uncompleted(event, candidates)
        if result:
            match = result['match']
            result['priority_count'] = sum(
                1 for t in (match.red_teams or []) + (match.blue_teams or [])
                if t in priority
            )
        return result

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
    def scouting_targets(event, team_number):
        """The teams we still have to play with or against, and the chances left to
        watch each before we first meet them:
        [{'number', 'partner_in': [match numbers], 'opponent_in': [...], 'watch': [schedule entries]}]."""
        upcoming = [s for s in PriorityService.schedule(event) if not s['played']]

        def teams(entry):
            return (entry['match'].red_teams or []) + (entry['match'].blue_teams or [])

        targets = {}
        for entry in upcoming:
            match = entry['match']
            if team_number not in teams(entry):
                continue
            partners = match.red_teams if team_number in (match.red_teams or []) else match.blue_teams
            for number in teams(entry):
                if number == team_number:
                    continue
                target = targets.setdefault(
                    number, {'number': number, 'partner_in': [], 'opponent_in': [], 'watch': []})
                target['partner_in' if number in partners else 'opponent_in'].append(match.number)
        for entry in upcoming:
            if team_number in teams(entry):
                continue
            for number in teams(entry):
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
