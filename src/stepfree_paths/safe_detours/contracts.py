from dataclasses import dataclass, field

from ..contracts import AccessSegmentMatch


@dataclass(frozen=True)
class AccessSegmentSelection:
    found: tuple[AccessSegmentMatch, ...]
    holds: dict[str, int] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    route: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AccessSegmentMerit:
    relevance: float
    situation: float
    available: float

    @classmethod
    def of(cls, leg_match):
        return cls(leg_match.leg_score, leg_match.leg_signals['navigate_observed_value'], leg_match.leg_signals.get('navigate_clearance_quantity') or 0.0)
