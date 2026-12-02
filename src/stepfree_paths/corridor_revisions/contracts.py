from dataclasses import dataclass
from hashlib import sha256

from ..contracts import Rejected, encode, identifier, integer, object_value, words


@dataclass(frozen=True)
class AccessSegmentAmendment:
    leg_version: int
    operation_id: str
    upserts: tuple[dict, ...]
    withdrawals: tuple[str, ...]
    revocations: tuple[str, ...]
    leg_rules: dict
    trial: bool = False
    receipt: str | None = None

    @classmethod
    def from_body(cls, leg_request_body):
        leg_request_body = object_value(leg_request_body, 'publication')
        unknown = leg_request_body.keys() - {'base', 'operation_id', 'upsert', 'remove', 'ban', 'settings', 'trial', 'receipt'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported publication fields: ' + ', '.join(sorted(unknown)))
        trial = leg_request_body.get('trial', False)
        if not isinstance(trial, bool):
            raise Rejected('invalid-trial-flag', 'trial must be a boolean')
        receipt = identifier(leg_request_body['receipt'], 'receipt') if 'receipt' in leg_request_body else None
        if trial and receipt is not None:
            raise Rejected('invalid-trial-flag', 'a trial cannot present a receipt')
        access_segment_records = leg_request_body.get('upsert', [])
        if not isinstance(access_segment_records, list) or len(access_segment_records) > 3000:
            raise Rejected('invalid-rows', 'upsert must be a list of at most 3000 records')
        if any(not isinstance(access_segment, dict) for access_segment in access_segment_records):
            raise Rejected('invalid-rows', 'each row must be an object')
        leg_options = tuple(identifier(access_segment.get('id'), 'id') for access_segment in access_segment_records)
        withdrawn = tuple(identifier(key, 'remove') for key in words(leg_request_body.get('remove', []), 'remove'))
        banned = tuple(identifier(key, 'ban') for key in words(leg_request_body.get('ban', []), 'ban'))
        all_ids = (*leg_options, *withdrawn, *banned)
        if len(all_ids) != len(set(all_ids)):
            raise Rejected('overlapping-publication', 'an identifier may appear only once in an amendment')
        leg_rules = object_value(leg_request_body.get('settings', {}), 'settings')
        if not all_ids and not leg_rules:
            raise Rejected('empty-publication', 'an amendment requires at least one change')
        if any(key.startswith('_') for key in leg_rules):
            raise Rejected('invalid-settings', 'internal settings are reserved')
        for access_segment in access_segment_records:
            if any(key.startswith('_') for key in access_segment):
                raise Rejected('invalid-rows', 'internal row fields are reserved')
        return cls(integer(leg_request_body.get('base'), 'base'), identifier(leg_request_body.get('operation_id'), 'operation_id'),
                   tuple(access_segment_records), withdrawn, banned, leg_rules, trial, receipt)


def leg_fingerprint(value):
    return sha256(encode(value).encode()).hexdigest()
