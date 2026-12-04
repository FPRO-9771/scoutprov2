"""Game definitions: the scouting data points collected for each game.

Games without a definition here fall back to the legacy hard-coded forms.
"""
from web.games import biobuzz

_DEFINITIONS = {biobuzz.NAME: biobuzz}


def _normalise(name):
    return ''.join(c for c in (name or '').lower() if c.isalnum())


_BY_NAME = {_normalise(name): definition for name, definition in _DEFINITIONS.items()}


def get_definition(game):
    """Return the definition module for a Game row, or None."""
    return _BY_NAME.get(_normalise(game.name)) if game else None
