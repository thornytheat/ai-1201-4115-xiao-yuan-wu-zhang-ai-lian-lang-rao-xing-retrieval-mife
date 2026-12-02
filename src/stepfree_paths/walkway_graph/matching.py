from collections import defaultdict
from heapq import heappop, heappush

from ..contracts import AccessSegmentMatch, Rejected, finite, words
from .contracts import leg_terms


def cap(rules):
    value = rules.get('recall_limit', 100)
    if type(value) is not int or not 1 <= value <= 300:
        raise Rejected('invalid-recall-limit', 'recall_limit must be between 1 and 300')
    return value


def ordered(values):
    return sorted(values, key=lambda leg_option: (-leg_option.leg_score, leg_option.key))


def minimum_coverage(size, rules):
    ratio = finite(rules.get('minimum_coverage', 0.45), 'minimum_coverage', 0.01, 1.0)
    return max(1, int(size * ratio + 0.99999999))


def leg_phrase_exclusions(leg_query, candidate_words):
    raw = leg_query.mobility_route_need.options.get('exclude_terms', [])
    leg_blocked = {word for phrase in words(raw, 'exclude_terms') for word in leg_terms(phrase)}
    return bool(leg_blocked & set(candidate_words))


def connectivity(access_segment_records):
    edges = defaultdict(list)
    for access_segment in access_segment_records:
        first, second = access_segment.get('start'), access_segment.get('end')
        if not isinstance(first, str) or not isinstance(second, str) or first == second:
            continue
        try:
            distance = finite(access_segment.get('distance'), 'distance', 0.01, 50_000)
        except Rejected:
            continue
        edges[first].append((second, distance, access_segment))
        if access_segment.get('two_way') is True:
            edges[second].append((first, distance, access_segment))
    for adjacent in edges.values():
        adjacent.sort(key=lambda edge: (edge[0], edge[2]['id']))
    return edges


def path_rows(waypoints, edges, bound, count):
    queue = [(0.0, (), (waypoints[0],), 1, ())]
    complete = []
    examined = 0
    while queue and len(complete) < count:
        distance, ids, visited, cursor, trail = heappop(queue)
        if cursor == len(waypoints):
            complete.append((distance, ids, visited, trail))
            continue
        examined += 1
        if examined > bound:
            break
        for next_node, length, access_segment in edges.get(visited[-1], ()):
            if next_node in visited or next_node in waypoints[cursor + 1:]:
                continue
            advance = cursor + (next_node == waypoints[cursor])
            heappush(queue, (distance + length, (*ids, access_segment['id']), (*visited, next_node), advance, (*trail, access_segment)))
    return complete


def find_access_segments(leg_query, leg_index, leg_rules):
    graph = connectivity(leg_index.access_segment_records.values())
    leg_result = []
    for distance, ids, nodes, trail in path_rows(leg_query.endpoints, graph, 4000, min(12, cap(leg_rules))):
        leg_identity = '->'.join(ids)
        access_segment = {'id': leg_identity, 'segment_name': ' → '.join(nodes), 'distance': distance,
               '_revision': max(edge['_revision'] for edge in trail), 'area': leg_query.leg_area,
               'segments': list(trail), 'nodes': list(nodes)}
        leg_result.append(AccessSegmentMatch(access_segment, 1 / (1 + distance), ('connected-path',), {'distance': distance}))
    return leg_result


def access_segment_sources(access_segment_records, request, rules):
    choices = request.options.get('ramp_surface_filter', [])
    if not isinstance(choices, list) or any(not isinstance(value, str) for value in choices):
        raise Rejected('invalid-leg-origin', 'origin selection must be a list of codes')
    stations = rules.get('plan_detour_stations', [])
    permitted = rules.get('plan_detour_sources', [])
    if not isinstance(stations, list) or not isinstance(permitted, list):
        raise Rejected('invalid-leg-provenance', 'publication must register its sources')
    if choices and not set(choices) <= set(stations):
        raise Rejected('unregistered-leg-origin', 'the selected origin is outside current coverage')
    if not choices and not permitted:
        return access_segment_records
    return tuple(item for item in access_segment_records
                 if (not choices or item.get('ramp_surface') in choices)
                 and (not permitted or item.get('facility_sector') in permitted))



def leg_field_presence(records, input):
    leg_requested = input.options.get('leg_required_fields', [])
    if not isinstance(leg_requested, list) or len(leg_requested) > 8 or any(not isinstance(key, str) for key in leg_requested):
        raise Rejected('invalid-required-fields', 'required_fields needs up to eight names')
    required = frozenset(leg_requested)
    if not required:
        return records
    supported = frozenset(('crossing_lux', 'surface_width_cm', 'slope_grade_pct', 'signal_delay_seconds'))
    if not required <= supported:
        raise Rejected('invalid-required-fields', 'only known operational fields can be required')
    return tuple(access_segment for access_segment in records if all(access_segment.get(key) is not None for key in required))
