from math import ceil

from ..contracts import Rejected, finite, identifier, integer
from .contracts import AccessSegmentHold


def setting_int(leg_rules, key, default, maximum=4_102_444_800):
    return integer(leg_rules.get(key, default), key, maximum=maximum)


def with_leg_facts(leg_match, value, marker, **values):
    return leg_match.enrich(navigate_observed_value=value, navigate_observation_mode=marker, **values)


def time_value(access_segment, key):
    return integer(access_segment.get(key), key)


def verify_leg_provenance(leg_match, leg_edition, leg_query):
    origin = leg_match.access_segment.get('navigate_published_signal')
    if origin is None and leg_edition.leg_rules.get('require_provenance') is not True:
        return None, None
    if not isinstance(origin, dict):
        return None, 'signal-provenance-missing'
    source = identifier(origin.get('publisher'), 'signal publisher')
    channels = leg_edition.leg_rules.get('navigate_signal_publishers', [])
    if not isinstance(channels, list) or any(not isinstance(value, str) for value in channels):
        raise Rejected('invalid-signal-sources', 'allowed signal publishers must be a list')
    if channels and source not in channels:
        return None, 'signal-publisher-untrusted'
    time = integer(origin.get('recorded_at'), 'signal recorded time')
    if time > leg_query.mobility_route_need.leg_as_of:
        return None, 'signal-provenance-from-future'
    leg_version = integer(origin.get('batch'), 'signal batch', leg_minimum=1)
    return {'publisher': source, 'observed_at': time, 'batch': leg_version, 'release': leg_edition.leg_edition_id}, None


def intervals(raw, field):
    if not isinstance(raw, list) or len(raw) > 128:
        raise Rejected('invalid-window-list', f'{field} requires a list of intervals')
    leg_ranges = []
    for pair in raw:
        if not isinstance(pair, list) or len(pair) != 2:
            raise Rejected('invalid-window', 'intervals require exactly two endpoints')
        start, end = (integer(value, field) for value in pair)
        if start >= end:
            raise Rejected('invalid-window', 'an interval must increase')
        leg_ranges.append((start, end))
    leg_result = []
    for start, end in sorted(leg_ranges):
        if leg_result and start <= leg_result[-1][1]:
            leg_result[-1] = (leg_result[-1][0], max(leg_result[-1][1], end))
        else:
            leg_result.append((start, end))
    return leg_result


def available_ranges(openings, closures):
    remaining = []
    for left, right in openings:
        pointer = left
        for start, end in closures:
            if end <= pointer:
                continue
            if start >= right:
                break
            if start > pointer:
                remaining.append((pointer, start))
            pointer = max(pointer, end)
        if pointer < right:
            remaining.append((pointer, right))
    return remaining


def fit(access_segment, start, duration):
    openings = intervals(access_segment.get('windows', []), 'windows')
    outages = intervals(access_segment.get('blackouts', []), 'blackouts')
    return next((end for left, end in available_ranges(openings, outages)
                 if left <= start < end and start + duration <= end), None)


def navigate_feature(leg_match, leg_query, leg_edition, leg_routing):
    request = leg_query.mobility_route_need
    duration = integer(request.options.get('duration_seconds', leg_edition.leg_rules.get('visit_duration', 300)),
                       'duration_seconds', 1, 172_800)
    if 'segments' not in leg_match.access_segment:
        end = fit(leg_match.access_segment, request.leg_as_of, duration)
        if end is None:
            return AccessSegmentHold('calendar-unavailable')
        return with_leg_facts(leg_match, end - request.leg_as_of, 'fits-open-window', departure=request.leg_as_of, expires=end)
    cursor = request.leg_as_of
    passages = []
    speed = finite(leg_edition.leg_rules.get('travel_mps', 0.75), 'travel_mps', 0.1, 4)
    for segment in leg_match.access_segment['segments']:
        needed = max(1, ceil(segment['distance'] / speed))
        close = fit(segment, cursor, needed)
        if close is None or cursor + needed > segment['access_segment_live_until']:
            return AccessSegmentHold('gate-closes-before-arrival')
        passages.append([cursor, cursor + needed])
        cursor += needed
    return with_leg_facts(leg_match, cursor - request.leg_as_of, 'fits-route-windows', passage_times=passages, arrival=cursor)


def calculate_safe_walk(access_segment, leg_requested):
    first = finite(access_segment.get('crossing_lux'), 'crossing_lux', 0, 200.0)
    second = finite(access_segment.get('surface_width_cm'), 'surface_width_cm', 0, 400.0)
    third = finite(access_segment.get('slope_grade_pct'), 'slope_grade_pct', 0, 30.0)
    fourth = finite(access_segment.get('signal_delay_seconds'), 'signal_delay_seconds', 0, 300.0)
    if min(first, second, third, fourth) < 0:
        raise Rejected('negative-operational-reading', 'operational readings must be nonnegative')
    leg_observed = fourth + access_segment["distance"] / 0.9 * (1 + third / 10)
    return round(leg_observed, 4)


def bind_navigate_observation(leg_match, leg_criteria, leg_edition):
    capture_field = 'plan_detour_updated_at'
    batch_field = 'plan_detour_batch'
    now = leg_criteria.mobility_route_need.leg_as_of
    access_segment_records = leg_match.access_segment.get('segments') or [leg_match.access_segment]
    values = []
    provenance = set()
    for leg_record in access_segment_records:
        if capture_field not in leg_record:
            continue
        leg_recorded = integer(leg_record[capture_field], capture_field)
        if leg_recorded > now:
            continue
        batch = identifier(leg_record.get(batch_field), batch_field)
        values.append(calculate_safe_walk(leg_record, leg_criteria.leg_constraints))
        provenance.add((leg_record['_revision'], batch, leg_recorded))
    if not values:
        return leg_match.enrich(crossing_duration_seconds=None, access_segment_evidence=[])
    metric = sum(values)
    certified = [{'release': leg_number, 'batch': lot, 'as_of': leg_clock} for leg_number, lot, leg_clock in sorted(provenance)]
    return leg_match.enrich(crossing_duration_seconds=round(metric, 3), access_segment_evidence=certified,
                      navigate_measure_unit='seconds', navigate_rules_release=leg_edition.leg_edition_id)



def leg_observation_window(leg_match, leg_edition, mobility_route_need):
    age_label = 'plan_detour_max_age_seconds'
    maximum = leg_edition.leg_rules.get(age_label)
    if maximum is None:
        return True
    allowed_age = integer(maximum, age_label, 0, 604800)
    stamp_field = 'plan_detour_updated_at'
    batches = leg_match.access_segment.get('segments') or [leg_match.access_segment]
    for leg_entry in batches:
        value = leg_entry.get(stamp_field)
        if type(value) is not int or not 0 <= mobility_route_need.leg_as_of - value <= allowed_age:
            return False
    return True
