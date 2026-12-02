from ..contracts import Rejected, decode, encode, identifier, integer, object_value
from .contracts import AccessSegmentAmendment, leg_fingerprint
from .index_storage import (ChainDB, update_access_segment_records, load_leg_release, load_leg_policy, latest_leg_release,
                            load_leg_records, lineage_releases, touched_object_keys)
from .itineraries import candidate_records, verify_itineraries


def replay_command(db, key, leg_payload):
    leg_stored = db.execute('SELECT content,event FROM applied WHERE operation=?', (key,)).fetchone()
    if leg_stored is not None:
        if leg_stored[0] != leg_payload:
            raise Rejected('operation-id-in-use', 'The publication token cannot be reused for another command', 409)
        return decode(leg_stored[1])
    return None


def branch_leg_release(db, current_leg, parent, command, leg_token, metadata, rules):
    leg_release = current_leg + 1
    db.execute('INSERT INTO releases VALUES (?,?,?)', (leg_release, parent, encode(rules)))
    report = {'revision': leg_release, 'parent': parent, **metadata}
    db.execute('INSERT INTO applied VALUES (?,?,?)', (leg_token, command, encode(report)))
    return report


def check_leg_base(db, leg_observed):
    current_leg = latest_leg_release(db)
    if leg_observed != current_leg:
        raise Rejected('stale-base', f'Compare against publication {current_leg} before updating', 409)
    return current_leg


def blocked_message(verdict):
    blocked = ', '.join('>'.join(waypoints) for waypoints in verdict.blocked)
    return f'The amendment breaks registered accessible itineraries: {blocked}'


def amendment_fingerprint(leg_request_body):
    # A receipt certifies the amendment content itself; operation_id, trial and
    # receipt belong to the application carrying it, not to what is certified.
    content = {key: value for key, value in leg_request_body.items() if key not in ('operation_id', 'trial', 'receipt')}
    return leg_fingerprint(['amendment', content])


