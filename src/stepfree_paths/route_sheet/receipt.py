from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from ..contracts import Rejected
from .contracts import RouteSheet, SUBJECT_FIELD


def title_row(item):
    return {SUBJECT_FIELD: item.key, 'segment_name': item.access_segment['segment_name'], 'row_version': item.access_segment['_revision'],
            'recall_channels': list(item.leg_channels), 'order_score': item.leg_signals['navigate_priority_score']}


def cash(value):
    return str(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def reconcile_reasons(leg_options, screened, leg_context, leg_selection):
    leg_rejections = Counter(screened.leg_rejections)
    leg_rejections.update(leg_context.held)
    leg_rejections.update(leg_selection.holds)
    if leg_options.malformed:
        leg_rejections['unindexable-label'] += leg_options.malformed
    return dict(sorted(leg_rejections.items()))


def leg_proof_marker(leg_match):
    return { 'context': leg_match.leg_signals['navigate_observation_mode'], 'checks': list(leg_match.leg_signals.get('checks', ())) }


def handoff_note(leg_edition, leg_query, items, leg_rejections):
    messages = leg_edition.leg_rules.get('navigate_handoff_directory', {})
    if not isinstance(messages, dict):
        raise Rejected('invalid-handoff-rules', 'handoff_messages must be an object')
    if items:
        return None
    action = None
    if leg_query.write_route_sheet in messages:
        action = messages[leg_query.write_route_sheet]
    else:
        for code, _ in Counter(leg_rejections).most_common():
            if code in messages:
                action = messages[code]
                break
    if action is None:
        action = messages.get('default')
    if action is None:
        return None
    if not isinstance(action, dict) or set(action) != {'team', 'action'} or any(
        not isinstance(value, str) or not 0 < len(value) < 200 for value in action.values()
    ):
        raise Rejected('invalid-handoff-rules', 'a handoff requires a team and action')
    return action


def format_route_sheet(leg_selection, leg_query, leg_edition):
    options = []
    for leg_match in leg_selection.found:
        legs = []
        path = leg_match.access_segment['segments']
        arrival = leg_match.leg_signals['passage_times']
        for leg_position, (segment, clocks) in enumerate(zip(path, arrival, strict=True)):
            legs.append({'segment': segment['id'], 'from': leg_match.access_segment['nodes'][leg_position],
                         'to': leg_match.access_segment['nodes'][leg_position + 1], 'meters': segment['distance'],
                         'from_at': clocks[0], 'to_at': clocks[1], 'effective_revision': segment['_revision']})
        route = title_row(leg_match) | leg_proof_marker(leg_match)
        route['walk_m'] = leg_match.leg_signals['distance']
        route['arrival_at'] = leg_match.leg_signals['arrival']
        route['segments'] = legs
        options.append(route)
    return RouteSheet(options, {'requested_waypoints': list(leg_query.endpoints), 'step_free': bool(options)})


def document_leg_evidence(records, selected):
    decisions = {leg_match.key: leg_match for leg_match in selected}
    for item in records:
        handle = item[SUBJECT_FIELD]
        leg_verified = decisions.get(handle)
        if leg_verified is None:
            raise Rejected('unknown-leg-decision', 'a receipt refers to a record outside the selected set', 500)
        lineage = leg_verified.leg_signals.get('access_segment_evidence', [])
        value = leg_verified.leg_signals.get('crossing_duration_seconds')
        if value is None:
            continue
        leg_version = leg_verified.leg_signals['navigate_rules_release']
        item['leg_context'] = {
            'crossing_duration_seconds': value, 'unit': leg_verified.leg_signals['navigate_measure_unit'],
            'rules_revision': leg_version, 'source_observations': lineage,
        }


def plan_detour_report(leg_docket, leg_selection, leg_query, leg_edition):
    selected = {leg_match.key: leg_match for leg_match in leg_selection.found}
    boards = []
    for plan in leg_docket.items:
        corridor = selected[plan[SUBJECT_FIELD]]
        boards.append({'route': corridor.key, 'maximum_grade_percent': corridor.leg_signals['steepest_percent'],
                       'minimum_width_cm': corridor.leg_signals['narrowest_cm'],
                       'access_checks': len(corridor.access_segment['segments']), 'estimated_end_at': corridor.leg_signals['arrival']})
    return {'available_corridors': boards, 'waypoint_count': len(leg_query.endpoints), 'route_publication': leg_edition.leg_edition_id}



def leg_release_consistency(items, leg_edition_id):
    superseded = []
    for item in items:
        updated = item['row_version']
        if updated > leg_edition_id:
            raise Rejected('future-receipt-row', 'a result cannot refer to a row from a future publication', 500)
        if updated < leg_edition_id:
            superseded.append(item[SUBJECT_FIELD])
    return {'unchanged_leg_keys': sorted(superseded), 'last_rule_release': leg_edition_id}
