from .contracts import AccessSegmentRecall, AccessSegmentIndex, checked_leg_matches, index_access_segment as index_access_segment, permitted_sources
from .matching import leg_field_presence, cap, find_access_segments, access_segment_sources


def retrieve_access_segments(leg_criteria, leg_edition, visible_access_segments):
    leg_scope = permitted_sources(visible_access_segments, leg_criteria, leg_edition.leg_rules)
    leg_options = access_segment_sources(leg_scope, leg_criteria.mobility_route_need, leg_edition.leg_rules)
    leg_index = AccessSegmentIndex.leg_scope(leg_field_presence(leg_options, leg_criteria.mobility_route_need), leg_edition.postings)
    if leg_criteria.write_route_sheet:
        return AccessSegmentRecall((), len(leg_index.access_segment_records), leg_index.bad)
    leg_options = find_access_segments(leg_criteria, leg_index, leg_edition.leg_rules)
    leg_verified = tuple(checked_leg_matches(leg_options))
    return AccessSegmentRecall(leg_verified[:cap(leg_edition.leg_rules)], len(leg_index.access_segment_records), leg_index.bad)
