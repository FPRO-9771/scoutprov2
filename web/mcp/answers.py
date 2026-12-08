"""Scouting answers sent as JSON, checked by the same field definitions the
forms use, so a report saved from Claude can't hold what a form couldn't."""
from werkzeug.datastructures import MultiDict

from web.games.fields import parse_field


class ToolError(Exception):
    """Something the caller got wrong, said in a way Claude can act on."""


def describe_fields(sections):
    """The fields of a form, as Claude needs them to read or write a report."""
    return [
        {k: v for k, v in {
            'key': f['key'], 'label': f['label'], 'type': f['type'], 'section': s['title'],
            'options': f.get('options'), 'min': f.get('min'), 'max': f.get('max'),
            'help': f['help'], 'only_asked_if': f['show_if'],
        }.items() if v is not None}
        for s in sections for f in s['fields']
    ]


def read_answers(fields, answers):
    """{key: stored value} for the answers given. `null` blanks an answer.
    Raises ToolError for a key the game doesn't have or a value it wouldn't take."""
    if not isinstance(answers, dict) or not answers:
        raise ToolError('answers must be an object of field key to value, with at least one field')
    by_key = {f['key']: f for f in fields}
    unknown = sorted(set(answers) - set(by_key))
    if unknown:
        raise ToolError(f'No such field: {", ".join(unknown)}. get_scouting_fields lists them.')

    form = MultiDict()
    for key, value in answers.items():
        if value is not None:
            form.setlist(key, _as_submitted(by_key[key], value))
    stored = {}
    for key, value in answers.items():
        stored[key] = parse_field(by_key[key], form)
        if value is not None and not _kept(by_key[key], value, stored[key]):
            raise ToolError(f'{key}: {value!r} is not allowed. {_expects(by_key[key])}')
    return stored


def _as_submitted(field, value):
    """A JSON value as the strings its form field would send."""
    kind = field['type']
    if kind == 'multi':
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ToolError(f"{field['key']}: {_expects(field)}")
        return value
    if kind == 'yesno':
        if not isinstance(value, bool):
            raise ToolError(f"{field['key']}: {_expects(field)}")
        return ['yes' if value else 'no']
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ToolError(f"{field['key']}: {_expects(field)}")
    return [str(value).strip()]


def _kept(field, given, stored):
    """False if parsing dropped or changed what was given."""
    kind = field['type']
    if kind == 'multi':
        return len(stored) == len(given)
    if kind == 'counter':
        return str(stored) == str(given).strip()
    if kind in ('choice', 'rating', 'defense'):
        return stored is not None
    return True


def _expects(field):
    kind = field['type']
    if kind in ('choice', 'multi'):
        values = ', '.join(o['value'] for o in field['options'])
        return f'Expected one of: {values}.' if kind == 'choice' else f'Expected a list from: {values}.'
    if kind == 'yesno':
        return 'Expected true or false.'
    if kind == 'text':
        return 'Expected text.'
    return f"Expected a whole number from {field['min']} to {field['max']}."
