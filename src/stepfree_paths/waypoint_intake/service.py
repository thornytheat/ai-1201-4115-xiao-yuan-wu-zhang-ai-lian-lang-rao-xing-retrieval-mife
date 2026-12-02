from ..contracts import Rejected
from .contracts import MobilityRouteNeedQuery, allow_required_terms, read_mobility_route_need, review_areas, start
from .formulation import apply, dictionary


def review_navigate_dictionary(leg_rules):
    dictionary(leg_rules)
    review_areas(leg_rules)
    allow_required_terms(frozenset(), leg_rules)


def parse_leg_query(mobility_route_need, leg_rules):
    leg_draft, required = start(mobility_route_need, leg_rules)
    apply(leg_draft, mobility_route_need, leg_rules)
    allowed = review_areas(leg_rules)
    allow_required_terms(required, leg_rules)
    if leg_draft.leg_area and allowed and leg_draft.leg_area not in allowed:
        raise Rejected('unknown-area', f'{leg_draft.leg_area} is outside published coverage')
    if not leg_draft.leg_terms and not leg_draft.write_route_sheet:
        raise Rejected('empty-terms', 'query contains no searchable terms')
    unique_terms = tuple(dict.fromkeys(leg_draft.leg_terms))
    if len(unique_terms) > 48:
        raise Rejected('too-many-terms', 'at most 48 distinct search terms are allowed')
    return MobilityRouteNeedQuery(mobility_route_need, unique_terms, leg_draft.leg_area, leg_draft.leg_minimum, required,
                       tuple(leg_draft.leg_changes), leg_draft.endpoints, leg_draft.followup, leg_draft.write_route_sheet, read_mobility_route_need(mobility_route_need.options))
