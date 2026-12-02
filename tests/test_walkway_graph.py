from tests.fixtures_local import CatalogCase
from dataclasses import replace
from stepfree_paths.contracts import Rejected
from stepfree_paths.walkway_graph.service import index_access_segment, retrieve_access_segments
from stepfree_paths.ramp_constraints.service import visible_access_segments


class TestRetrieval(CatalogCase):

    def gathered(self, **leg_changes):
        plan = self.parse_leg_query(**leg_changes)
        return retrieve_access_segments(plan, self.leg_edition, visible_access_segments(self.leg_edition, plan)[0]).leg_matches

    def test_query_returns_candidates_with_recall_channels(self):
        leg_matches = self.gathered()
        self.assertTrue(leg_matches)
        self.assertTrue(all(leg_option.leg_channels for leg_option in leg_matches))

    def test_permuting_visible_records_keeps_same_order(self):
        # TRAP-53: Result order must be invariant to source batch order.
        plan = self.parse_leg_query()
        leg_visible = visible_access_segments(self.leg_edition, plan)[0]
        normal = retrieve_access_segments(plan, self.leg_edition, leg_visible)
        permuted = retrieve_access_segments(plan, self.leg_edition, leg_visible[::-1])
        self.assertEqual([(leg_match.key, leg_match.leg_score) for leg_match in normal.leg_matches], [(leg_match.key, leg_match.leg_score) for leg_match in permuted.leg_matches])

    def test_index_drops_invalid_index_fields_but_keeps_other_terms(self):
        source = self.first | {'access_segment_terms': ['Abert', None, 13], 'text': 'Abert'}
        self.assertEqual(index_access_segment(source)['abert'], 2)

    def test_out_of_catalog_supply_source_is_rejected(self):
        with self.assertRaises(Rejected) as fault:
            self.gathered(options={'ramp_surface_filter': ['not-on-register']})
        self.assertEqual(fault.exception.code, 'unregistered-leg-origin')

    def test_invalid_recall_capacity_cannot_silently_hide_candidates(self):
        instructions = self.parse_leg_query()
        invalid = replace(self.leg_edition, leg_rules=self.leg_edition.leg_rules | {'recall_limit': 0})
        with self.assertRaises(Rejected):
            retrieve_access_segments(instructions, invalid, visible_access_segments(self.leg_edition, instructions)[0])

    def test_query_with_no_hits_has_no_arbitrary_fallback_candidate(self):
        self.assertFalse(self.gathered(leg_query_value='unknown > unlisted'))

    def test_one_way_graph_cannot_resolve_reverse_unregistered_origin(self):
        self.assertFalse(self.gathered(leg_query_value='library > south'))
