from tests.fixtures_local import CatalogCase
from stepfree_paths.contracts import Rejected
from stepfree_paths.waypoint_intake.service import review_navigate_dictionary
from stepfree_paths.waypoint_intake.formulation import lex


class TestQueryIntake(CatalogCase):

    def test_query_normalizes_to_search_terms(self):
        packet = self.parse_leg_query()
        self.assertIn('gate', packet.leg_terms)
        self.assertEqual(packet.leg_area, 'main')

    def test_request_limits_reject_boolean_values(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_leg_query(limit=True)
        self.assertEqual(fault.exception.code, 'invalid-integer')

    def test_area_scope_is_validated(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_leg_query(options={'campus': 'outside-registry'})
        self.assertIn(fault.exception.code, ('unknown-area', 'conflicting-area'))

    def test_measurement_request_contract(self):
        packet = self.parse_leg_query(options={'mobility_route_need': {'crossing_lux': 10}})
        self.assertEqual(packet.leg_constraints, {'crossing_lux': 10.0})
        with self.assertRaises(Rejected):
            self.parse_leg_query(options={'mobility_route_need': {'unpublished_dimension': 10}})

    def test_offsets_point_back_to_original_input(self):
        # TRAP-45: Unicode normalization may change glyphs without moving the original span.
        raw = '🔥 Ｂirch cáfe ﬁttings'
        parsed = lex(raw)
        self.assertEqual(parsed[0].text, 'birch')
        self.assertEqual(raw[parsed[0].start:parsed[0].end], 'Ｂirch')
        self.assertEqual(parsed[-1].text, 'fittings')

    def test_numeric_identifier_cannot_be_normalized_away(self):
        with self.assertRaises(Rejected) as fault:
            review_navigate_dictionary(self.leg_edition.leg_rules | {'mobility_route_need_aliases': {'case 110': 'case'}})
        self.assertEqual(fault.exception.code, 'protected-model-code')

    def test_directional_waypoints_use_canonical_names_in_order(self):
        asked = self.parse_leg_query(leg_query_value='east gate → reading hall')
        self.assertEqual(asked.endpoints, ('gate', 'library'))
        with self.assertRaises(Rejected):
            self.parse_leg_query(leg_query_value='gate > east gate')
