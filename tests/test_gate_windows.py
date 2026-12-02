from tests.fixtures_local import CatalogCase
from dataclasses import replace
from stepfree_paths.contracts import AccessSegmentMatch, Rejected
from stepfree_paths.gate_windows.observations import navigate_feature, verify_leg_provenance, bind_navigate_observation


class TestOperationalSignals(CatalogCase):

    def run_feature(self, access_segment=None, leg_signals=None, **options):
        original = self.leg_record() if access_segment is None else access_segment
        return navigate_feature(AccessSegmentMatch(original, 1.0, ('text',), leg_signals or {}), self.parse_leg_query(**options), self.leg_edition,
                       {'variant': original.get('variant', 'control'), 'reason': 'assigned'})

    def test_invalid_source_clock_is_excluded(self):
        # TRAP-42: An arrival or observation after the request cannot affect serving.
        leg_stamp = {'publisher': 'local-steward', 'recorded_at': self.leg_as_of+1, 'batch': 2}
        item = AccessSegmentMatch(self.leg_record() | {'navigate_published_signal': leg_stamp}, 1.0)
        leg_record, leg_blocked = verify_leg_provenance(item, self.leg_edition, self.parse_leg_query())
        self.assertIsNone(leg_record)
        self.assertEqual(leg_blocked, 'signal-provenance-from-future')

    def test_future_business_reading_cannot_inflate_current_measurement(self):
        raw = self.leg_record() | {'plan_detour_updated_at': self.leg_as_of + 50}
        leg_selection = bind_navigate_observation(AccessSegmentMatch(raw, 1.0), self.parse_leg_query(), self.leg_edition)
        self.assertIsNone(leg_selection.leg_signals['crossing_duration_seconds'])

    def test_operational_observation_binds_row_and_rule_versions(self):
        measured = bind_navigate_observation(AccessSegmentMatch(self.leg_record(), 1.0), self.parse_leg_query(), self.leg_edition)
        self.assertEqual(measured.leg_signals['access_segment_evidence'][0]['release'], 1)
        self.assertEqual(measured.leg_signals['access_segment_evidence'][0]['batch'], 'readings-1')
        self.assertIsNotNone(measured.leg_signals['crossing_duration_seconds'])

    def test_optional_publisher_policy_fails_closed(self):
        policy = replace(self.leg_edition, leg_rules=self.leg_edition.leg_rules | {'require_provenance': True})
        _, leg_reason = verify_leg_provenance(AccessSegmentMatch(self.leg_record(), 1.0), policy, self.parse_leg_query())
        self.assertEqual(leg_reason, 'signal-provenance-missing')

    def test_invalid_numeric_observation_is_rejected(self):
        malformed = self.leg_record() | {'crossing_lux': 'broken units'}
        with self.assertRaises(Rejected):
            bind_navigate_observation(AccessSegmentMatch(malformed, 1.0), self.parse_leg_query(), self.leg_edition)

    def test_blackout_splits_first_window_and_disallows_crossing(self):
        site = self.leg_record() | {'blackouts': [[self.leg_as_of+10, self.leg_as_of+90]]}
        leg_result = self.run_feature(access_segment=site, options={'duration_seconds': 60})
        self.assertEqual(leg_result.code, 'calendar-unavailable')
