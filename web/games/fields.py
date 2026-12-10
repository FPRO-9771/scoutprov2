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


def rating(key, label, low='', high='', minimum=1, maximum=5, **extra):
    """A badge per level (1-5 unless told otherwise) with captions at either end."""
    return _field('rating', key, label, min=minimum, max=maximum, low=low, high=high, **extra)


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
        return [v for v in form.getlist(key) if v in allowed] if hasattr(form, 'getlist') else []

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


def merge_form(fields, form, existing):
    """A report that may already hold answers the form didn't show (a robot's,
    which several scouts add to; a match report reopened with no signal): keep
    what is there and change only the fields this scout touched, which the form
    lists as `_changed`. So a form that opened blank, or from an old copy, can't
    wipe earlier answers. A form that doesn't say `_changes_only` replaces the
    whole report."""
    if '_changes_only' not in form:
        return parse_form(fields, form)
    changed = set(form.getlist('_changed'))
    data = dict(existing) if existing is not None else parse_form(fields, {})
    data.update({f['key']: parse_field(f, form) for f in fields if f['key'] in changed})
    return data


def form_values(fields, data):
    """A stored report as the (name, value) pairs its form would submit: the
    reverse of parse_form, so a script can put an earlier report back into a form."""
    pairs = []
    for field in fields:
        key, value = field['key'], data.get(field['key'])
        if field['type'] == 'multi':
            pairs += [(key, v) for v in value or []]
        elif field['type'] == 'yesno':
            if value is not None:
                pairs.append((key, 'yes' if value else 'no'))
        elif value is not None:
            pairs.append((key, str(value)))
    return pairs


def section(title, *fields):
    return {'title': title, 'fields': list(fields)}


def tab(key, title, *sections):
    return {'key': key, 'title': title, 'sections': list(sections)}


def fields_in(sections):
    return [f for s in sections for f in s['fields']]


def fields_in_tabs(tabs):
    return [f for t in tabs for f in fields_in(t['sections'])]


def combine(fields, rows):
    """One row standing for several scouts' reports of the same robot in the
    same match, so a match watched by three scouts counts once, not three times.

    Counters are averaged; yes/no and single choices go with the majority;
    ratings are averaged over the scouts who gave one; a multi option (e.g. a
    problem) counts if any scout ticked it. Notes are left out.
    """
    if len(rows) == 1:
        return rows[0]
    return {f['key']: _combine_field(f, [r.get(f['key']) for r in rows])
            for f in fields if f['type'] != 'text'}


def _combine_field(field, values):
    kind = field['type']
    if kind == 'multi':
        ticked = {v for value in values for v in value or []}
        return [o['value'] for o in field['options'] if o['value'] in ticked]

    answered = [v for v in values if v is not None]
    if not answered:
        return None
    if kind == 'counter':
        return sum(answered) / len(answered)
    if kind in ('rating', 'defense'):
        # 0 means "didn't" (e.g. no defense): it wins unless at least half the scouts saw some
        given = [v for v in answered if v]
        return sum(given) / len(given) if len(given) * 2 >= len(answered) else 0
    if kind == 'yesno':
        return sum(answered) * 2 >= len(answered)      # a tie counts as yes
    return max(answered, key=answered.count)            # choice: most common, first on a tie


def _visible(field, data):
    cond = field['show_if']
    return not cond or data.get(cond['key']) in cond['values']


def describe(field, value):
    """One-line badge for a stored answer: (text, tone), or None when blank."""
    short = field.get('short', field['label'])
    prefix = f'{short}: ' if short else ''
    kind = field['type']
    if kind in ('choice', 'multi'):
        names = {o['value']: o['label'] for o in field['options']}
        picked = [value] if kind == 'choice' else (value or [])
        text_ = ', '.join(names[v] for v in picked if v in names)
        return (prefix + text_, 'secondary') if text_ else None
    if kind == 'yesno':
        if value is None:
            return None
        return (short, 'success') if value else (f'No {short}', 'light')
    if kind == 'counter':
        return (f'{prefix}{value}', 'secondary') if value else None
    if kind == 'rating':
        return (f"{short} {value}/{field['max']}", 'secondary') if value else None
    return None


def badges(sections, data):
    """Compact summary of a saved form, skipping blanks and hidden fields."""
    result = []
    for field in fields_in(sections):
        described = describe(field, data.get(field['key'])) if _visible(field, data) else None
        if described:
            result.append({'key': field['key'], 'text': described[0], 'tone': described[1]})
    return result
