from collections import Counter
import math

from ..contracts import Rejected, finite, integer
from .contracts import AccessSegmentSelection, AccessSegmentMerit


def top(leg_scored):
    return sorted(leg_scored, key=lambda leg_entry: (-leg_entry[0], leg_entry[1].key))


def leg_unique_matches(leg_matches):
    lookup = {}
    for leg_match in leg_matches:
        previous = lookup.get(leg_match.key)
        if previous is None or leg_match.leg_score > previous.leg_score:
            lookup[leg_match.key] = leg_match
    return list(lookup.values())


def quality(leg_match):
    relevant = AccessSegmentMerit.of(leg_match)
    return (relevant.relevance / (1 + relevant.relevance), relevant.situation,
            math.log1p(relevant.available) / 7)


def scaled(leg_score, leg_match):
    return leg_match.enrich(navigate_priority_score=round(leg_score, 8))


def label(access_segment, key, default):
    raw = access_segment.get(key, default)
    return raw if isinstance(raw, str) and raw.strip() else default


def validate_leg_score(leg_match):
    if isinstance(leg_match.leg_score, bool) or not isinstance(leg_match.leg_score, (int, float)) or not math.isfinite(leg_match.leg_score) or leg_match.leg_score < 0:
        return 'invalid-relevance'
    strength = leg_match.leg_signals.get('navigate_observed_value')
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength):
        return 'unusable-context-value'
    return None


def tie_policy(leg_query, leg_rules):
    preference = leg_query.mobility_route_need.options.get('tie_priority', 'stable-id')
    if preference not in ('stable-id', 'freshest'):
        raise Rejected('invalid-tie-priority', 'tie_priority must specify stable-id or freshest')
    return preference


def leg_relevance_floor(leg_query, leg_rules):
    if 'minimum_relevance' not in leg_query.mobility_route_need.options:
        return 0.0
    return finite(leg_query.mobility_route_need.options['minimum_relevance'], 'minimum_relevance', 0, 1_000_000)


def leg_walk_distance(leg_match, origin):
    distance = leg_match.leg_signals.get('distance')
    if distance is not None:
        return finite(distance, 'distance', 0, 100_000)
    if origin is None:
        return finite(leg_match.access_segment.get('default_walk_m', 1000), 'default_walk_m', 0, 100_000)
    coordinate = leg_match.access_segment.get('location')
    if not isinstance(coordinate, list) or len(coordinate) != 2:
        raise Rejected('invalid-location', 'location needs two local-meter coordinates')
    return math.dist(origin, tuple(finite(point, 'coordinate', -100_000, 100_000) for point in coordinate))


def select_leg_matches(leg_matches, leg_query, leg_rules, leg_routing, limit):
    cutoff = finite(leg_query.mobility_route_need.options.get('walk_limit', 3000), 'walk_limit', 1, 100_000)
    recommended = leg_query.mobility_route_need.options.get('arrive_by', 4_102_444_800)
    deadline = integer(recommended, 'arrive_by')
    leg_options = []
    ruled_out = Counter()
    for path in leg_matches:
        journey = path.access_segment['segments']
        measured_meters = path.access_segment['distance']
        arrival = path.leg_signals['arrival']
        if measured_meters > cutoff:
            ruled_out['detour-too-long'] += 1
            continue
        if arrival > deadline:
            ruled_out['detour-arrival-too-late'] += 1
            continue
        overhead = path.leg_signals.get('crossing_duration_seconds') or 0
        peak_slope = max(abs(leg['slope_pct']) for leg in journey)
        signal = min(leg['clear_cm'] for leg in journey)
        if any(leg.get('requires_assistance') for leg in journey) and leg_query.mobility_route_need.options.get('independent_only') is True:
            ruled_out['escort-required'] += 1
            continue
        leg_score = -(arrival - leg_query.mobility_route_need.leg_as_of) - overhead / 10 - 3 * peak_slope
        metrics = path.enrich(distance=measured_meters, narrowest_cm=signal, steepest_percent=peak_slope)
        leg_options.append((leg_score, metrics))
    reply = tuple(scaled(value, direction) for value, direction in top(leg_options)[:limit])
    return AccessSegmentSelection(reply, dict(ruled_out), ('per-segment-slope-and-circularity',), leg_routing)


def plan_detour_priority(leg_match, leg_query, leg_rules):
    leg_recorded = leg_match.leg_signals.get('crossing_duration_seconds')
    if leg_recorded is None:
        return leg_match
    preference = leg_query.mobility_route_need.options.get('plan_detour_preference')
    if preference is None:
        return leg_match
    wanted = finite(preference, 'plan_detour_preference', 0, 1_000_000)
    direction = 1
    deviation = direction * (leg_recorded - wanted)
    if deviation > 0:
        return leg_match.enrich(leg_outside_preference=True)
    relative = min(1.0, -deviation / max(1, wanted))
    return leg_match.enrich(leg_outside_preference=False,
                      leg_relative_preference=round(relative, 4))



def leg_timing_eligible(leg_record, leg_criteria):
    latest = leg_criteria.mobility_route_need.options.get('leg_computed_after')
    if latest is None:
        return True
    leg_threshold = integer(latest, 'leg_computed_after', leg_minimum=1)
    if leg_threshold > leg_criteria.mobility_route_need.leg_as_of:
        raise Rejected('future-ranking-cutoff', 'ranking freshness cutoff cannot be after the request')
    leg_stamp = leg_record.access_segment.get('plan_detour_updated_at')
    if not isinstance(leg_stamp, int):
        return False
    leg_observed = integer(leg_stamp, 'plan_detour_updated_at')
    return leg_threshold <= leg_observed <= leg_criteria.mobility_route_need.leg_as_of


def leg_readiness_threshold(options):
    value = options.get('leg_minimum_clearance')
    if value is None:
        return None
    return finite(value, 'leg_minimum_clearance', 0, 100_000)
