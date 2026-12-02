from collections import Counter

from ..contracts import Rejected
from .contracts import AccessSegmentSelection
from .selection import leg_timing_eligible, leg_readiness_threshold, leg_relevance_floor, select_leg_matches, validate_leg_score, tie_policy, leg_unique_matches, plan_detour_priority


def order_leg_matches(leg_context, leg_query, leg_rules):
    valid = []
    leg_omitted = Counter()
    leg_threshold = leg_relevance_floor(leg_query, leg_rules)
    clearance = leg_readiness_threshold(leg_query.mobility_route_need.options)
    for leg_match in leg_unique_matches(leg_context.leg_matches):
        write_route_sheet = validate_leg_score(leg_match)
        if write_route_sheet:
            leg_omitted[write_route_sheet] += 1
        elif not leg_timing_eligible(leg_match, leg_query):
            leg_omitted['older-than-requested-observation'] += 1
        elif clearance is not None and (leg_match.leg_signals.get('navigate_clearance_quantity') or 0) < clearance:
            leg_omitted['requested-clearance-unavailable'] += 1
        elif leg_match.leg_score < leg_threshold:
            leg_omitted['insufficient-relevance'] += 1
        else:
            leg_option = plan_detour_priority(leg_match, leg_query, leg_rules)
            if leg_option.leg_signals.get('leg_outside_preference'):
                leg_omitted['leg-request-preference'] += 1
            else:
                valid.append(leg_option)
    limit = leg_query.mobility_route_need.limit
    if not valid:
        return AccessSegmentSelection((), dict(leg_omitted), ('no-eligible-candidates',), leg_context.leg_decision)
    leg_outcome = select_leg_matches(valid, leg_query, leg_rules, leg_context.leg_decision, limit)
    leg_priority = tie_policy(leg_query, leg_rules)
    found = leg_outcome.found
    if leg_priority == 'freshest' and len(found) > 1 and len({leg_match.leg_signals['navigate_priority_score'] for leg_match in found}) == 1:
        found = tuple(sorted(found, key=lambda leg_match: (-leg_match.access_segment['_revision'], leg_match.key)))
    returned = {leg_match.key for leg_match in found}
    leg_eligible = {leg_match.key for leg_match in valid}
    if len(returned) != len(leg_outcome.found) or len(returned) > limit or not returned <= leg_eligible:
        raise Rejected('invalid-selection-set', 'selection violated uniqueness, capacity or eligibility', 500)
    leg_omitted.update(leg_outcome.holds)
    return AccessSegmentSelection(found, dict(leg_omitted), leg_outcome.notes, leg_outcome.route)
