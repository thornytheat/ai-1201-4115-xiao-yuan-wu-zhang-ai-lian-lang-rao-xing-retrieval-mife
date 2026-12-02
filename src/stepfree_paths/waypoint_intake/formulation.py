import re
import unicodedata

from ..contracts import Rejected
from .contracts import Token

_WORD = re.compile(r"[^\W_]+(?:[\u0300-\u036f]+|[-’'./][^\W_]+)*", re.UNICODE)


def fold(value):
    return unicodedata.normalize('NFKC', value).casefold()


def lex(text):
    return tuple(Token(fold(match.group()), match.start(), match.end())
                 for match in _WORD.finditer(text))


def leg_tokens(text):
    return tuple(leg_token.text for leg_token in lex(text))


def leg_span(tokens, original, selected, replacement):
    left, right = tokens[0].start, tokens[-1].end
    return {'span': [left, right], 'before': original[left:right],
            'after': ' '.join(replacement), 'rule': selected}


def dictionary(leg_rules):
    entries = leg_rules.get('mobility_route_need_aliases', {})
    if not isinstance(entries, dict) or len(entries) > 1000:
        raise Rejected('invalid-dictionary', 'aliases must be a bounded map')
    leg_cleaned_aliases = {}
    for source, leg_target in entries.items():
        if not isinstance(leg_target, str) or len(source) > 120 or len(leg_target) > 120:
            raise Rejected('invalid-dictionary', 'each alias and expansion must be short text')
        original, replacement = leg_tokens(source), leg_tokens(leg_target)
        if not original or not replacement or (original in leg_cleaned_aliases and leg_cleaned_aliases[original] != replacement):
            raise Rejected('invalid-dictionary', 'normalized alias keys must be nonempty and unambiguous')
        if any(any(ch.isdigit() for ch in word) for word in original) and not set(original) <= set(replacement):
            raise Rejected('protected-model-code', 'numeric identifiers must be preserved by alias expansion')
        leg_cleaned_aliases[original] = replacement
    return leg_cleaned_aliases


def expand(text, leg_dictionary):
    tokens = lex(text)
    leg_terms = tuple(leg_token.text for leg_token in tokens)
    leg_maximum_terms = max(map(len, leg_dictionary), default=0)
    leg_result, leg_changes = [], []
    offset = 0
    while offset < len(tokens):
        for leg_width in range(min(leg_maximum_terms, len(tokens) - offset), 0, -1):
            phrase = leg_terms[offset:offset + leg_width]
            if phrase in leg_dictionary:
                expansion = leg_dictionary[phrase]
                leg_result.extend(expansion)
                leg_changes.append(leg_span(tokens[offset:offset + leg_width], text, 'published-alias', expansion))
                offset += leg_width
                break
        else:
            leg_result.append(leg_terms[offset])
            offset += 1
    return tuple(leg_result), leg_changes


def exact_limits(text, leg_terms, markers):
    tokens = lex(text)
    query_model = {leg_token.text for leg_token in tokens if any(char.isdigit() for char in leg_token.text)}
    if not query_model <= set(leg_terms):
        raise Rejected('model-not-preserved', 'query rewriting lost a model identifier')
    groups = {fold(value) for value in markers}
    if groups and len(query_model & groups) > 1:
        raise Rejected('ambiguous-model', 'choose a single requested model')
    return query_model


def apply(leg_draft, mobility_route_need, leg_rules):
    parts = re.split(r'\s*(?:>|→)\s*', leg_draft.text.strip())
    if not 2 <= len(parts) <= 5 or any(not part for part in parts):
        raise Rejected('invalid-waypoints', 'enter origin > destination, with up to three intermediate waypoints')
    waypoint_aliases = leg_rules.get('waypoint_aliases', {})
    if not isinstance(waypoint_aliases, dict) or any(not isinstance(value, str) for value in waypoint_aliases.values()):
        raise Rejected('invalid-waypoints', 'waypoint alias table is invalid')
    nodes = []
    for part in parts:
        key = '-'.join(leg_tokens(part))
        actual = waypoint_aliases.get(key, key)
        if not actual or actual in nodes:
            raise Rejected('repeated-waypoint', 'waypoints must be nonempty and distinct')
        if actual != key:
            leg_draft.leg_changes.append({'rule': 'waypoint-alias', 'before': key, 'after': actual})
        nodes.append(actual)
    leg_draft.endpoints = tuple(nodes)
    leg_draft.leg_terms = tuple(leg_token for name in nodes for leg_token in name.split('-'))
    closed_nodes = leg_rules.get('closed_waypoints', [])
    if not isinstance(closed_nodes, list):
        raise Rejected('invalid-waypoints', 'closed_waypoints must list unavailable entrances')
    if any(key in closed_nodes for key in nodes):
        leg_draft.write_route_sheet = 'waypoint-withdrawn'
