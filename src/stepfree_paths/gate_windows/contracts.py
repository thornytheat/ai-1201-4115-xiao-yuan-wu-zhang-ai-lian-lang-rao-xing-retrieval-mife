from dataclasses import dataclass, field

from ..contracts import AccessSegmentMatch


@dataclass(frozen=True)
class AccessSegmentContext:
    leg_matches: tuple[AccessSegmentMatch, ...]
    held: dict[str, int]
    leg_decision: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AccessSegmentReading:
    value: float
    observed_at: int
    leg_version: int
    marker: str


@dataclass(frozen=True)
class AccessSegmentHold:
    code: str
