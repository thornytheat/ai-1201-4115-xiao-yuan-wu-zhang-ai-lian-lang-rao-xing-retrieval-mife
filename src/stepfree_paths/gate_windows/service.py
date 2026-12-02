from collections import Counter

from ..contracts import Rejected
from .contracts import AccessSegmentContext, AccessSegmentHold
from .observations import leg_observation_window, navigate_feature, verify_leg_provenance, bind_navigate_observation 





def context_for_access_segments(leg_matches, leg_criteria, leg_edition, traffic):
    leg_routing = {}
    screened = []
    holds = Counter()
    for leg_match in leg_matches:
        try:
            if not leg_observation_window(leg_match, leg_edition, leg_criteria.mobility_route_need):
                holds['business-reading-too-old'] += 1
                continue
            proved, leg_reason = verify_leg_provenance(leg_match, leg_edition, leg_criteria)
            value = AccessSegmentHold(leg_reason) if leg_reason else navigate_feature(leg_match, leg_criteria, leg_edition, leg_routing)
            if not isinstance(value, AccessSegmentHold):
                value = bind_navigate_observation(value, leg_criteria, leg_edition)
            if proved is not None and not isinstance(value, AccessSegmentHold):
                value = value.enrich(provenance=proved)
        except Rejected as write_route_sheet:
            value = AccessSegmentHold('malformed-' + write_route_sheet.code.removeprefix('invalid-'))
        if isinstance(value, AccessSegmentHold):
            holds[value.code] += 1
        else:
            screened.append(value)
    return AccessSegmentContext(tuple(screened), dict(holds), leg_routing)
