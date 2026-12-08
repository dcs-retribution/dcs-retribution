import abc
from dataclasses import dataclass

from dcs import Point

from game.utils import Distance


@dataclass(frozen=True)
class UiZone:
    points: list[Point]
    radius: Distance
    #: True when the zone is the exact polygon drawn through ``points``
    #: rather than a buffer of ``radius`` around them.
    polygon: bool = False


class UiZoneDisplay(abc.ABC):
    @abc.abstractmethod
    def ui_zone(self) -> UiZone: ...
