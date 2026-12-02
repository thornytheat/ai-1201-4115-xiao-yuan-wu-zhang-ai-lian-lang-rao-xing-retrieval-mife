from ..contracts import Rejected, decode, encode, identifier, integer, object_value
from .contracts import AccessSegmentAmendment, leg_fingerprint
from .index_storage import ChainDB, update_access_segment_records, load_leg_release, load_leg_policy, latest_leg_release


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
        command = leg_fingerprint(['append-delta', leg_request_body])
        with self.chain.open_leg_transaction(append=True) as store:
            replayed = replay_command(store, leg_entry.operation_id, command)
            if replayed is not None:
                return replayed
            current_leg = check_leg_base(store, leg_entry.leg_version)
            for entity in leg_entry.upserts:
                if store.execute('SELECT blocked_at FROM blocked_objects WHERE object_key=?', (entity['id'],)).fetchone():
                    raise Rejected('record-revoked', 'The identifier was permanently withdrawn', 409)
            effective = load_leg_policy(store, current_leg) | leg_entry.leg_rules
            if self.validate is not None:
                self.validate(effective)
            removed = leg_entry.withdrawals + leg_entry.revocations
            leg_blocked = removed if self.permanent else leg_entry.revocations
            metrics = {'upserted': len(leg_entry.upserts), 'withdrawn': len(leg_entry.withdrawals), 'retired': len(leg_blocked)}
            leg_record = branch_leg_release(store, current_leg, current_leg, command, leg_entry.operation_id, metrics, effective)
            update_access_segment_records(store, leg_record['revision'], leg_entry.upserts, removed, leg_blocked, self.compile_terms)
            return leg_record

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
