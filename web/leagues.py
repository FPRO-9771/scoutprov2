"""Leagues ScoutPro supports, and facts about them that don't depend on a data source."""
from dataclasses import dataclass

FRC = 'frc'
FTC = 'ftc'


@dataclass(frozen=True)
class League:
    key: str
    name: str
    alliance_size: int


LEAGUES = {
    FRC: League(key=FRC, name='FRC', alliance_size=3),
    FTC: League(key=FTC, name='FTC', alliance_size=2),
}


def get_league(key):
    """League for a key; raises KeyError for an unknown league."""
    return LEAGUES[key]
