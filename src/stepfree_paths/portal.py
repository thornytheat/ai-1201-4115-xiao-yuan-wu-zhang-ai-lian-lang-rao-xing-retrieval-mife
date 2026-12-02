from dataclasses import replace
from pathlib import Path

from .contracts import MobilityRouteNeed, decode
from .corridor_revisions.itineraries import registered_itineraries
from .corridor_revisions.service import AccessSegmentRegister
from .waypoint_intake.service import parse_leg_query, review_navigate_dictionary
from .walkway_graph.service import index_access_segment, retrieve_access_segments
from .ramp_constraints.service import screen_access_segments, visible_access_segments 
from .gate_windows.service import context_for_access_segments 
from .safe_detours.service import order_leg_matches
from .route_sheet.service import write_route_sheet

TITLE = '校园无障碍连廊绕行检索'
PACKAGE = 'stepfree_paths'
LEG_LOOKUP = '/api/campus/route'
LEG_EXPOSURE_ENABLED = False


class AccessSegmentDesk:
    def __init__(self, path):
        self.leg_registry = AccessSegmentRegister(path, index_access_segment, retire_access_segment_withdrawals=False, validate=check_leg_publication)

    def health(self):
        leg_edition_id = self.leg_registry.current_leg()
        return {'service': PACKAGE, 'status': 'ready' if leg_edition_id else 'waiting-for-catalog', 'release': leg_edition_id}

    def seed(self, path):
        bundle = decode(Path(path).read_text(encoding='utf-8'))
        return self.leg_registry.publish(bundle['initial'])

    def search(self, leg_request_body, actor):
        mobility_route_need = MobilityRouteNeed.from_body(leg_request_body, actor)

        def evaluate_leg(leg_edition, traffic, prior_leg_receipt):
            leg_query = parse_leg_query(mobility_route_need, leg_edition.leg_rules)

            leg_visible, leg_exclusions = visible_access_segments(leg_edition, leg_query)
            pool = retrieve_access_segments(leg_query, leg_edition, leg_visible)
            leg_eligible_pool = screen_access_segments(pool.leg_matches, leg_query, leg_edition.leg_rules)
            if leg_exclusions:
                leg_eligible_pool = replace(leg_eligible_pool, leg_rejections=leg_eligible_pool.leg_rejections | leg_exclusions)
            contextual = context_for_access_segments(leg_eligible_pool.leg_eligible, leg_query, leg_edition, traffic)
            selected = order_leg_matches(contextual, leg_query, leg_edition.leg_rules)
            return write_route_sheet(leg_edition, leg_query, pool, leg_eligible_pool, contextual, selected)

        return self.leg_registry.decide(mobility_route_need, leg_request_body, evaluate_leg)


def check_leg_publication(leg_rules):
    review_navigate_dictionary(leg_rules)
    registered_itineraries(leg_rules)