class AccessSegmentRegister:
    def __init__(self, path, leg_tokenizer, *, retire_access_segment_withdrawals=False, validate=None):
        self.chain = ChainDB(path)
        self.compile_terms = leg_tokenizer
        self.permanent = retire_access_segment_withdrawals
        self.validate = validate

    def current_leg(self):
        with self.chain.open_leg_transaction() as store:
            return latest_leg_release(store)

    def leg_snapshot(self, leg_edition_id=None):
        with self.chain.open_leg_transaction() as store:
            latest = latest_leg_release(store)
            leg_requested = latest if leg_edition_id is None else leg_edition_id
            return load_leg_release(store, leg_requested, latest)

    def publish(self, leg_request_body):
        leg_entry = AccessSegmentAmendment.from_body(leg_request_body)
        canonical = {key: value for key, value in leg_request_body.items() if key not in ('trial', 'receipt')}
        command = leg_fingerprint(['append-delta', canonical])
        amendment = amendment_fingerprint(leg_request_body)
        if leg_entry.trial:
            return self.trial(leg_entry, amendment)
        with self.chain.open_leg_transaction(append=True) as store:
            replayed = replay_command(store, leg_entry.operation_id, command)
            if replayed is not None:
                return replayed
            current_leg = latest_leg_release(store)
            receipt_fields = {}
            if leg_entry.receipt is None:
                check_leg_base(store, leg_entry.leg_version)
                revalidate = True
            else:
                revalidate = self.judge_receipt(store, leg_entry.receipt, amendment, current_leg)
                receipt_fields = {'receipt': leg_entry.receipt, 'receipt_status': 'revalidated' if revalidate else 'accepted'}
            self.check_upserts_allowed(store, leg_entry.upserts)
            effective = load_leg_policy(store, current_leg) | leg_entry.leg_rules
            if self.validate is not None:
                self.validate(effective)
            if revalidate:
                verdict = self.verify_with_amendment(store, current_leg, leg_entry, effective)
                if verdict.blocked:
                    raise Rejected('itinerary-blocked', blocked_message(verdict), 409)
            removed = leg_entry.withdrawals + leg_entry.revocations
            leg_blocked = removed if self.permanent else leg_entry.revocations
            metrics = {'upserted': len(leg_entry.upserts), 'withdrawn': len(leg_entry.withdrawals), 'retired': len(leg_blocked)} | receipt_fields
            leg_record = branch_leg_release(store, current_leg, current_leg, command, leg_entry.operation_id, metrics, effective)
            update_access_segment_records(store, leg_record['revision'], leg_entry.upserts, removed, leg_blocked, self.compile_terms)
            return leg_record

    def trial(self, leg_entry, amendment):
        with self.chain.open_leg_transaction(append=True) as store:
            former = store.execute('SELECT content,report FROM trials WHERE operation=?', (leg_entry.operation_id,)).fetchone()
            if former is not None:
                if former[0] != amendment:
                    raise Rejected('operation-id-in-use', 'The publication token cannot be reused for another command', 409)
                return decode(former[1])
            current_leg = check_leg_base(store, leg_entry.leg_version)
            self.check_upserts_allowed(store, leg_entry.upserts)
            effective = load_leg_policy(store, current_leg) | leg_entry.leg_rules
            if self.validate is not None:
                self.validate(effective)
            verdict = self.verify_with_amendment(store, current_leg, leg_entry, effective)
            receipt_id = leg_fingerprint(['trial-receipt', leg_entry.operation_id])
            report = {'receipt': receipt_id, 'operation_id': leg_entry.operation_id, 'base': current_leg,
                      'releasable': not verdict.blocked, 'itineraries_checked': verdict.checked,
                      'blocked_itineraries': ['>'.join(waypoints) for waypoints in verdict.blocked],
                      'depends': list(verdict.depends)}
            store.execute('INSERT INTO trials VALUES (?,?,?,?,?,?,?)',
                          (receipt_id, leg_entry.operation_id, amendment, current_leg, int(not verdict.blocked),
                           encode(list(verdict.depends)), encode(report)))
            return report

    @staticmethod
    def check_upserts_allowed(store, upserts):
        for entity in upserts:
            if store.execute('SELECT blocked_at FROM blocked_objects WHERE object_key=?', (entity['id'],)).fetchone():
                raise Rejected('record-revoked', 'The identifier was permanently withdrawn', 409)

    def verify_with_amendment(self, store, current_leg, leg_entry, effective):
        before_rules, before_records = load_leg_records(store, current_leg)
        removed = set(leg_entry.withdrawals) | set(leg_entry.revocations)
        after_records = candidate_records(before_records, leg_entry.upserts, removed)
        return verify_itineraries(before_records, before_rules, after_records, effective)

    def judge_receipt(self, store, receipt_id, amendment, current_leg):
        row = store.execute('SELECT content,base,releasable,depends FROM trials WHERE receipt=?', (receipt_id,)).fetchone()
        if row is None:
            raise Rejected('unknown-receipt', 'No trial matches the presented receipt', 404)
        content, base, releasable, depends_blob = row
        if content != amendment:
            raise Rejected('receipt-mismatch', 'The receipt was issued for a different amendment', 409)
        if not releasable:
            raise Rejected('receipt-not-releasable', 'The trial verdict does not allow release', 409)
        depends = set(decode(depends_blob))
        if depends:
            marks = ','.join('?' for _ in depends)
            banned = store.execute(f'SELECT object_key FROM blocked_objects WHERE object_key IN ({marks}) LIMIT 1', tuple(depends)).fetchone()
            if banned is not None:
                raise Rejected('receipt-revoked', 'A segment used by the trial was permanently withdrawn', 409)
        if base == current_leg:
            return False
        lineage = lineage_releases(store, current_leg)
        if base not in lineage:
            return True
        if load_leg_policy(store, base) != load_leg_policy(store, current_leg):
            return True
        touched = touched_object_keys(store, {release for release in lineage if release > base})
        return bool(depends & touched)

    def rollback(self, leg_request_body):
        transfer = object_value(leg_request_body, 'rollback')
        if transfer.keys() != {'base', 'operation_id', 'to'}:
            raise Rejected('invalid-rollback', 'Select a target revision and supply the source revision')
        leg_token = identifier(transfer['operation_id'], 'operation_id')
        leg_requested = integer(transfer['to'], 'to', 1)
        base = integer(transfer['base'], 'base')
        command = leg_fingerprint(['switch-ancestor', leg_request_body])
        with self.chain.open_leg_transaction(append=True) as store:
            already = replay_command(store, leg_token, command)
            if already is not None:
                return already
            leg_head = check_leg_base(store, base)
            if leg_requested >= leg_head:
                raise Rejected('invalid-rollback', 'A revision can only be restored from an earlier publication')
            return branch_leg_release(store, leg_head, leg_requested, command, leg_token, {'rollback_from': leg_head}, load_leg_policy(store, leg_requested))

    def decide(self, mobility_route_need, leg_request_body, evaluate_leg):
        leg_payload = leg_fingerprint(leg_request_body)
        reader = mobility_route_need.actor.owner_key
        with self.chain.open_leg_transaction(append=True) as store:
            leg_head = latest_leg_release(store)
            if not leg_head:
                raise Rejected('catalog-empty', 'No changes have been published yet', 503)
            leg_version = leg_head if mobility_route_need.leg_edition_id is None else mobility_route_need.leg_edition_id
            former = store.execute('SELECT principal,content,evaluated_head,statement FROM issued WHERE request=?',
                                   (mobility_route_need.leg_token,)).fetchone()
            if former is not None:
                if former[:3] != (reader, leg_payload, leg_head):
                    raise Rejected('decision-id-in-use', 'The prior decision has different inputs or a different head', 409)
                return decode(former[3])
            parent = None
            if mobility_route_need.previous is not None:
                previous = store.execute('SELECT statement FROM issued WHERE request=? AND principal=?',
                                         (mobility_route_need.previous, reader)).fetchone()
                parent = decode(previous[0]) if previous else None
            statement = evaluate_leg(load_leg_release(store, leg_version, leg_head), None, parent)
            store.execute('INSERT INTO issued VALUES (?,?,?,?,?)', (mobility_route_need.leg_token, reader, leg_payload, leg_head, encode(statement)))
        return statement
