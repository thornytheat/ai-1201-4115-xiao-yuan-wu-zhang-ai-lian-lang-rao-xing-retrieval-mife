from tests.fixtures_local import CatalogCase
from stepfree_paths.contracts import AccessSegmentMatch
from stepfree_paths.walkway_graph.service import retrieve_access_segments
from stepfree_paths.ramp_constraints.service import screen_access_segments, visible_access_segments
from stepfree_paths.gate_windows.service import context_for_access_segments
from stepfree_paths.safe_detours.service import order_leg_matches
from stepfree_paths.gate_windows.contracts import AccessSegmentContext


class TestLiveSelection(CatalogCase):

    def ordered(self, **leg_changes):
        instructions = self.parse_leg_query(**leg_changes)
        leg_visible = visible_access_segments(self.leg_edition, instructions)[0]
        leg_matches = retrieve_access_segments(instructions, self.leg_edition, leg_visible)
        leg_eligible = screen_access_segments(leg_matches.leg_matches, instructions, self.leg_edition.leg_rules)
        quoted = context_for_access_segments(leg_eligible.leg_eligible, instructions, self.leg_edition, None)
        return order_leg_matches(quoted, instructions, self.leg_edition.leg_rules)

    def test_default_order_is_nonempty_and_unique(self):
        selected = self.ordered()
        self.assertTrue(selected.found)
        self.assertEqual(len(selected.found), len({leg_match.key for leg_match in selected.found}))

    def test_irrelevant_numeric_outlier_does_not_propagate(self):
        # TRAP-32: Invalid floating-point scores cannot enter ordering or JSON.
        leg_matches = AccessSegmentContext((AccessSegmentMatch(self.leg_record(), float('nan')),), {})
        leg_outcome = order_leg_matches(leg_matches, self.parse_leg_query(), self.leg_edition.leg_rules)
        self.assertFalse(leg_outcome.found)
        self.assertEqual(leg_outcome.holds['invalid-relevance'], 1)

    def test_empty_candidates_preserve_route_metadata(self):
        state = AccessSegmentContext((), {}, {'variant': 'control'})
        leg_result = order_leg_matches(state, self.parse_leg_query(), self.leg_edition.leg_rules)
        self.assertEqual(leg_result.route, {'variant': 'control'})
        self.assertFalse(leg_result.found)

    def test_request_floor_can_disqualify_results(self):
        state = self.ordered(options={'minimum_relevance': 100_000})
        self.assertFalse(state.found)
        self.assertIn('insufficient-relevance', state.holds)

    def test_output_order_is_stable_across_identical_requests(self):
        original = self.ordered()
        another = self.ordered()
        self.assertEqual([leg_match.key for leg_match in original.found], [leg_match.key for leg_match in another.found])

    def test_selected_items_are_traceable_to_scored_candidates(self):
        selected = self.ordered()
        for leg_result in selected.found:
            self.assertIsInstance(leg_result.leg_signals['navigate_priority_score'], float)
            self.assertGreater(leg_result.access_segment['_revision'], 0)

    def test_preference_changes_actual_business_selection(self):
        leg_changes = {'arrive_by': self.leg_as_of+15}
        self.assertIn('detour-arrival-too-late', self.ordered(options=leg_changes).holds)
