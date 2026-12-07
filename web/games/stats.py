"""Metric builders: how raw match scouting rows roll up into team stats.

A metric is a dict with a `per_team(rows)` function returning one number (or
None when there is nothing to report). `samples(rows)`, when present, returns
the per-match values behind it and is used for the confidence dots.
"""
import statistics


def _num(row, field):
    value = row.get(field)
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _mean(values):
    return round(sum(values) / len(values), 1) if values else None


def _percent(part, whole):
    return round(part / whole * 100) if whole else None


def confidence(values, scheduled_matches):
    """0-1 trust in an average: how many of the team's matches it covers (60%)
    and how consistent the values are (40%). None when there is nothing to judge."""
    n = len(values)
    if n == 0 or scheduled_matches == 0:
        return None
    frequency = min(n / scheduled_matches, 1.0)
    if n < 2:
        consistency = 0.3
    else:
        mean = sum(values) / n
        sd = statistics.stdev(values)
        if mean > 0:
            consistency = max(0.0, 1.0 - min(sd / mean, 1.0))
        else:
            consistency = 1.0 if sd == 0 else 0.0
    return round(0.6 * frequency + 0.4 * consistency, 3)


def _metric(key, label, per_team, short=None, suffix='', scale=None,
            color='primary', samples=None, confidence=False, additive=False, parts=None):
    """scale=None draws bars relative to the best team at the event; additive
    metrics can be summed across an alliance."""
    return {'key': key, 'label': label, 'short': short or label, 'suffix': suffix,
            'scale': scale, 'color': color, 'per_team': per_team,
            'samples': samples, 'confidence': confidence, 'additive': additive,
            'parts': parts}


def average(key, label, *fields, **extra):
    """Average per match of the sum of one or more counters (zeros count)."""
    def samples(rows):
        return [sum(_num(r, f) or 0 for f in fields) for r in rows]
    return _metric(key, label, lambda rows: _mean(samples(rows)), samples=samples,
                   **{'additive': True, **extra})


def active_average(key, label, field, scale, **extra):
    """Average of a rating, ignoring blanks and zeros (e.g. defense strength)."""
    def samples(rows):
        return [v for r in rows if (v := _num(r, field))]
    return _metric(key, label, lambda rows: _mean(samples(rows)),
                   samples=samples, scale=scale, **extra)


def percent(key, label, field, equals=True, **extra):
    """How often an answered question had the given answer."""
    def per_team(rows):
        answers = [r[field] for r in rows if r.get(field) is not None]
        return _percent(sum(a == equals for a in answers), len(answers))
    return _metric(key, label, per_team, suffix='%', scale=100, **extra)


def frequency(key, label, field, **extra):
    """How often a rating was above zero (e.g. played defense), over all matches."""
    def per_team(rows):
        return _percent(sum(bool(_num(r, field)) for r in rows), len(rows))
    return _metric(key, label, per_team, suffix='%', scale=100, **extra)


def accuracy(key, label, made, missed, **extra):
    """Made / attempted across every match."""
    def per_team(rows):
        hits = sum(_num(r, made) or 0 for r in rows)
        return _percent(hits, hits + sum(_num(r, missed) or 0 for r in rows))
    return _metric(key, label, per_team, suffix='%', scale=100, **extra)


def points(key, label, parts, **extra):
    """Points per match worked out from other metrics: `parts` is {metric key:
    points each}. A percent counts as that share of its points. List it after
    the metrics it uses."""
    return _metric(key, label, lambda rows: None, parts=parts, additive=True, **extra)


def points_from(metric, values, scales):
    """A points metric's value for one team, from its other `values`.
    `scales` is {metric key: scale}, e.g. 100 for a percent."""
    parts = metric['parts']
    if all(values[key] is None for key in parts):
        return None
    return round(sum(each * (values[key] or 0) / (scales[key] or 1)
                     for key, each in parts.items()), 1)


# --- Match history cells: label + function(row) -> display value ---

def total(label, *fields):
    return label, lambda row: sum(_num(row, f) or 0 for f in fields)


def value(label, field):
    return label, lambda row: '-' if row.get(field) is None else row[field]


def mark(label, field, equals=True):
    def cell(row):
        answer = row.get(field)
        return '-' if answer is None else ('✓' if answer == equals else '✗')
    return label, cell


def labels(label, field):
    """Selected options of a multi field, as text."""
    names = {o['value']: o['label'] for o in field['options']}
    return label, lambda row: ', '.join(names.get(v, v) for v in row.get(field['key']) or [])
