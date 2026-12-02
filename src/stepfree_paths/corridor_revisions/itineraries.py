from dataclasses import dataclass

from ..contracts import Rejected, finite
from ..walkway_graph.matching import connectivity, path_rows


@dataclass(frozen=True)
class LegVerification:
    checked: int
    blocked: tuple[tuple[str, ...], ...]
    depends: tuple[str, ...]


def registered_itineraries(rules):
    raw = rules.get('registered_itineraries', [])
    if not isinstance(raw, list) or len(raw) > 64:
        raise Rejected('invalid-registered-itineraries', 'registered_itineraries must list at most 64 itineraries')
    parsed = []
    for entry in raw:
        if not isinstance(entry, list) or not 2 <= len(entry) <= 5:
            raise Rejected('invalid-registered-itineraries', 'each itinerary needs two to five waypoints')
        if any(not isinstance(node, str) or not node.strip() or len(node) > 64 for node in entry):
            raise Rejected('invalid-registered-itineraries', 'itinerary waypoints must be short nonblank names')
        if len(set(entry)) != len(entry):
            raise Rejected('invalid-registered-itineraries', 'itinerary waypoints must be distinct')
        parsed.append(tuple(entry))
    return tuple(parsed)


def step_free_structural(record, rules):
    # Structural re-verification: only properties fixed by the catalog row itself.
    # Time-bound conditions (gate windows, holds, effective windows) are left to live queries.
    if record.get('segment_state') != 'open':
        return False
    if record.get('stairs') is not False or record.get('orientation_audited') is not True:
        return False
    try:
        slope = finite(record.get('slope_pct'), 'slope_pct', -100, 100)
        limit = finite(rules.get('maximum_slope_pct', 7), 'maximum_slope_pct', 0, 20)
        passage = finite(record.get('clear_cm'), 'clear_cm', 0, 1000)
    except Rejected:
        return False
    return abs(slope) <= limit and passage >= 90


def best_step_free_path(records, rules, waypoints):
    graph = connectivity(record for record in records if step_free_structural(record, rules))
    paths = path_rows(tuple(waypoints), graph, 4000, 1)
    return paths[0][1] if paths else None


def candidate_records(records, upserts, removed):
    catalog = {record['id']: record for record in records}
    for key in removed:
        catalog.pop(key, None)
    for entity in upserts:
        catalog[entity['id']] = entity
    return tuple(catalog.values())


def verify_itineraries(before_records, before_rules, after_records, after_rules):
    itineraries = sorted(set(registered_itineraries(before_rules)) | set(registered_itineraries(after_rules)))
    blocked = []
    depends = set()
    for waypoints in itineraries:
        before_path = best_step_free_path(before_records, before_rules, waypoints)
        if before_path is None:
            continue
        depends.update(before_path)
        after_path = best_step_free_path(after_records, after_rules, waypoints)
        if after_path is None:
            blocked.append(tuple(waypoints))
        else:
            depends.update(after_path)
    return LegVerification(len(itineraries), tuple(blocked), tuple(sorted(depends)))
