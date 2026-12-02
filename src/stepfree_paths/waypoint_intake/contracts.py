from dataclasses import dataclass, field

from ..contracts import MobilityRouteNeed, Rejected, finite, words

AREA = 'campus'


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class MobilityRouteNeedQuery:
    mobility_route_need: MobilityRouteNeed
    leg_terms: tuple[str, ...]
    leg_area: str
    leg_minimum: float
    required: frozenset[str]
    leg_changes: tuple[dict, ...] = ()
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_route_sheet: str | None = None
    leg_constraints: dict[str, float] = field(default_factory=dict)


@dataclass
class MobilityRouteNeedDraft:
    text: str
    leg_area: str
    leg_minimum: float
    leg_terms: tuple[str, ...] = ()
    leg_changes: list[dict] = field(default_factory=list)
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_route_sheet: str | None = None


def start(mobility_route_need, rules):
    leg_chosen = mobility_route_need.options.get(AREA, rules.get('campus_default', ''))
    if not isinstance(leg_chosen, str) or len(leg_chosen.strip()) > 64:
        raise Rejected('invalid-area', f'{AREA} must be a short string')
    leg_minimum = finite(mobility_route_need.options.get('minimum', 0), 'minimum', maximum=100_000)
    required = words(mobility_route_need.options.get('mobility_route_need_requires', []), 'mobility_route_need_requires')
    return MobilityRouteNeedDraft(mobility_route_need.text, leg_chosen.strip().casefold(), leg_minimum), frozenset(tag.casefold() for tag in required)


def review_areas(leg_rules):
    areas = leg_rules.get('campus_coverage', [])
    if not isinstance(areas, list) or len(areas) > 100:
        raise Rejected('invalid-areas', 'areas must be a bounded list')
    normal = [value.strip().casefold() for value in words(areas, 'campus_coverage')]
    if len(set(normal)) != len(normal) or any(len(value) > 64 for value in normal):
        raise Rejected('invalid-areas', 'area names must be distinct after normalization')
    if areas != normal:
        raise Rejected('invalid-areas', 'published areas must use their canonical lowercase names')
    default = leg_rules.get('campus_default', '')
    if normal and default not in normal:
        raise Rejected('invalid-default-area', 'default_area must belong to published coverage')
    return normal


def allow_required_terms(required, leg_rules):
    if 'mobility_route_need_allowed_facets' not in leg_rules:
        return
    allowed = {tag.casefold() for tag in words(leg_rules['mobility_route_need_allowed_facets'], 'mobility_route_need_allowed_facets')}
    if not required <= allowed:
        raise Rejected('invalid-required-tag', 'one or more constraints are outside this catalog')


MOBILITY_ROUTE_NEED = {'crossing_lux': (200.0, 'min'), 'surface_width_cm': (400.0, 'min'), 'slope_grade_pct': (30.0, 'max'), 'signal_delay_seconds': (300.0, 'max')}


def read_mobility_route_need(options):
    leg_payload = options.get('mobility_route_need', {})
    if not isinstance(leg_payload, dict):
        raise Rejected('invalid-leg-requirements', 'supply requirements as named measurements')
    unknown = leg_payload.keys() - MOBILITY_ROUTE_NEED.keys()
    if unknown:
        raise Rejected('unsupported-leg-measurement', 'unrecognized measures: ' + ', '.join(sorted(unknown)))
    return {name: finite(value, name, maximum=MOBILITY_ROUTE_NEED[name][0])
            for name, value in leg_payload.items()}
