from hashlib import sha256

from ..contracts import encode
from .contracts import RouteSheetCounts, FALLBACK, READY, SUBJECT_FIELD, verify_leg_items
from .receipt import leg_release_consistency, format_route_sheet, plan_detour_report, document_leg_evidence, handoff_note, reconcile_reasons


def write_route_sheet(leg_edition, leg_query, leg_options, screened, leg_context, leg_selection):
    leg_docket = format_route_sheet(leg_selection, leg_query, leg_edition)
    verify_leg_items(leg_docket.items, SUBJECT_FIELD)
    document_leg_evidence(leg_docket.items, leg_selection.found)
    leg_counts = RouteSheetCounts(leg_options.indexed, len(leg_options.leg_matches), len(screened.leg_eligible),
                      len(leg_context.leg_matches), len(leg_docket.items))
    leg_response = {'state': READY if leg_docket.items else FALLBACK, 'items': leg_docket.items,
                'release': leg_edition.leg_edition_id, 'live_release': leg_edition.leg_head_version, 'at': leg_query.mobility_route_need.leg_as_of,
                'request_id': leg_query.mobility_route_need.leg_token, 'matched_terms': list(leg_query.leg_terms), 'rewrites': list(leg_query.leg_changes),
                'leg_processing_counts': leg_counts.as_dict(), 'reasons': reconcile_reasons(leg_options, screened, leg_context, leg_selection),
                'notes': list(leg_selection.notes)} | leg_docket.extra | plan_detour_report(leg_docket, leg_selection, leg_query, leg_edition)
    if leg_query.write_route_sheet:
        leg_response['notes'].append(leg_query.write_route_sheet)
    if not leg_docket.items and not leg_response['reasons'] and not leg_query.write_route_sheet:
        leg_response['reasons']['no-match'] = 1
    action = handoff_note(leg_edition, leg_query, leg_docket.items, leg_response['reasons'])
    if action:
        leg_response['handoff'] = action
    leg_response.update(leg_release_consistency(leg_docket.items, leg_edition.leg_edition_id))
    leg_receipt_body = {field: value for field, value in leg_response.items() if field != 'request_id'}
    leg_response['receipt'] = sha256(encode(leg_receipt_body).encode()).hexdigest()[:24]
    return leg_response
