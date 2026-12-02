from concurrent.futures import ThreadPoolExecutor
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json

from tests.fixtures_local import CatalogCase
from stepfree_paths.contracts import Rejected
from stepfree_paths.server import Credentials, make_server


class ReceiptCase(CatalogCase):
    def trial(self, operation_id, base=1, **changes):
        return self.portal.leg_registry.publish({'base': base, 'operation_id': operation_id, 'trial': True} | changes)

    def publish(self, operation_id, base=1, receipt=None, **changes):
        body = {'base': base, 'operation_id': operation_id}
        if receipt is not None:
            body['receipt'] = receipt
        return self.portal.leg_registry.publish(body | changes)

    def segment(self, key, **changes):
        record = next(item for item in self.sample['initial']['upsert'] if item['id'] == key)
        return record | changes


class TestTrialReceipts(ReceiptCase):

    def test_trial_issues_receipt_without_publishing(self):
        report = self.trial('trial-ramp-west', remove=['ramp-west'])
        self.assertTrue(report['releasable'])
        self.assertEqual(report['base'], 1)
        self.assertEqual(report['itineraries_checked'], 2)
        self.assertEqual(report['blocked_itineraries'], [])
        self.assertEqual(set(report['depends']), {'ramp-east', 'colonnade', 'south-gate'})
        self.assertEqual(self.portal.leg_registry.current_leg(), 1)

    def test_trial_retry_is_idempotent_and_token_cannot_be_recycled(self):
        once = self.trial('trial-repeat', remove=['stairs-main'])
        again = self.trial('trial-repeat', remove=['stairs-main'])
        self.assertEqual(once, again)
        with self.assertRaisesRegex(Rejected, r'[Oo]peration|identifier|token'):
            self.trial('trial-repeat', remove=['ramp-west'])

    def test_breaking_amendment_is_refused_and_online_version_is_kept(self):
        cut_off = remove = ['ramp-east', 'colonnade', 'ramp-west']
        verdict = self.trial('trial-cut-off', remove=cut_off)
        self.assertFalse(verdict['releasable'])
        self.assertEqual(verdict['blocked_itineraries'], ['gate>library'])
        with self.assertRaises(Rejected) as refused:
            self.publish('publish-cut-off', remove=remove)
        self.assertEqual(refused.exception.code, 'itinerary-blocked')
        self.assertEqual(self.portal.leg_registry.current_leg(), 1)
        self.assertEqual(self.perform()['state'], 'detour-found')

    def test_formal_publish_with_fresh_receipt_and_retry_takes_effect_once(self):
        receipt = self.trial('trial-stairs', remove=['stairs-main'])['receipt']
        body = {'base': 1, 'operation_id': 'publish-stairs', 'receipt': receipt, 'remove': ['stairs-main']}
        once = self.portal.leg_registry.publish(body)
        self.assertEqual((once['revision'], once['receipt_status']), (2, 'accepted'))
        again = self.portal.leg_registry.publish(body)
        self.assertEqual(once, again)
        self.assertEqual(self.portal.leg_registry.current_leg(), 2)

    def test_receipt_allows_rebase_over_unrelated_change(self):
        receipt = self.trial('trial-stairs-rebase', remove=['stairs-main'])['receipt']
        walkway = self.segment('south-gate', id='walkway-north', start='north', segment_name='North walk')
        self.publish('publish-walkway', upsert=[walkway])
        with self.assertRaises(Rejected) as stale:
            self.publish('publish-stairs-late', remove=['stairs-main'])
        self.assertEqual(stale.exception.code, 'stale-base')
        report = self.publish('publish-stairs-late', receipt=receipt, remove=['stairs-main'])
        self.assertEqual((report['revision'], report['receipt_status']), (3, 'accepted'))

    def test_permanent_withdrawal_of_trial_segment_revokes_receipt(self):
        receipt = self.trial('trial-ramp-west-ban', remove=['ramp-west'])['receipt']
        self.publish('publish-ban-colonnade', ban=['colonnade'])
        with self.assertRaises(Rejected) as revoked:
            self.publish('publish-ramp-west-ban', receipt=receipt, remove=['ramp-west'])
        self.assertEqual(revoked.exception.code, 'receipt-revoked')
        self.assertEqual(self.portal.leg_registry.current_leg(), 2)
        retrial = self.trial('trial-ramp-west-again', base=2, remove=['ramp-west'])
        self.assertFalse(retrial['releasable'])
        self.assertEqual(retrial['blocked_itineraries'], ['gate>library'])

    def test_concurrent_batches_that_each_pass_can_block_together(self):
        receipt_a = self.trial('trial-batch-a', remove=['ramp-east'])['receipt']
        receipt_b = self.trial('trial-batch-b', remove=['ramp-west'])['receipt']
        report = self.publish('publish-batch-a', receipt=receipt_a, remove=['ramp-east'])
        self.assertEqual(report['receipt_status'], 'accepted')
        with self.assertRaises(Rejected) as refused:
            self.publish('publish-batch-b', receipt=receipt_b, remove=['ramp-west'])
        self.assertEqual(refused.exception.code, 'itinerary-blocked')
        self.assertEqual(self.portal.leg_registry.current_leg(), 2)
        self.assertEqual(self.perform()['state'], 'detour-found')

    def test_settings_change_forces_revalidation_that_still_passes(self):
        receipt = self.trial('trial-stairs-settings', remove=['stairs-main'])['receipt']
        self.publish('publish-note', settings={'review_note': 'unrelated'})
        report = self.publish('publish-stairs-settings', receipt=receipt, remove=['stairs-main'])
        self.assertEqual((report['revision'], report['receipt_status']), (3, 'revalidated'))

    def test_unknown_mismatched_and_negative_receipts_are_rejected(self):
        with self.assertRaises(Rejected) as unknown:
            self.publish('publish-unknown', receipt='no-such-receipt', remove=['stairs-main'])
        self.assertEqual(unknown.exception.code, 'unknown-receipt')
        receipt = self.trial('trial-for-mismatch', remove=['stairs-main'])['receipt']
        with self.assertRaises(Rejected) as mismatch:
            self.publish('publish-mismatch', receipt=receipt, remove=['ramp-west'])
        self.assertEqual(mismatch.exception.code, 'receipt-mismatch')
        negative = self.trial('trial-negative', remove=['ramp-east', 'colonnade', 'ramp-west'])
        with self.assertRaises(Rejected) as refused:
            self.publish('publish-negative', receipt=negative['receipt'],
                         remove=['ramp-east', 'colonnade', 'ramp-west'])
        self.assertEqual(refused.exception.code, 'receipt-not-releasable')
        self.assertEqual(self.portal.leg_registry.current_leg(), 1)

    def test_trial_field_validation(self):
        with self.assertRaises(Rejected) as flag:
            self.portal.leg_registry.publish({'base': 1, 'operation_id': 'bad-trial', 'trial': 'yes', 'remove': ['stairs-main']})
        self.assertEqual(flag.exception.code, 'invalid-trial-flag')
        receipt = self.trial('trial-no-receipt-field', remove=['stairs-main'])['receipt']
        with self.assertRaises(Rejected) as conflict:
            self.portal.leg_registry.publish({'base': 1, 'operation_id': 'bad-combo', 'trial': True,
                                              'receipt': receipt, 'remove': ['stairs-main']})
        self.assertEqual(conflict.exception.code, 'invalid-trial-flag')

    def test_concurrent_formal_publishes_rejudge_receipts_under_lock(self):
        receipt_a = self.trial('trial-race-a', remove=['ramp-east'])['receipt']
        receipt_b = self.trial('trial-race-b', remove=['ramp-west'])['receipt']

        def publish(body):
            try:
                return self.portal.leg_registry.publish(body)['revision']
            except Rejected as error:
                return error.code

        body_a = {'base': 1, 'operation_id': 'publish-race-a', 'receipt': receipt_a, 'remove': ['ramp-east']}
        body_b = {'base': 1, 'operation_id': 'publish-race-b', 'receipt': receipt_b, 'remove': ['ramp-west']}
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(publish, (body_a, body_b)))
        self.assertEqual(sorted(outcomes, key=str), [2, 'itinerary-blocked'])
        self.assertEqual(self.portal.leg_registry.current_leg(), 2)
        self.assertEqual(self.perform()['state'], 'detour-found')


