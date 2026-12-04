from collections import defaultdict

from flask import g

from web.games import stats as game_stats
from web.games.fields import combine, fields_in_tabs
from web.models.match import Match
from web.models.outcome import Outcome

STRONG_QUANTILE = 0.75  # highlight the top quarter of teams in each metric
MIN_TEAMS_TO_RANK = 4
UNRELIABLE_SHARE = 0.25  # warn when a team had a problem in this share of its scouted matches


class GameStatsService:
    """Team stats for games described by a web.games definition."""

    @staticmethod
    def event_stats(event, definition):
        """Per-team stats plus event-wide bests and highlight thresholds, once per request."""
        cache = g.setdefault('game_stats', {})
        if event.id not in cache:
            cache[event.id] = GameStatsService._compute(event, definition)
        return cache[event.id]

    @staticmethod
    def _compute(event, definition):
        matches = Match.query.filter_by(event_id=event.id).all()
        scheduled = defaultdict(int)
        for match in matches:
            for number in (match.red_teams or []) + (match.blue_teams or []):
                scheduled[number] += 1

        # Every scout's report, grouped by robot and match
        reports = defaultdict(lambda: defaultdict(list))
        outcomes = Outcome.query.filter(Outcome.match_id.in_([m.id for m in matches])).all()
        for outcome in outcomes:
            reports[outcome.team_id][outcome.match_id].append(outcome.scouting_data or {})

        # One row per match: scouts who watched the same robot are combined first
        fields = fields_in_tabs(definition.MATCH_TABS)
        numbers = {t.id: t.number for t in event.teams}
        teams = {}
        for team_id in set(numbers) | set(reports):
            by_match = reports.get(team_id, {})
            rows = [GameStatsService._match_row(by_match[match_id], fields, definition)
                    for match_id in sorted(by_match)]
            teams[team_id] = GameStatsService._team_stats(
                rows, definition, scheduled[numbers.get(team_id)])
            teams[team_id]['reports'] = sum(len(r) for r in by_match.values())
        best = {
            m['key']: max((t['values'][m['key']] or 0 for t in teams.values()), default=0)
            for m in definition.METRICS
        }
        strong_at = {m['key']: GameStatsService._strong_threshold(teams, m['key'])
                     for m in definition.METRICS}
        return {'teams': teams, 'best': best, 'strong_at': strong_at}

    @staticmethod
    def _strong_threshold(teams, key):
        values = sorted(v for t in teams.values() if (v := t['values'][key]))
        if len(values) < MIN_TEAMS_TO_RANK:
            return None
        return values[int(len(values) * STRONG_QUANTILE)]

    @staticmethod
    def _cells(stats, team_stats, columns):
        cells = []
        for key, _heading in columns:
            value = team_stats['values'][key] if team_stats else None
            threshold = stats['strong_at'][key]
            cells.append({
                'value': value,
                'confidence': team_stats['confidence'].get(key) if team_stats else None,
                'strong': bool(value and threshold and value >= threshold),
            })
        return cells

    @staticmethod
    def _match_row(reports, fields, definition):
        """The scouts' reports of one robot in one match, as one row.

        If they disagree on whether the robot took part (one says no-show, one
        recorded scores), the majority decides and a tie means it played; only
        the reports on that side are combined.
        """
        played = [r for r in reports if definition.counts_for_stats(r)]
        if len(played) * 2 >= len(reports):
            return combine(fields, played)
        return combine(fields, [r for r in reports if r not in played])

    @staticmethod
    def _team_stats(rows, definition, scheduled_matches):
        """Stats from one row per scouted match. Problem counts are matches, not reports."""
        played = [r for r in rows if definition.counts_for_stats(r)]
        problems = definition.PROBLEMS  # None for a game that doesn't record problems
        reported = [r.get(problems['key']) or [] for r in rows] if problems else []
        flags = [
            {'label': o['label'], 'count': n} for o in (problems['options'] if problems else [])
            if (n := sum(o['value'] in ticked for ticked in reported))
        ]
        troubled = sum(bool(ticked) for ticked in reported)
        return {
            'count': len(rows),
            'unreliable': bool(rows) and troubled / len(rows) >= UNRELIABLE_SHARE,
            'values': {m['key']: m['per_team'](played) for m in definition.METRICS},
            'confidence': {
                m['key']: game_stats.confidence(m['samples'](played), scheduled_matches)
                for m in definition.METRICS if m['confidence']
            },
            'flags': flags,
        }

    @staticmethod
    def _bar(metric, team, best):
        return {
            'label': metric['short'], 'title': metric['label'],
            'value': team['values'][metric['key']],
            'max': metric['scale'] or best[metric['key']] or 1,
            'suffix': metric['suffix'], 'color': metric['color'],
        }

    @staticmethod
    def team_summary(team, event, definition):
        """Bar groups and problem flags for one team card."""
        stats = GameStatsService.event_stats(event, definition)
        team_stats = stats['teams'].get(team.id)
        if not team_stats or not team_stats['count']:
            return None
        metrics = {m['key']: m for m in definition.METRICS}

        def bar(key):
            return GameStatsService._bar(metrics[key], team_stats, stats['best'])

        return {
            'count': team_stats['count'],
            'reports': team_stats['reports'],
            'groups': [{'title': title, 'bars': [bar(k) for k in keys]}
                       for title, keys in definition.SUMMARY_GROUPS],
            'flags': team_stats['flags'],
        }

    @staticmethod
    def dashboard_rows(event, definition):
        """One row per team for the analytics table, in DASHBOARD_COLUMNS order."""
        stats = GameStatsService.event_stats(event, definition)
        return [
            {'team': team,
             'cells': GameStatsService._cells(stats, stats['teams'][team.id],
                                              definition.DASHBOARD_COLUMNS),
             'match_count': stats['teams'][team.id]['count']}
            for team in sorted(event.teams, key=lambda t: t.number)
        ]

    @staticmethod
    def matchup(event, definition, red_teams, blue_teams):
        """Side-by-side alliance comparison for match prep, in PREP_COLUMNS order."""
        stats = GameStatsService.event_stats(event, definition)
        metrics = {m['key']: m for m in definition.METRICS}
        columns = definition.PREP_COLUMNS

        def alliance(name, color, teams):
            rows = []
            for team in teams:
                team_stats = stats['teams'].get(team.id)
                rows.append({
                    'team': team,
                    'cells': GameStatsService._cells(stats, team_stats, columns),
                    'unreliable': bool(team_stats and team_stats['unreliable']),
                })
            totals = []
            for index, (key, _heading) in enumerate(columns):
                values = [v for r in rows if (v := r['cells'][index]['value']) is not None]
                additive = metrics[key]['additive'] and values
                totals.append(round(sum(values), 1) if additive else None)
            return {'name': name, 'color': color, 'rows': rows, 'totals': totals}

        return {
            'columns': [heading for _key, heading in columns],
            'alliances': [alliance('Red', 'danger', red_teams),
                          alliance('Blue', 'primary', blue_teams)],
        }
