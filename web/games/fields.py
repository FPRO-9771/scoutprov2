"""Field builders and form parsing for game-specific scouting forms.

Every field is a plain dict so game definitions stay declarative and the
templates can render any game without game-specific markup.
"""

NOTE_MAX_LENGTH = 500


def _options(options):
    """Accept 'Label' or ('value', 'Label') and normalise to dicts."""
    result = []
    for opt in options:
        value, label = opt if isinstance(opt, tuple) else (_slug(opt), opt)
        result.append({'value': value, 'label': label})
    return result


def _slug(label):
    return ''.join(c if c.isalnum() else '_' for c in label.lower()).strip('_')


def _field(kind, key, label, **extra):
    return {'type': kind, 'key': key, 'label': label, 'help': None, 'show_if': None, **extra}


def choice(key, label, options, **extra):
    """Pick exactly one badge."""
    return _field('choice', key, label, options=_options(options), **extra)


def multi(key, label, options, **extra):
    """Tap every badge that applies."""
    return _field('multi', key, label, options=_options(options), **extra)


def yesno(key, label, **extra):
    return _field('yesno', key, label, **extra)


def counter(key, label, maximum, **extra):
    """Big +/- stepper from 0 to maximum."""
    return _field('counter', key, label, min=0, max=maximum, **extra)


def rating(key, label, low='', high='', **extra):
    """1-5 badges with captions at either end."""
    return _field('rating', key, label, min=1, max=5, low=low, high=high, **extra)


def defense(key, label, **extra):
    """0 = didn't defend, 1-3 = how well (same scale as prior seasons)."""
    return _field('defense', key, label, min=0, max=3, **extra)


def text(key, label, **extra):
    return _field('text', key, label, **extra)


def _int_in_range(raw, field):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if field['min'] <= value <= field['max'] else None


def parse_field(field, form):
    """Read one field from a submitted form into its stored value."""
    kind, key = field['type'], field['key']
    if kind == 'multi':
        allowed = {o['value'] for o in field['options']}
        return [v for v in form.getlist(key) if v in allowed]

    raw = form.get(key, '')
    if kind == 'choice':
        return raw if raw in {o['value'] for o in field['options']} else None
    if kind == 'yesno':
        return {'yes': True, 'no': False}.get(raw)
    if kind == 'counter':
        try:
            return max(field['min'], min(field['max'], int(raw)))
        except (TypeError, ValueError):
            return 0
    if kind in ('rating', 'defense'):
        return _int_in_range(raw, field)
    return raw.strip()[:NOTE_MAX_LENGTH]


def parse_form(fields, form):
    return {f['key']: parse_field(f, form) for f in fields}


def section(title, *fields):
    return {'title': title, 'fields': list(fields)}


def tab(key, title, *sections):
    return {'key': key, 'title': title, 'sections': list(sections)}


def fields_in(sections):
    return [f for s in sections for f in s['fields']]
