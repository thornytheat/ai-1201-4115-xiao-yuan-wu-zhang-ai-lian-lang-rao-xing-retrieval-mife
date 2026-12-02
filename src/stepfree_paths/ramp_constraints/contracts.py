from dataclasses import dataclass

from ..contracts import AccessSegmentMatch


@dataclass(frozen=True)
class AccessSegmentScreening:
    leg_eligible: tuple[AccessSegmentMatch, ...]
    leg_rejections: dict[str, int]


@dataclass(frozen=True)
class AccessSegmentClearance:
    code: str | None = None
    quantity: float | None = None
    details: tuple[str, ...] = ()

    @property
    def usable(self):
        return self.code is None
