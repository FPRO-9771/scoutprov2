"""Game definitions: the scouting data points collected for each game.

Every game has one. To add a game: write a module like `biobuzz.py`, list it
in `_DEFINITIONS`, and create a Game with the same name in Admin → Games.
"""
from web.games import biobuzz, rebuilt

_DEFINITIONS = {definition.NAME: definition for definition in (biobuzz, rebuilt)}


class GameNotSetUp(LookupError):
    """A Game row whose name matches no definition, so it can't be scouted."""

    def __init__(self, game):
        super().__init__(f'No scouting definition for game "{game.name}"')
        self.game = game


def _normalise(name):
    return ''.join(c for c in (name or '').lower() if c.isalnum())


_BY_NAME = {_normalise(name): definition for name, definition in _DEFINITIONS.items()}


def has_definition(game):
    return _normalise(game.name) in _BY_NAME


def defined_game_names():
    return sorted(_DEFINITIONS)


def get_definition(game):
    """The definition module for a Game row. Raises GameNotSetUp if there is none."""
    try:
        return _BY_NAME[_normalise(game.name)]
    except KeyError:
        raise GameNotSetUp(game) from None
