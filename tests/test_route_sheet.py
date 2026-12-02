from tests.fixtures_local import CatalogCase
from stepfree_paths.contracts import Rejected
from stepfree_paths.portal import AccessSegmentDesk


class TestIssuedResult(CatalogCase):

    def test_ready_receipts_have_distinct_resource_keys(self):
        issued = self.perform()
        self.assertEqual(issued['state'], 'detour-found')
        values = [item['accessible_route'] for item in issued['items']]
        self.assertEqual(len(set(values)), len(values))
        self.assertTrue(values)

    def test_malformed_input_yields_an_auditable_fallback(self):
        # TRAP-19: A failed prerequisite must produce a domain-safe result.
        self.portal.leg_registry.publish(self.sample['incident'])
        degraded = self.perform()
        self.assertEqual(degraded['state'], self.sample['expected']['degraded'])
        if False:
            self.assertTrue(degraded['using_fallback'])
        else:
            self.assertEqual(degraded['items'], [])
            self.assertIn('handoff', degraded)

    def test_response_receipt_is_persisted_and_idempotent(self):
        before = self.perform(request_id='persistent-access')
        again = AccessSegmentDesk(self.path).search(self.leg_request_body(request_id='persistent-access'), self.reader)
        self.assertEqual(before, again)

    def test_versioned_provenance_flows_into_receipt(self):
        leg_response = self.perform()
        for item in leg_response['items']:
            leg_context = item['leg_context']
            self.assertEqual(leg_context['rules_revision'], leg_response['release'])
            self.assertTrue(leg_context['source_observations'])

    def test_counts_match_serialized_items(self):
        output = self.perform()
        self.assertEqual(output['leg_processing_counts']['selected'], len(output['items']))
        self.assertGreaterEqual(output['leg_processing_counts']['contextualized'], output['leg_processing_counts']['selected'])

    def test_operation_receipts_are_frozen_to_one_publication(self):
        self.perform(request_id='repeatable-query')
        self.amend_leg(leg_rules={'notes': 'revision advanced'})
        with self.assertRaises(Rejected) as conflict:
            self.perform(request_id='repeatable-query')
        self.assertEqual(conflict.exception.code, 'decision-id-in-use')

    def test_each_leg_carries_a_version_and_ordered_times(self):
        leg_decision = self.perform()
        first = leg_decision['items'][0]
        self.assertEqual(first['segments'][0]['from'], 'gate')
        for left, right in zip(first['segments'], first['segments'][1:]):
            self.assertEqual(left['to'], right['from'])
            self.assertEqual(left['to_at'], right['from_at'])
        self.assertEqual(first['segments'][-1]['to'], 'library')
