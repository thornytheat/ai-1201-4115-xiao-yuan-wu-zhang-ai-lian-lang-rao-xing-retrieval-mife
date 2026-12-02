from collections import Counter

from .contracts import AccessSegmentScreening, AccessSegmentClearance
from .conditions import check_leg_eligibility 


def visible_access_segments(leg_edition, leg_query):
    leg_eligible, leg_omitted = [], Counter()
    for access_segment in leg_edition.access_segment_records:
        leg_result = check_leg_eligibility(access_segment, leg_query, leg_edition.leg_rules)
        if leg_result.usable:
            leg_eligible.append(access_segment)
        else:
            leg_omitted[leg_result.code] += 1
    return tuple(leg_eligible), dict(leg_omitted)


def review_leg_match(leg_match, leg_query, leg_rules):
    verdicts = [check_leg_eligibility(segment, leg_query, leg_rules) for segment in leg_match.access_segment['segments']]
    for leg_verdict in verdicts:
        if not leg_verdict.usable:
            return leg_verdict
    return AccessSegmentClearance(quantity=min(leg_verdict.quantity for leg_verdict in verdicts), details=('verified-route',))


def screen_access_segments(leg_matches, leg_query, leg_rules):
    leg_rejections = Counter()
    leg_eligible_pool = []
    for leg_match in leg_matches:
        leg_verdict = review_leg_match(leg_match, leg_query, leg_rules)
        if leg_verdict.usable:
            leg_eligible_pool.append(leg_match.enrich(navigate_clearance_quantity=leg_verdict.quantity, checks=leg_verdict.details))
        else:
            leg_rejections[leg_verdict.code] += 1
    return AccessSegmentScreening(tuple(leg_eligible_pool), dict(leg_rejections))


def leg_eligibility_summary(leg_result):
    return {'eligible': len(leg_result.leg_eligible), 'excluded': sum(leg_result.leg_rejections.values()),
            'reason_codes': tuple(sorted(leg_result.leg_rejections))}
