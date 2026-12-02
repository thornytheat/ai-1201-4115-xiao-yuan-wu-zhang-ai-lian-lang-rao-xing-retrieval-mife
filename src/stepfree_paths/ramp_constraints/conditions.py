from ..contracts import Rejected, finite, identifier, integer, words
from .contracts import AccessSegmentClearance


def row_status(access_segment, leg_query):
    if access_segment.get('segment_state') != 'open':
        return 'closed-record' if access_segment.get('segment_state') in ('closed', 'paused', 'withdrawn') else 'malformed-state'
    leg_begin = integer(access_segment.get('access_segment_live_from'), 'access_segment_live_from')
    end = integer(access_segment.get('access_segment_live_until'), 'access_segment_live_until')
    if leg_begin >= end:
        return 'invalid-effective-window'
    if not leg_begin <= leg_query.mobility_route_need.leg_as_of < end:
        return 'outside-effective-window'
    if access_segment.get('area') != leg_query.leg_area and access_segment.get('area') != '*':
        return 'out-of-area'
    if leg_query.required:
        leg_recorded = {value.casefold() for value in words(access_segment.get('access_segment_facets'), 'access_segment_facets')}
        if not leg_query.required <= leg_recorded:
            return 'missing-requested-tag'
    flags = words(access_segment.get('access_segment_restrictions', []), 'access_segment_restrictions')
    if 'suspended' in flags:
        return 'suspended-record'
    if 'administrative-hold' in flags:
        return 'administrative-hold'
    return None


def check_leg_eligibility(access_segment, leg_query, leg_rules):
    try:
        failure = row_status(access_segment, leg_query)
        if failure:
            return AccessSegmentClearance(failure)
        holds = review_holds(access_segment, leg_query, leg_rules)
        if holds:
            return AccessSegmentClearance('operator-hold', details=holds)
        protection = clearance_record(access_segment, leg_query, leg_rules)
        if protection:
            return AccessSegmentClearance(protection)
        leg_constraints = inspect_leg_requirements(access_segment, leg_query.leg_constraints)
        if leg_constraints:
            return AccessSegmentClearance('outside-leg-measurements', details=leg_constraints)
        if leg_query.mobility_route_need.options.get('needs_light') is True:
            lit = finite(access_segment.get('crossing_lux'), 'crossing_lux', 0, 200)
            if lit < 60:
                return AccessSegmentClearance('low-light-segment')
        return leg_conditions(access_segment, leg_query, leg_rules)
    except Rejected as error:
        return AccessSegmentClearance('malformed-' + error.code.removeprefix('invalid-'))


def request_flag(options, name):
    value = options.get(name, False)
    if type(value) is not bool:
        raise Rejected('invalid-boolean', f'{name} must be boolean')
    return value


def served_capacity(access_segment, total_label, deduction_labels):
    stock = integer(access_segment.get(total_label), total_label, maximum=100_000)
    deductions = tuple(integer(access_segment.get(label, 0), label, maximum=100_000) for label in deduction_labels)
    if sum(deductions) > stock:
        return None
    return stock - sum(deductions)


def review_holds(access_segment, leg_query, leg_rules):
    holds = access_segment.get('access_segment_holds', [])
    if not isinstance(holds, list) or len(holds) > 64:
        raise Rejected('invalid-review-holds', 'review_holds must list time-bounded holds')
    leg_active = []
    for leg_entry in holds:
        if not isinstance(leg_entry, dict):
            raise Rejected('invalid-review-hold', 'review hold must be an object')
        start = integer(leg_entry.get('from'), 'review hold start')
        until = integer(leg_entry.get('until'), 'review hold end')
        if start >= until:
            raise Rejected('invalid-review-hold', 'invalid review hold interval')
        code = identifier(leg_entry.get('code'), 'review hold code')
        scope = leg_entry.get('audience', 'all')
        if scope not in ('all', 'public', 'operators'):
            raise Rejected('invalid-review-hold', 'unrecognized review hold audience')
        operator = leg_query.mobility_route_need.actor.administrator
        applicable = scope == 'all' or (scope == 'operators' and operator) or (scope == 'public' and not operator)
        if applicable and start <= leg_query.mobility_route_need.leg_as_of < until:
            leg_active.append(code)
    return tuple(sorted(set(leg_active)))


def clearance_record(access_segment, leg_query, leg_rules):
    wanted = leg_rules.get('clearance_version')
    if wanted is None:
        return None
    required = integer(wanted, 'clearance_version', leg_minimum=1, maximum=10_000)
    leg_stamp = access_segment.get('access_segment_approval')
    if not isinstance(leg_stamp, dict) or leg_stamp.get('schema') != required:
        return 'clearance-version-unavailable'
    write_route_sheet = integer(leg_stamp.get('issued'), 'clearance issue time')
    expiry = integer(leg_stamp.get('expires'), 'clearance expiry time')
    if not write_route_sheet <= leg_query.mobility_route_need.leg_as_of < expiry:
        return 'clearance-expired'
    issuers = words(leg_rules.get('clearance_issuers', []), 'clearance_issuers')
    if issuers and leg_stamp.get('issuer') not in issuers:
        return 'clearance-issuer-unrecognized'
    return None


def leg_conditions(access_segment, leg_query, leg_rules):
    if access_segment.get('stairs') is not False:
        return AccessSegmentClearance('non-step-free-segment')
    slope = finite(access_segment.get('slope_pct'), 'slope_pct', -100, 100)
    absolute = finite(leg_rules.get('maximum_slope_pct', 7), 'maximum_slope_pct', 0, 20)
    personal = finite(leg_query.mobility_route_need.options.get('max_slope', absolute), 'max_slope', 0, 20)
    if abs(slope) > min(personal, absolute):
        return AccessSegmentClearance('slope-out-of-range')
    passage = finite(access_segment.get('clear_cm'), 'clear_cm', 0, 1000)
    if passage < max(90, leg_query.leg_minimum):
        return AccessSegmentClearance('passage-too-narrow')
    schedule = access_segment.get('windows')
    if not isinstance(schedule, list) or not schedule:
        return AccessSegmentClearance('gate-window-unknown')
    bounded = []
    for interval in schedule:
        if not isinstance(interval, list) or len(interval) != 2:
            return AccessSegmentClearance('malformed-gate-window')
        start, end = (integer(value, 'gate window') for value in interval)
        if start >= end:
            return AccessSegmentClearance('malformed-gate-window')
        bounded.append((start, end))
    if not any(start <= leg_query.mobility_route_need.leg_as_of < end for start, end in bounded):
        return AccessSegmentClearance('gate-closed')
    if access_segment.get('orientation_audited') is not True:
        return AccessSegmentClearance('segment-unverified')
    return AccessSegmentClearance(quantity=passage, details=('step-free',))


SLOPE_MEASURES = {'crossing_lux': (200.0, 'min'), 'surface_width_cm': (400.0, 'min'), 'slope_grade_pct': (30.0, 'max'), 'signal_delay_seconds': (300.0, 'max')}


def inspect_leg_requirements(leg_option, leg_requirements):
    failed = []
    for field, bound in leg_requirements.items():
        leg_width, direction = SLOPE_MEASURES[field]
        measured = finite(leg_option.get(field), field, 0, leg_width)
        if direction == 'min' and measured < bound:
            failed.append(field)
        if direction == 'max' and measured > bound:
            failed.append(field)
    return tuple(failed)
