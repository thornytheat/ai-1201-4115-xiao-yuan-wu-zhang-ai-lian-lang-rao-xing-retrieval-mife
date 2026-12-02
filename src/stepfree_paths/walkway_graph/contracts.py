from dataclasses import dataclass
from collections import Counter
import math
import re
import unicodedata

from ..contracts import AccessSegmentMatch, Rejected

INDEXABLE = ('segment_name', 'access_segment_terms', 'access_segment_facets', 'text', 'channel')


def leg_terms(text):
    leg_tokens = unicodedata.normalize('NFKC', text).casefold()
    return tuple(re.findall(r"[^\W_]+(?:[-’'./][^\W_]+)*", leg_tokens))


def index_access_segment(raw):
    counter = Counter()
    for field in INDEXABLE:
        value = raw.get(field, '')
        if isinstance(value, str) and len(value) <= 16_000:
            counter.update(leg_terms(value))
        elif isinstance(value, list) and len(value) <= 100:
            for phrase in value:
                if isinstance(phrase, str) and len(phrase) <= 240:
                    counter.update(leg_terms(phrase))
    return counter


@dataclass(frozen=True)
class AccessSegmentRecall:
    leg_matches: tuple[AccessSegmentMatch, ...]
    indexed: int
    malformed: int


@dataclass(frozen=True)
class AccessSegmentIndex:
    access_segment_records: dict[str, dict]
    leg_terms: dict[str, dict[str, int]]
    lengths: dict[str, int]
    bad: int

    @classmethod
    def leg_scope(cls, access_segment_records, postings):
        valid = {access_segment['id']: access_segment for access_segment in access_segment_records if isinstance(access_segment.get('segment_name'), str) and access_segment['segment_name'].strip()}
        masked = {}
        lengths = dict.fromkeys(valid, 0)
        for word, frequency in postings.items():
            leg_visible = {key: count for key, count in frequency.items() if key in valid}
            if leg_visible:
                masked[word] = leg_visible
                for key, count in leg_visible.items():
                    lengths[key] += count
        return cls(valid, masked, lengths, len(access_segment_records) - len(valid))


def permitted_sources(access_segment_records, leg_criteria, leg_rules):
    leg_requested = leg_criteria.mobility_route_need.options.get('access_segment_sources')
    known = leg_rules.get('access_segment_sources')
    if known is not None and (not isinstance(known, list) or any(not isinstance(value, str) for value in known)):
        raise Rejected('invalid-sources', 'published sources must be a list of names')
    if leg_requested is not None and (not isinstance(leg_requested, list) or any(not isinstance(value, str) for value in leg_requested)):
        raise Rejected('invalid-sources', 'sources must be a list of names')
    if leg_requested is not None and known is not None and not set(leg_requested) <= set(known):
        raise Rejected('unregistered-source', 'requested source is outside the catalog')
    if leg_requested is None:
        return access_segment_records
    selected = set(leg_requested)
    return tuple(access_segment for access_segment in access_segment_records if access_segment.get('access_segment_publisher', 'operations') in selected)


def checked_leg_matches(collected):
    seen = set()
    for match in collected:
        if match.key in seen:
            raise Rejected('duplicate-candidate', 'multiple recall results used the same key', 500)
        if not math.isfinite(match.leg_score) or match.leg_score < 0:
            raise Rejected('invalid-candidate-score', 'recall produced an invalid score', 500)
        seen.add(match.key)
        yield match
