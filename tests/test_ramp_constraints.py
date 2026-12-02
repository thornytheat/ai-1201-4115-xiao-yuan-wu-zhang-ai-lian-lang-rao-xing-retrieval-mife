from tests.fixtures_local import CatalogCase
from stepfree_paths.ramp_constraints.conditions import check_leg_eligibility


class TestEligibility(CatalogCase):

    def evaluate_leg(self, leg_record=None, **leg_changes):
        return check_leg_eligibility(self.leg_record() if leg_record is None else leg_record, self.parse_leg_query(**leg_changes), self.leg_edition.leg_rules)

    def test_effective_window_uses_exclusive_end(self):
        end = self.leg_record()['access_segment_live_until']
        self.assertEqual(self.evaluate_leg(leg_as_of=end).code, 'outside-effective-window')

    def test_missing_operational_state_never_defaults_open(self):
        broken = dict(self.leg_record())
        del broken['segment_state']
        self.assertEqual(self.evaluate_leg(broken).code, 'malformed-state')

    def test_malformed_dates_are_masked_independently(self):
        # TRAP-44: The broken record cannot poison or pass the eligible set.
        leg_match = self.leg_record() | {'access_segment_live_from': 'late'}
        self.assertEqual(self.evaluate_leg(leg_match).code, 'malformed-integer')
        self.assertTrue(self.evaluate_leg().usable)

    def test_unexpected_area_does_not_pass(self):
        notice = self.leg_record() | {'area': 'unserved'}
        self.assertEqual(self.evaluate_leg(notice).code, 'out-of-area')

    def test_operator_hold_expires_at_upper_boundary(self):
        leg_active = {'code': 'close-for-review', 'from': self.leg_as_of-1, 'until': self.leg_as_of+50}
        item = self.leg_record() | {'access_segment_holds': [leg_active]}
        self.assertEqual(self.evaluate_leg(item).code, 'operator-hold')
        self.assertTrue(self.evaluate_leg(item, leg_as_of=self.leg_as_of+50).usable)

    def test_missing_required_clearance_is_visible_as_a_hold(self):
        leg_query_value = self.parse_leg_query()
        rule = self.leg_edition.leg_rules | {'clearance_version': 8}
        self.assertEqual(check_leg_eligibility(self.leg_record(), leg_query_value, rule).code, 'clearance-version-unavailable')

    def test_domain_operational_rule(self):
        self.assertEqual(self.evaluate_leg(self.leg_record() | {'slope_pct': -11}).code, 'slope-out-of-range')