class TestReceiptHttp(ReceiptCase):
    def setUp(self):
        super().setUp()
        authority = Credentials('receipt-proof-key', ())
        self.http = make_server(self.portal, credentials=authority)
        thread = Thread(target=self.http.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.origin = f'http://127.0.0.1:{self.http.server_port}'

    def call(self, data, credential='receipt-proof-key'):
        request = Request(self.origin + '/api/releases', data=json.dumps(data).encode(),
                          headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + credential})
        try:
            reply = urlopen(request, timeout=3)
        except HTTPError as error:
            reply = error
        with reply:
            return reply.status, json.load(reply)

    def test_trial_then_formal_publish_over_http(self):
        status, trial = self.call({'base': 1, 'operation_id': 'http-trial', 'trial': True, 'remove': ['stairs-main']})
        self.assertEqual((status, trial['releasable']), (200, True))
        self.assertEqual(self.portal.leg_registry.current_leg(), 1)
        status, report = self.call({'base': 1, 'operation_id': 'http-publish',
                                    'receipt': trial['receipt'], 'remove': ['stairs-main']})
        self.assertEqual((status, report['revision'], report['receipt_status']), (200, 2, 'accepted'))
        status, refused = self.call({'base': 2, 'operation_id': 'http-cut-off',
                                     'remove': ['ramp-east', 'colonnade', 'ramp-west']})
        self.assertEqual((status, refused['error']), (409, 'itinerary-blocked'))
